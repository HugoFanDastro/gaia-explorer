
import json
import unicodedata

from pathlib import Path
from threading import RLock
from uuid import uuid4

from config.settings import CACHE_DIR, GAIA_RELEASE
from src.science.name_normalization import fold_designation
from src.storage.cache import check_storage


NAME_CACHE_PATH = (
    CACHE_DIR
    / "simbad"
    / (
        "name_index.json"
        if GAIA_RELEASE == "DR3"
        else f"name_index_{GAIA_RELEASE.lower()}.json"
    )
)


def normalize_name(name):

    name = unicodedata.normalize(
        "NFKC",
        str(name)
    )

    return " ".join(
        name.casefold().split()
    )


class NameCache:

    def __init__(self, path=NAME_CACHE_PATH):

        self.path = Path(path)
        self.lock = RLock()
        self.entries = {}
        self.folded = {}

        self.load()

    def load(self):

        with self.lock:

            if not self.path.exists():
                return

            try:

                data = json.loads(
                    self.path.read_text(
                        encoding="utf-8"
                    )
                )

                if not isinstance(data, dict):

                    raise ValueError(
                        "Format de cache invalide."
                    )

                for key, entry in data.items():

                    if not isinstance(entry, dict):

                        raise ValueError(
                            "Entree invalide."
                        )

                    if entry.get("status") != "resolved":

                        raise ValueError(
                            "Statut de cache invalide."
                        )

                    if entry.get("gaia_release", "DR3") != GAIA_RELEASE:
                        raise ValueError(
                            "Version Gaia incompatible dans le cache."
                        )

                    ids = entry.get("gaia_ids")

                    if (
                        not isinstance(ids, list)
                        or len(ids) != 1
                        or not isinstance(ids[0], str)
                        or not ids[0].isascii()
                        or not ids[0].isdigit()
                        or not 0 < int(ids[0]) <= 2**63 - 1
                    ):

                        raise ValueError(
                            "Identifiant Gaia invalide."
                        )

                    if normalize_name(
                        entry.get("query", "")
                    ) != key:

                        raise ValueError(
                            "Cle de cache incoherente."
                        )

                self.entries = data
                self._reindex()

            except Exception as error:

                raise RuntimeError(
                    f"Cache SIMBAD invalide : {error}"
                ) from error

    def _reindex(self):

        self.folded = {
            fold_designation(key): key
            for key in self.entries
        }

    def get(self, name):

        with self.lock:

            entry = self.entries.get(
                normalize_name(name)
            )

            if entry is None:
                return None

            return json.loads(
                json.dumps(entry)
            )

    def get_loose(self, name):
        """Comme `get`, mais insensible aux accents et a l'article initial."""

        entry = self.get(name)

        if entry is not None:
            return entry

        folded = fold_designation(name)

        with self.lock:

            key = self.folded.get(folded)

            if key is None:

                for article in ("l'", "le ", "la ", "les ", "the "):

                    if not folded.startswith(article):
                        continue

                    key = self.folded.get(
                        folded[len(article):].strip()
                    )

                    break

            if key is None:
                return None

            return json.loads(
                json.dumps(self.entries[key])
            )

    def put(self, result):

        if result.get("status") != "resolved":
            return False

        if result.get("gaia_release", "DR3") != GAIA_RELEASE:
            raise ValueError(
                "Version Gaia incompatible dans le resultat."
            )

        ids = result.get("gaia_ids")

        if (
            not isinstance(ids, list)
            or len(ids) != 1
            or not isinstance(ids[0], str)
            or not ids[0].isascii()
            or not ids[0].isdigit()
            or not 0 < int(ids[0]) <= 2**63 - 1
        ):

            raise ValueError(
                "Identifiant Gaia invalide."
            )

        key = normalize_name(
            result["query"]
        )

        if not key:
            raise ValueError("Nom vide.")

        with self.lock:

            updated = dict(self.entries)

            entry = json.loads(json.dumps(result))
            entry["gaia_release"] = GAIA_RELEASE

            updated[key] = entry

            self._save(updated)

            self.entries = updated
            self._reindex()

        return True

    def _save(self, entries):

        content = json.dumps(
            entries,
            ensure_ascii=False,
            indent=2
        ).encode("utf-8")

        check_storage(
            extra_bytes=len(content)
        )

        self.path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        temporary = self.path.with_name(
            f"{self.path.name}.{uuid4().hex}.tmp"
        )

        try:

            temporary.write_bytes(content)

            check_storage()

            temporary.replace(self.path)

        finally:

            if temporary.exists():
                temporary.unlink()

    def __len__(self):

        with self.lock:

            return len(self.entries)
