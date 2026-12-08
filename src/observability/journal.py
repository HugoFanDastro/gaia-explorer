"""Journal structure des acquisitions Gaia (OBS01).

Format
------
JSON Lines : un evenement par ligne, UTF-8, en ajout seul. Le fichier vit hors
du depot, dans ``<DATA_DIR>/logs/acquisition/<release>/``. Chaque ligne porte
un numero de version (``v``), le nom du format (``schema``), l'identifiant de
session, un numero de sequence croissant, l'horodatage UTC et le temps ecoule
depuis l'ouverture du journal (horloge monotone).

Pourquoi JSON Lines
-------------------
- une ligne = un evenement : une interruption brutale laisse un fichier
  partiel mais valide ligne a ligne, sans structure a reparer ;
- ajout seul et sans index : aucun fichier a reecrire, aucun verrou ;
- lisible par un humain, analysable par ``pandas.read_json(lines=True)``,
  ``jq`` ou n'importe quel outil de journalisation ;
- un ajout de champ ne casse pas les lecteurs existants, et un changement
  incompatible s'annonce par ``v``.

Evolution prevue : ``v`` reste 1 tant que les evenements existants gardent leur
sens ; un champ nouveau est facultatif ; un evenement nouveau est ajoute sans
toucher aux anciens. Un changement de structure (imbrication, unites) ouvre un
``v`` superieur, et les deux versions restent lisibles cote a cote.

Confidentialite
---------------
Aucun chemin absolu, aucun nom d'utilisateur, aucun secret n'est ecrit : les
chemins sont relatifs a ``DATA_DIR`` ou masques (``<data>``, ``<home>``,
``<user>``), et la machine est designee par une empreinte courte de son nom.
Le texte d'une requete ADQL ne contient que des identifiants numeriques et des
noms de colonnes ; il est normalise sur une ligne.

Robustesse
----------
Une panne d'ecriture du journal ne doit jamais interrompre une acquisition :
les erreurs sont comptees et exposees, pas propagees. Chaque evenement est
ecrit puis synchronise sur disque immediatement (cout mesure et documente dans
``docs/observability.md``).
"""

from __future__ import annotations

import json
import os
import re
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from hashlib import sha256
from importlib import metadata
from pathlib import Path
from platform import node, python_version, system, machine
from time import perf_counter
from uuid import uuid4

from config.settings import DATA_DIR

SCHEMA = "gaia-explorer/acquisition-journal"
VERSION = 1

# Nombre d'echecs d'ecriture consecutifs au-dela duquel le journal se tait.
MAX_WRITE_ERRORS = 3

_REGION = ContextVar("journal_region", default=None)

_GIT_COMMIT = None


def utc_now() -> str:
    """Horodatage UTC ISO 8601 a la milliseconde."""

    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def host_id() -> str:
    """Identifiant court de la machine, sans exposer son nom."""

    return sha256(node().encode("utf-8")).hexdigest()[:12]


def git_commit() -> str | None:
    """Commit Git du code en cours d'execution, si le depot est disponible."""

    global _GIT_COMMIT

    if _GIT_COMMIT is not None:
        return _GIT_COMMIT or None

    try:

        import subprocess

        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).resolve().parents[2],
            capture_output=True,
            text=True,
            timeout=5,
            check=False
        )

        _GIT_COMMIT = result.stdout.strip() if result.returncode == 0 else ""

    except Exception:

        _GIT_COMMIT = ""

    return _GIT_COMMIT or None


def package_version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except Exception:
        return None


def runtime_metadata() -> dict:
    """Versions logicielles utiles a la reproductibilite."""

    return {
        "python": python_version(),
        "system": system(),
        "machine": machine(),
        "host": host_id(),
        "pandas": package_version("pandas"),
        "pyarrow": package_version("pyarrow"),
        "numpy": package_version("numpy"),
        "astropy": package_version("astropy"),
        "requests": package_version("requests"),
        "git_commit": git_commit()
    }


def _redaction_pairs() -> list:
    pairs = [(str(DATA_DIR), "<data>")]

    try:
        pairs.append((str(Path.home()), "<home>"))
    except Exception:
        pass

    for variable in ("USERPROFILE", "USERNAME", "USER"):

        value = os.environ.get(variable)

        if value and len(value) > 2:
            pairs.append((value, "<user>"))

    pairs.sort(key=lambda pair: len(pair[0]), reverse=True)

    return pairs


_ABSOLUTE_PATH = re.compile(r"[A-Za-z]:\\[^\s\"',;)]*")

# Seuls les prefixes prives sont masques en entier : ``<data>`` designe la
# racine des donnees, dont le nom n'identifie personne.
_MASKED_PATH = re.compile(r"<(?:home|user)>[^\s\"',;)]*")


