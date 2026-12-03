"""Designations et identifiants d'une source Gaia.

Le service ne fabrique jamais d'association : il ne renvoie que les libelles
que SIMBAD a rattaches a l'identifiant Gaia exact demande, ou ceux qu'un
chargement precedent a enregistres pour cette meme source.

Etats renvoyes (le client les distingue explicitement) :

``ok``
    des designations sont disponibles (avec ou sans cache) ;
``empty``
    le service a repondu mais ne connait aucune designation ;
``unverified``
    la reponse ne contient pas l'identifiant Gaia demande : rien n'est stocke ;
``service_unavailable``
    SIMBAD est injoignable (ce n'est pas une absence de designation) ;
``offline_unavailable``
    mode hors ligne et aucune donnee en cache pour cette source.
"""

from src.catalogs.simbad import SimbadUnavailableError

from src.science.name_normalization import fold_designation


PROVIDER = "SIMBAD"

COMMON_NAME_PREFIX = "NAME "

NOTICE = (
    "Désignations renvoyées par SIMBAD pour cet identifiant Gaia exact. "
    "La liste n'est pas universellement exhaustive : elle ne contient que "
    "les catalogues que SIMBAD indexe."
)


#: prefixe -> (libelle de catalogue, nature, priorite d'affichage)
CATALOGS = (
    ("NAME ", "Nom usuel", "name", 0),
    ("Gaia DR3 ", "Gaia DR3", "gaia", 1),
    ("Gaia DR2 ", "Gaia DR2", "gaia", 1),
    ("Gaia EDR3 ", "Gaia EDR3", "gaia", 1),
    ("HIP ", "Hipparcos", "catalog", 2),
    ("HD ", "Henry Draper", "catalog", 3),
    ("GJ ", "Gliese-Jahreiss", "catalog", 4),
    ("Gl ", "Gliese", "catalog", 4),
    ("V* ", "Étoile variable", "catalog", 5),
    ("2MASS ", "2MASS", "catalog", 6),
    ("TYC ", "Tycho", "catalog", 7),
    ("UCAC4 ", "UCAC4", "catalog", 8),
    ("TIC ", "TIC", "catalog", 8),
    ("TOI ", "TOI", "catalog", 8),
    ("LHS ", "LHS", "catalog", 9),
    ("LTT ", "LTT", "catalog", 9),
    ("NLTT ", "NLTT", "catalog", 9),
    ("PM* ", "PM*", "catalog", 9),
    ("GSC ", "GSC", "catalog", 10),
    ("PPM ", "PPM", "catalog", 10),
    ("SAO ", "SAO", "catalog", 10),
    ("GCRV ", "GCRV", "catalog", 11),
    ("GEN# ", "GEN#", "catalog", 11),
    ("SKY# ", "SKY#", "catalog", 11),
    ("PLX ", "PLX", "catalog", 11),
    ("WISEA ", "WISEA", "catalog", 12),
    ("IRAS ", "IRAS", "catalog", 12),
    ("DENIS ", "DENIS", "catalog", 12),
    ("GALEX ", "GALEX", "catalog", 12),
    ("** ", "Système double (WDS)", "catalog", 13),
    ("* ", "Étoile (catalogue)", "catalog", 14),
    ("BD", "Bonner Durchmusterung", "catalog", 14),
    ("CD", "Cordoba Durchmusterung", "catalog", 14),
    ("CPD", "Cape Photographic", "catalog", 14),
)


def classify(identifier):
    """Classe un libelle SIMBAD sans en modifier le texte."""

    for prefix, catalog, kind, priority in CATALOGS:

        if identifier.startswith(prefix):
            return {
                "value": identifier,
                "catalog": catalog,
                "kind": kind,
                "priority": priority
            }

    return {
        "value": identifier,
        "catalog": "Autre catalogue",
        "kind": "other",
        "priority": 20
    }


def build_designations(identifiers):
    """Dedoublonne les libelles identiques et les ordonne du plus connu au plus specialise."""

    seen = set()

    designations = []

    for identifier in identifiers:

        text = str(identifier).strip()

        if not text or text in seen:
            continue

        seen.add(text)

        item = classify(text)

        item["folded"] = fold_designation(text)

        designations.append(item)

    designations.sort(
        key=lambda item: (
            item["priority"],
            item["folded"]
        )
    )

    return designations


