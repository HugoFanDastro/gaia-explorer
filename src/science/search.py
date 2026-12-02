import re

from config.settings import GAIA_RELEASE

from src.science.search_validation import (
    validate_search_text,
    MAX_GAIA_SOURCE_ID
)


class SourceSearch:

    def __init__(self, stars):

        self.index_by_id = {
            int(source_id): index
            for index, source_id in enumerate(
                stars["source_id"]
            )
        }

        if len(self.index_by_id) != len(stars):
            raise ValueError(
                "Identifiants Gaia dupliques."
            )

    def search(self, query):

        # Compatibilite avec les appels internes
        # utilisant directement un identifiant entier.

        if type(query) is int:
            query = str(query)

        try:

            query = validate_search_text(query)

        except ValueError:

            return None

        query = re.sub(
            rf"^Gaia\s+{re.escape(GAIA_RELEASE)}\s+",
            "",
            query,
            flags=re.IGNORECASE
        )

        if not re.fullmatch(r"[0-9]{1,19}", query):
            return None

        source_id = int(query)

        if not 0 < source_id <= MAX_GAIA_SOURCE_ID:
            return None

        return self.index_by_id.get(source_id)
