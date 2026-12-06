"""Suggestions de noms a la frappe, entierement locales.

Le moteur de recherche par nom ne resout qu'une egalite apres repliage : la
requete « Barnard » ne pouvait donc pas trouver « Barnard's Star ». Ce module
ajoute une autocompletion qui complete la recherche sans la remplacer.

Ordre de pertinence, du plus sur au plus approximatif :

``exact``
    le libelle connu (nom deja resolu, designation en cache) est la requete ;
``alias``
    un alias documente de la table ``name_aliases`` est exactement la requete ;
``prefix``
    la requete commence un mot du libelle, ou le libelle entier ;
``partial``
    le libelle contient la requete, ou chacun de ses mots commence un mot du
    libelle (« barnard star » pour « Barnard's Star ») ;
``approximate``
    un mot du libelle est a distance d'edition bornee, avec la meme initiale
    (« proxma » pour « Proxima »).

Quatre invariants :

- aucun acces reseau : tout vient des caches locaux et de la table d'alias,
  donc une frappe ne declenche jamais de requete SIMBAD ;
- aucune selection automatique : ce module ne renvoie que des candidats, et
  l'interface n'en selectionne un que sur un clic explicite ;
- les identifiants Gaia restent du texte, jamais un flottant, pour que
  ``5853498713190525696`` garde ses derniers chiffres ;
- les suggestions ne couvrent que les noms deja connus localement, ce que la
  reponse dit explicitement (``local_only`` et ``notice``) : elles ne
  pretendent pas representer tout SIMBAD.
"""

from src.science.name_aliases import NAME_ALIASES

from src.science.name_normalization import fold_designation

from src.science.search_validation import validate_search_text


MIN_QUERY_LENGTH = 2

PARTIAL_MIN_LENGTH = 3

FUZZY_MIN_LENGTH = 4

FUZZY_MAX_DISTANCE = 2

DEFAULT_LIMIT = 8

MAX_LIMIT = 20

NOTICE = (
    "Suggestions locales : cache et alias documentés ; "
    "couverture partielle de SIMBAD."
)

#: palier -> rang de tri (0 = plus pertinent)
TIER_RANK = {
    "exact": 0,
    "alias": 1,
    "prefix": 2,
    "partial": 3,
    "approximate": 4
}

#: nature d'une entree -> departage a palier et distance egaux
KIND_WEIGHT = {
    "name": 0,
    "designation": 1,
    "alias": 2
}

COMMON_NAME_PREFIX = "NAME "

GAIA_PREFIX = "Gaia "


def fold_match(value):
    """Repliage de comparaison : accents, casse, article et apostrophes.

    « Barnard's Star » et « barnards star » se rejoignent : l'apostrophe est
    retiree au lieu d'etre remplacee par une espace, pour que « barnard »
    reste un prefixe du mot « barnards ».
    """

    folded = fold_designation(value)

    if not folded:
        return ""

    if folded.startswith("name "):
        folded = folded[len("name "):]

    return folded.replace("'", "").strip()


def tokens_of(folded):
    """Mots d'un libelle replie, vides retires."""

    return tuple(token for token in folded.split() if token)


def edit_distance(left, right, limit=FUZZY_MAX_DISTANCE):
    """Distance de Levenshtein bornee ; renvoie ``limit + 1`` au-dela."""

    if abs(len(left) - len(right)) > limit:
        return limit + 1

    previous = list(range(len(right) + 1))

    for row, left_character in enumerate(left, 1):

        current = [row]
        best = row

        for column, right_character in enumerate(right, 1):

            cost = 0 if left_character == right_character else 1

            value = min(
                previous[column] + 1,
                current[column - 1] + 1,
                previous[column - 1] + cost
            )

            current.append(value)

            if value < best:
                best = value

        if best > limit:
            return limit + 1

        previous = current

    return previous[-1]


def _match_variant(query, folded):
    """Palier de correspondance entre la requete repliee et un libelle replie."""

    if query == folded:
        return ("exact", 0)

    tokens = tokens_of(folded)

    if len(query) >= MIN_QUERY_LENGTH and (
        folded.startswith(query) or
        any(token.startswith(query) for token in tokens)
    ):
        return ("prefix", len(folded) - len(query))

    if len(query) >= PARTIAL_MIN_LENGTH:

        if query in folded:
            return ("partial", len(folded) - len(query))

        parts = query.split()

        if len(parts) > 1 and all(
            any(token.startswith(part) for token in tokens)
            for part in parts
        ):
            return ("partial", len(folded) - len(query))

    if len(query) >= FUZZY_MIN_LENGTH and tokens:

        best = None

        for token in tokens:

            # Meme initiale obligatoire : evite les rapprochements gratuits
            # entre mots sans rapport (« barn » et « yarn »).
            if not token or token[0] != query[0]:
                continue

            distance = edit_distance(query, token)

            if distance > FUZZY_MAX_DISTANCE:
                continue

            if best is None or distance < best:
                best = distance

        if best is not None:
            return ("approximate", best)

    return None


def match_entry(query, entry):
    """Meilleur palier entre une requete repliee et une entree d'index."""

    best = None

    for folded in entry["variants"]:

        result = _match_variant(query, folded)

        if result is None:
            continue

        tier, distance = result

        if tier == "exact" and entry["kind"] == "alias":
            tier = "alias"

        if best is None or (
            TIER_RANK[tier], distance
        ) < (
            TIER_RANK[best[0]], best[1]
        ):
            best = (tier, distance)

    return best


