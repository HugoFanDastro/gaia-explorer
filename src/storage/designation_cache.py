"""Cache persistant des designations astronomiques, indexe par identifiant Gaia.

Le fichier vit dans le repertoire de cache du projet (``CACHE_DIR``), jamais
dans le depot. Il ne contient que des libelles publics renvoyes par SIMBAD et
leur provenance, jamais de secret ni de donnee personnelle.

Trois garanties recherchees :

- une designation n'est associee qu'a l'identifiant Gaia exact pour lequel
  SIMBAD l'a renvoyee ; aucune association par proximite n'est fabriquee ;
- le cache est ecrit de facon atomique, comme le cache de noms existant ;
- les entrees sont validees au chargement, donc un fichier corrompu est
  signale au lieu d'etre servi silencieusement.
"""

import json
import re

from pathlib import Path
from threading import RLock
from uuid import uuid4

from config.settings import CACHE_DIR, GAIA_RELEASE
from src.science.name_normalization import fold_designation
from src.storage.cache import check_storage


DESIGNATION_CACHE_PATH = (
    CACHE_DIR
    / "simbad"
    / (
        "designations.json"
        if GAIA_RELEASE == "DR3"
        else f"designations_{GAIA_RELEASE.lower()}.json"
    )
)

MAX_IDENTIFIERS = 500

MAX_IDENTIFIER_LENGTH = 200

_GAIA_ID = re.compile(r"^[0-9]{1,19}$")


def validate_gaia_id(value):

    if not isinstance(value, str) or not _GAIA_ID.fullmatch(value):
        raise ValueError("Identifiant Gaia invalide.")

    if not 0 < int(value) <= 2**63 - 1:
        raise ValueError("Identifiant Gaia hors bornes.")

    return value


def validate_payload(gaia_id, payload):

    if not isinstance(payload, dict):
        raise ValueError("Entree de cache invalide.")

    if payload.get("gaia_id") != gaia_id:
        raise ValueError("Entree de cache incoherente.")

    if payload.get("gaia_release", GAIA_RELEASE) != GAIA_RELEASE:
        raise ValueError(
            "Version Gaia incompatible dans le cache."
        )

    if payload.get("provider") != "SIMBAD":
        raise ValueError("Provenance inconnue.")

    fetched_at = payload.get("fetched_at")

    if not isinstance(fetched_at, str) or not fetched_at:
        raise ValueError("Date de recuperation absente.")

    identifiers = payload.get("identifiers")

    if not isinstance(identifiers, list) or not identifiers:
        raise ValueError("Liste de designations vide.")

    if len(identifiers) > MAX_IDENTIFIERS:
        raise ValueError("Trop de designations pour une source.")

    cleaned = []

    for identifier in identifiers:

        if not isinstance(identifier, str):
            raise ValueError("Designation invalide.")

        text = identifier.strip()

        if not text or len(text) > MAX_IDENTIFIER_LENGTH:
            raise ValueError("Designation invalide.")

        cleaned.append(text)

    return cleaned


class DesignationCache:

    def __init__(self, path=DESIGNATION_CACHE_PATH):

        self.path = Path(path)

        self.lock = RLock()

        self.entries = {}

        self.index = {}

        self.load()

    def load(self):

        with self.lock:

            if not self.path.exists():
                return

            try:

                data = json.loads(
                    self.path.read_text(encoding="utf-8")
                )

                if not isinstance(data, dict):
                    raise ValueError("Format de cache invalide.")

                for key, entry in data.items():

                    validate_gaia_id(key)
                    validate_payload(key, entry)

                self.entries = data
                self._reindex()

            except Exception as error:

                raise RuntimeError(
                    f"Cache de designations invalide : {error}"
                ) from error

    def _reindex(self):

        index = {}

        for gaia_id, entry in self.entries.items():

            for identifier in entry["identifiers"]:

                folded = fold_designation(identifier)

                if not folded:
                    continue

                index.setdefault(folded, set()).add(gaia_id)

                # Un nom usuel est aussi recherchable sans son prefixe NAME,
                # comme le tape l'utilisateur.
                if identifier.startswith("NAME "):

                    bare = fold_designation(identifier[5:])

                    if bare:
                        index.setdefault(bare, set()).add(gaia_id)

        self.index = index

    def get(self, gaia_id):

        validate_gaia_id(gaia_id)

        with self.lock:

            entry = self.entries.get(gaia_id)

            if entry is None:
                return None

            return json.loads(json.dumps(entry))

    def put(self, gaia_id, payload):

        validate_gaia_id(gaia_id)

        validate_payload(gaia_id, payload)

        if payload.get("gaia_release", GAIA_RELEASE) != GAIA_RELEASE:
            raise ValueError(
                "Version Gaia incompatible dans le resultat."
            )

        with self.lock:

            updated = dict(self.entries)

            entry = json.loads(json.dumps(payload))
            entry["gaia_release"] = GAIA_RELEASE

            updated[gaia_id] = entry

            self._save(updated)

            self.entries = updated
            self._reindex()

        return True

    def find(self, designation):
        """Identifiants Gaia dont une designation repliee correspond exactement."""

        folded = fold_designation(designation)

        if not folded:
            return []

        with self.lock:

            return sorted(
                self.index.get(folded, set()),
                key=int
            )

    def _save(self, entries):

        content = json.dumps(
            entries,
            ensure_ascii=False,
            indent=2,
            sort_keys=True
        ).encode("utf-8")

        check_storage(extra_bytes=len(content))

        self.path.parent.mkdir(parents=True, exist_ok=True)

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
