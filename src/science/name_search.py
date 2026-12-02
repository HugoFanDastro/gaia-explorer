from src.science.search_validation import (
    validate_search_text
)


class AstronomicalNameSearch:

    def __init__(
        self,
        source_search,
        resolver,
        cache
    ):

        self.source_search = source_search
        self.resolver = resolver
        self.cache = cache

    def search(self, name, offline=False):

        name = validate_search_text(name)

        result = self.cache.get(name)

        from_cache = result is not None

        if result is None:

            if offline:

                return {
                    "query": name,
                    "status": "offline_unavailable",
                    "index": None,
                    "gaia_ids": [],
                    "from_cache": False
                }

            result = self.resolver.resolve(name)

            if result["status"] == "resolved":

                self.cache.put(result)

        response = dict(result)

        response["from_cache"] = from_cache
        response["index"] = None

        if result["status"] != "resolved":

            return response

        source_id = result["gaia_ids"][0]

        index = self.source_search.search(
            source_id
        )

        if index is None:

            response["status"] = (
                "not_in_local_catalogue"
            )

        else:

            response["status"] = "found"
            response["index"] = index

        return response