def redact(value):
    """Retire d'une valeur les chemins absolus et les noms d'utilisateur."""

    if isinstance(value, str):

        text = " ".join(value.split()) if "\n" in value else value

        for prefix, token in _redaction_pairs():
            text = text.replace(prefix, token)
            text = text.replace(prefix.replace("\\", "/"), token)

        # Ce qui suit un prefixe masque reste un chemin prive : le nom du
        # dossier racine du projet n'a pas a figurer dans un journal.
        text = _MASKED_PATH.sub("<path>", text)

        return _ABSOLUTE_PATH.sub("<path>", text)

    if isinstance(value, dict):
        return {key: redact(item) for key, item in value.items()}

    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]

    return value


def journal_path(data_dir, release_name: str, session_id: str) -> Path:
    """Chemin d'un journal de session, hors du depot."""

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    return (
        Path(data_dir)
        / "logs"
        / "acquisition"
        / str(release_name)
        / f"{stamp}_{session_id}.jsonl"
    )


class NullJournal:
    """Journal inactif : meme interface, aucun effet."""

    active = False
    path = None
    session_id = None
    events = 0
    write_errors = 0

    def record(self, event, **fields):
        return None

    def close(self):
        return None

    def new_id(self) -> str:
        return uuid4().hex[:12]


NULL_JOURNAL = NullJournal()


class AcquisitionJournal:
    """Journal d'une session d'acquisition."""

    active = True

    def __init__(self, path, session_id=None, meta=None):

        self.path = Path(path)
        self.session_id = session_id or uuid4().hex[:12]
        self.events = 0
        self.write_errors = 0
        self._silent = False
        self._start = perf_counter()
        self._handle = None

        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = self.path.open("a", encoding="utf-8", newline="\n")

        self.record("session_start", **(meta or {}))

    def new_id(self) -> str:
        return uuid4().hex[:12]

    def record(self, event, **fields):

        if self._silent:
            return None

        payload = {
            "v": VERSION,
            "schema": SCHEMA,
            "session": self.session_id,
            "seq": self.events + 1,
            "utc": utc_now(),
            "elapsed_s": round(perf_counter() - self._start, 6),
            "event": event
        }

        region = _REGION.get()

        if region is not None and "region" not in fields:
            payload["region"] = region

        payload.update(redact(fields))

        try:

            self._handle.write(
                json.dumps(payload, ensure_ascii=False, default=str) + "\n"
            )
            self._handle.flush()
            os.fsync(self._handle.fileno())
            self.events += 1

            return payload

        except Exception:

            self.write_errors += 1

            if self.write_errors >= MAX_WRITE_ERRORS:
                self._silent = True

            return None

    def close(self, **fields):

        self.record("session_end", **fields)

        try:

            if self._handle is not None:
                self._handle.close()

        except Exception:

            pass

        finally:

            self._handle = None


@contextmanager
def region_scope(region_id):
    """Ajoute automatiquement la region courante aux evenements emis."""

    token = _REGION.set(region_id)

    try:
        yield

    finally:
        _REGION.reset(token)


def journaling_enabled() -> bool:
    """Journalisation active par defaut, desactivable par ``GAIA_JOURNAL=0``.

    Le drapeau existe pour isoler les tests et les outils : une acquisition
    reelle journalise sans qu'aucune option ne soit passee.
    """

    value = os.environ.get("GAIA_JOURNAL", "1").strip().lower()

    return value not in ("0", "false", "off", "no")


def _default_release():
    """Release implicite : celle de la configuration (DR3)."""

    try:

        from config.releases import get_release
        from config.settings import GAIA_RELEASE

        return get_release(GAIA_RELEASE)

    except Exception:

        from types import SimpleNamespace

        from config.settings import GAIA_SOURCE_TABLE

        return SimpleNamespace(
            name="DR3",
            data_dir=DATA_DIR,
            source_table=GAIA_SOURCE_TABLE,
            tap_url=None,
            schema_tag=None,
            columns=()
        )


def open_journal(release=None, meta=None, enabled=None):
    """Ouvre le journal d'une session, y compris pour la release implicite.

    Un echec d'ouverture (disque plein, droits) rend un journal inactif :
    l'acquisition continue, la tracabilite est signalee comme absente.
    """

    if enabled is None:
        enabled = journaling_enabled()

    if not enabled:
        return NULL_JOURNAL

    if release is None:
        release = _default_release()

    data_dir = getattr(release, "data_dir", None) or DATA_DIR

    name = getattr(release, "name", "unknown")
    session_id = uuid4().hex[:12]
    session_meta = {
        "release": name,
        "source_table": getattr(release, "source_table", None),
        "tap_url": getattr(release, "tap_url", None),
        "schema_tag": getattr(release, "schema_tag", None),
        "columns": list(getattr(release, "columns", ())),
        "runtime": runtime_metadata()
    }

    session_meta.update(meta or {})

    try:

        return AcquisitionJournal(
            journal_path(data_dir, name, session_id),
            session_id=session_id,
            meta=session_meta
        )

    except Exception as error:

        print(
            f"Journal indisponible ({type(error).__name__}) : "
            "la session ne sera pas tracee.",
            flush=True
        )

        return NULL_JOURNAL