class NameSuggestions:

    def __init__(
        self,
        name_cache,
        catalogue_search,
        designations=None,
        alias_table=None
    ):

        self.name_cache = name_cache
        self.catalogue_search = catalogue_search
        self.designations = designations
        self.alias_table = (
            NAME_ALIASES if alias_table is None else alias_table
        )

        self._signature = None
        self._entries = []

    # --- index -----------------------------------------------------------

    def _entries_of(self, cache):

        if cache is None:
            return {}

        entries = getattr(cache, "entries", None)

        return entries if isinstance(entries, dict) else {}

    def _gaia_ids(self, name):
        """Identifiants Gaia connus localement pour ce libelle, sans reseau."""

        cache = self.name_cache

        if cache is not None:

            loose = getattr(cache, "get_loose", None)

            if loose is not None:

                entry = loose(name)

                if isinstance(entry, dict):

                    ids = entry.get("gaia_ids") or []

                    if len(ids) == 1 and isinstance(ids[0], str):
                        return [ids[0]]

        if self.designations is not None:

            find = getattr(self.designations, "find", None)

            if find is not None:

                found = find(name)

                if isinstance(found, list):
                    return list(found)

        return []

    def _entry(self, label, gaia_id, kind, origin, alias=None):

        gaia_id = str(gaia_id)

        if not gaia_id.isascii() or not gaia_id.isdigit():
            return None

        if not 0 < int(gaia_id) <= 2**63 - 1:
            return None

        folded = fold_match(label)

        if not folded:
            return None

        variants = [folded]

        alias_folded = fold_match(alias) if alias else ""

        if alias_folded and alias_folded not in variants:
            variants.append(alias_folded)

        return {
            "label": str(label).strip(),
            "folded": folded,
            "variants": tuple(variants),
            "gaia_id": gaia_id,
            "kind": kind,
            "origin": origin,
            "alias": alias
        }

    def _build(self):

        entries = []

        for key, entry in self._entries_of(self.name_cache).items():

            ids = entry.get("gaia_ids") or []

            if len(ids) != 1:
                continue

            label = entry.get("query") or key

            candidate = self._entry(
                label,
                ids[0],
                "name",
                "cache"
            )

            if candidate is not None:
                entries.append(candidate)

        for gaia_id, entry in self._entries_of(
            self.designations
        ).items():

            for identifier in entry.get("identifiers") or []:

                text = str(identifier).strip()

                # Les identifiants Gaia n'apportent rien a une recherche par
                # nom : le catalogue local les traite deja exactement.
                if not text or text.startswith(GAIA_PREFIX):
                    continue

                label = (
                    text[len(COMMON_NAME_PREFIX):].strip()
                    if text.startswith(COMMON_NAME_PREFIX)
                    else text
                )

                candidate = self._entry(
                    label,
                    gaia_id,
                    "designation",
                    "designations"
                )

                if candidate is not None:
                    entries.append(candidate)

        for label, value in self.alias_table.items():

            if not isinstance(value, (tuple, list)) or not value:
                continue

            canonical = value[0]

            ids = self._gaia_ids(canonical)

            if len(ids) != 1:
                continue

            candidate = self._entry(
                canonical,
                ids[0],
                "alias",
                "alias",
                alias=label
            )

            if candidate is not None:
                entries.append(candidate)

        selectable = []

        for entry in entries:

            if self.catalogue_search is not None:

                if self.catalogue_search.search(entry["gaia_id"]) is None:
                    continue

            selectable.append(entry)

        return selectable

    def _index(self):

        signature = (
            len(self._entries_of(self.name_cache)),
            len(self._entries_of(self.designations))
        )

        if signature != self._signature:
            self._entries = self._build()
            self._signature = signature

        return self._entries

    # --- interface publique ----------------------------------------------

    def suggest(self, query, limit=DEFAULT_LIMIT):

        query = validate_search_text(query)

        try:
            limit = int(limit)
        except (TypeError, ValueError):
            limit = DEFAULT_LIMIT

        limit = max(1, min(limit, MAX_LIMIT))

        response = {
            "query": query,
            "status": "ok",
            "local_only": True,
            "count": 0,
            "limit": limit,
            "candidates": [],
            "notice": NOTICE
        }

        folded = fold_match(query)

        # Un identifiant Gaia se cherche exactement : aucune suggestion.
        if query.isascii() and query.isdigit():
            return response

        if len(folded) < MIN_QUERY_LENGTH:
            return response

        scored = []

        for entry in self._index():

            match = match_entry(folded, entry)

            if match is None:
                continue

            tier, distance = match

            # A palier et distance egaux, un nom deja resolu passe avant une
            # designation de catalogue : « Barnard's Star » plutot que
            # « Barnard Star » pour la meme source.
            scored.append((
                (
                    TIER_RANK[tier],
                    KIND_WEIGHT[entry["kind"]],
                    distance,
                    len(entry["folded"]),
                    entry["folded"],
                    entry["gaia_id"]
                ),
                tier,
                entry
            ))

        scored.sort(key=lambda item: item[0])

        seen = set()

        for _, tier, entry in scored:

            if entry["gaia_id"] in seen:
                continue

            index = self.catalogue_search.search(entry["gaia_id"])

            if index is None:
                continue

            seen.add(entry["gaia_id"])

            response["candidates"].append({
                "gaia_id": entry["gaia_id"],
                "index": int(index),
                "label": entry["label"],
                "alias": entry["alias"],
                "match": tier,
                "origin": entry["origin"]
            })

            if len(response["candidates"]) >= limit:
                break

        response["count"] = len(response["candidates"])

        return response
