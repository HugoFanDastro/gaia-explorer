import re
from config.settings import GAIA_RELEASE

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

        query = str(query).strip()

        query = re.sub(
            rf"^Gaia\s+{re.escape(GAIA_RELEASE)}\s+",
            "",
            query,
            flags=re.IGNORECASE
        )

        if not re.fullmatch(r"[0-9]{1,19}", query):
            return None

        source_id = int(query)

        return self.index_by_id.get(source_id)
