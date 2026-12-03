"""Recherche par nom : cache local, designations en cache, alias verifies, puis SIMBAD.

Ordre volontaire, du plus sur au plus distant :

1. un nom deja resolu (cache) et ses variantes sans accents ;
2. une designation deja enregistree pour une source du catalogue local
   (identifiants Hipparcos, Gliese, HD, 2MASS, noms usuels...) ;
3. un alias francais ou compose, ecrit a la main dans le module name_aliases ;
4. SIMBAD, en dernier recours et jamais en mode hors ligne.

Aucune etape ne devine : une designation ne correspond qu'a l'egalite apres
repliage (casse, accents, apostrophes, article initial). Une recherche qui
touche plusieurs sources renvoie le statut ambiguous avec des candidats
explicites, jamais une selection arbitraire.
"""

from src.science.name_aliases import resolve_alias

from src.science.search_validation import (
    validate_search_text
)


MAX_CANDIDATES = 5


class AstronomicalNameSearch:

    def __init__(
        self,
        source_search,
        resolver,
        cache,
        designations=None
    ):

        self.source_search = source_search
        self.resolver = resolver
        self.cache = cache
        self.designations = designations

    # --- outils internes -------------------------------------------------

    def _cached(self, name):

        entry = self.cache.get(name)

        if entry is not None:
            return entry

        loose = getattr(self.cache, "get_loose", None)

        if loose is None:
            return None

        result = loose(name)

        return result if isinstance(result, dict) else None

    def _designation_match(self, base, name):

        if self.designations is None:
            return None

        matches = self.designations.find(name)

        if not matches:
            return None

        local = []

        for gaia_id in matches:

            index = self.source_search.search(gaia_id)

            if index is not None:
                local.append((gaia_id, index))

        if not local:

            return {
                **base,
                "status": "not_in_local_catalogue",
                "gaia_ids": list(matches)
            }

        if len(local) > 1:

            return {
                **base,
                "status": "ambiguous",
                "gaia_ids": [gaia_id for gaia_id, _ in local],
                "candidates": [
                    {
                        "gaia_id": gaia_id,
                        "index": index,
                        "designation": name
                    }
                    for gaia_id, index in local[:MAX_CANDIDATES]
                ]
            }

        gaia_id, index = local[0]

        return {
            **base,
            "status": "found",
            "index": index,
            "gaia_ids": [gaia_id],
            "from_cache": True,
            "origin": "designations",
            "provider": "SIMBAD",
            "designation": name
        }

    def _from_result(self, base, result, from_cache, origin):

        response = dict(base)

        response["from_cache"] = from_cache
        response["origin"] = origin

        for key in (
            "provider",
            "server",
            "gaia_release",
            "resolved_at"
        ):

            if key in result:
                response[key] = result[key]

        response["gaia_ids"] = list(result.get("gaia_ids") or [])

        if result.get("status") != "resolved":

            response["status"] = result.get("status", "not_found")
            response["index"] = None

            return response

        index = self.source_search.search(
            response["gaia_ids"][0]
        )

        if index is None:

            response["status"] = "not_in_local_catalogue"
            response["index"] = None

        else:

            response["status"] = "found"
            response["index"] = index

        return response

    def _remember(self, result):
        """Complete le cache de designations avec une reponse SIMBAD verifiee."""

        if self.designations is None:
            return

        identifiers = result.get("identifiers") or []

        gaia_ids = result.get("gaia_ids") or []

        fetched_at = result.get("resolved_at")

        if not identifiers or len(gaia_ids) != 1:
            return

        if not isinstance(fetched_at, str) or not fetched_at:
            return

        try:

            self.designations.remember(
                gaia_ids[0],
                identifiers,
                fetched_at,
                result.get("server")
            )

        except (OSError, ValueError):
            # Le cache ne doit jamais faire echouer une recherche.
            pass

    # --- interface publique ----------------------------------------------

    def search(self, name, offline=False):

        name = validate_search_text(name)

        base = {
            "query": name,
            "index": None,
            "gaia_ids": [],
            "from_cache": False,
            "candidates": [],
            "origin": None,
            "designation": None,
            "alias_of": None,
            "alias_note": None
        }

        cached = self._cached(name)

        if cached is not None:

            return self._from_result(
                base,
                cached,
                True,
                "cache"
            )

        local = self._designation_match(base, name)

        if local is not None:
            return local

        alias = resolve_alias(name)

        if alias is not None:

            canonical, note = alias

            alias_base = {
                **base,
                "alias_of": canonical,
                "alias_note": note
            }

            cached = self._cached(canonical)

            if cached is not None:

                return self._from_result(
                    alias_base,
                    cached,
                    True,
                    "alias"
                )

            if offline:
                return {**alias_base, "status": "offline_unavailable"}

            result = self.resolver.resolve(canonical)

            if result.get("status") == "resolved":

                self.cache.put(result)
                self._remember(result)

            return self._from_result(
                alias_base,
                result,
                False,
                "alias"
            )

        if offline:
            return {**base, "status": "offline_unavailable"}

        result = self.resolver.resolve(name)

        if result.get("status") == "resolved":

            self.cache.put(result)
            self._remember(result)

        return self._from_result(
            base,
            result,
            False,
            "simbad"
        )