def common_name(designations):
    """Nom usuel le plus explicite parmi les entrees NAME.

    SIMBAD renvoie souvent une forme abregee et une forme complete
    (NAME Proxima Cen et NAME Proxima Centauri) : la plus longue est retenue,
    puis l'ordre alphabetique departage les egalites.
    """

    names = [
        item["value"][len(COMMON_NAME_PREFIX):].strip()
        for item in designations
        if item["kind"] == "name"
    ]

    if not names:
        return None

    return sorted(names, key=lambda name: (-len(name), name))[0]


class AstronomicalDesignations:

    def __init__(self, catalogue, cache, resolver):

        self.catalogue = catalogue
        self.cache = cache
        self.resolver = resolver

        # Acces par colonne, pas par ligne : `catalogue.iloc[index]` renvoie
        # une Serie qui convertit l'identifiant Gaia en float64 et perd ses
        # derniers chiffres (5853498713190525696 -> 5853498713190525952).
        # L'identifiant doit rester exact, sinon la verification d'association
        # avec SIMBAD refuse - a juste titre - toutes les reponses.
        self.source_ids = catalogue["source_id"].to_numpy(
            dtype="int64",
            copy=False
        )

    def source_id_for(self, index):

        return str(int(self.source_ids[index]))

    def find(self, designation):

        return self.cache.find(designation)

    def remember(self, gaia_id, identifiers, fetched_at, server=None):
        """Enregistre des designations obtenues pour cet identifiant Gaia exact."""

        return self.cache.put(
            gaia_id,
            {
                "gaia_id": gaia_id,
                "identifiers": list(identifiers),
                "provider": PROVIDER,
                "server": server,
                "fetched_at": fetched_at
            }
        )

    def _response(
        self,
        index,
        gaia_id,
        identifiers,
        status,
        from_cache,
        offline=False,
        server=None,
        fetched_at=None
    ):

        designations = build_designations(identifiers)

        return {
            "status": status,
            "index": index,
            "gaia_id": gaia_id,
            "common_name": common_name(designations),
            "designations": designations,
            "count": len(designations),
            "provider": PROVIDER,
            "server": server,
            "fetched_at": fetched_at,
            "from_cache": from_cache,
            "offline": offline,
            "notice": NOTICE
        }

    def for_index(self, index, offline=False):

        gaia_id = self.source_id_for(index)

        entry = self.cache.get(gaia_id)

        if entry is not None:

            return self._response(
                index,
                gaia_id,
                entry["identifiers"],
                "ok",
                True,
                offline=offline,
                server=entry.get("server"),
                fetched_at=entry.get("fetched_at")
            )

        if offline:

            return self._response(
                index,
                gaia_id,
                [],
                "offline_unavailable",
                False,
                offline=True
            )

        try:

            result = self.resolver.resolve_designations(gaia_id)

        except SimbadUnavailableError:

            return self._response(
                index,
                gaia_id,
                [],
                "service_unavailable",
                False
            )

        if result.get("status") == "empty":

            return self._response(
                index,
                gaia_id,
                [],
                "empty",
                False,
                server=result.get("server"),
                fetched_at=result.get("fetched_at")
            )

        if result.get("status") != "ok":

            return self._response(
                index,
                gaia_id,
                [],
                "unverified",
                False
            )

        identifiers = result["identifiers"]

        if not identifiers:

            return self._response(
                index,
                gaia_id,
                [],
                "empty",
                False,
                server=result.get("server"),
                fetched_at=result.get("fetched_at")
            )

        try:

            self.remember(
                gaia_id,
                identifiers,
                result["fetched_at"],
                result.get("server")
            )

        except (OSError, ValueError):
            # Le cache ne doit jamais empecher l'affichage des donnees.
            pass

        return self._response(
            index,
            gaia_id,
            identifiers,
            "ok",
            False,
            server=result.get("server"),
            fetched_at=result.get("fetched_at")
        )
