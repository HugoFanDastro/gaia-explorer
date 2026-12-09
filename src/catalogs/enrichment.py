"""ACQ02 — enrichissement du catalogue DR4 local par identifiant.

Le catalogue local reste la reference : on ne retélécharge pas la selection,
on demande cinq colonnes pour des identifiants deja presents, en lots
ordonnes, reprenables et verifies.

Regles tenues ici, parce qu'elles sont faciles a perdre :

- les identifiants restent des entiers signes 64 bits de bout en bout ; aucune
  conversion en flottant n'est acceptee, ni a la lecture, ni a l'ecriture ;
- une colonne absente, un type inattendu ou une reponse partielle font echouer
  le lot : rien n'est complete par une valeur arbitraire ;
- un lot deja ecrit n'est jamais reecrit ; il est relu et revalide avant
  d'etre compte comme acquis ;
- les lots sont nommes par leur premier identifiant trie, ce qui rend la
  reprise independante de l'ordre d'arrivee des reponses.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

SOURCE_TABLE = "gaiadr4.gaia_source"

# Colonnes demandees, dans l'ordre du schema officiel. `astrometric_params_solved`
# est le nom DR3 : il n'existe pas en DR4 et ne doit jamais etre demande.
COLUMNS = [
    "source_id",
    "astrometry_origin",
    "astrometric_params",
    "astrometric_sigma5d_max",
    "astrometric_gof_al"
]

NUMERIC_COLUMNS = [
    "astrometric_params",
    "astrometric_sigma5d_max",
    "astrometric_gof_al"
]

# Types Arrow ecrits sur disque, independants de la plateforme.
ARROW_SCHEMA = pa.schema(
    [
        ("source_id", pa.int64()),
        ("astrometry_origin", pa.string()),
        ("astrometric_params", pa.int16()),
        ("astrometric_sigma5d_max", pa.float32()),
        ("astrometric_gof_al", pa.float32())
    ]
)

DEFAULT_BATCH_SIZE = 1000

BATCH_PREFIX = "batch_"


class EnrichmentError(RuntimeError):
    """Reponse inutilisable : schema, type, doublon ou couverture."""


def utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def sha256_file(path, block=1024 * 1024) -> str:

    digest = sha256()

    with Path(path).open("rb") as handle:

        for chunk in iter(lambda: handle.read(block), b""):
            digest.update(chunk)

    return digest.hexdigest()


def catalogue_ids(path) -> np.ndarray:
    """Identifiants du catalogue local, en entiers exacts, tries."""

    column = pq.read_table(Path(path), columns=["source_id"]).column("source_id")

    if column.type != pa.int64():
        raise EnrichmentError(
            f"source_id doit etre int64, recu {column.type}"
        )

    return np.sort(column.to_numpy().astype("int64"))


def plan_batches(ids, size=DEFAULT_BATCH_SIZE) -> list:

    if size < 1:
        raise EnrichmentError("taille de lot invalide")

    ordered = np.sort(np.asarray(ids, dtype="int64"))

    return [ordered[start:start + size] for start in range(0, len(ordered), size)]


def batch_name(ids) -> str:
    """Nom stable, derive du plus petit identifiant du lot."""

    return f"{BATCH_PREFIX}{int(np.min(ids)):019d}.parquet"


def identifier_list(ids) -> str:
    """Liste ADQL d'entiers exacts, sans notation scientifique ni flottant."""

    return ", ".join(str(int(value)) for value in ids)


def build_query(ids, table=SOURCE_TABLE) -> str:
    """ADQL d'un lot : cinq colonnes, une liste d'identifiants explicite."""

    columns = ", ".join(COLUMNS)

    return (
        f"SELECT {columns} FROM {table} "
        f"WHERE source_id IN ({identifier_list(ids)})"
    )


def coerce(frame) -> pd.DataFrame:
    """Applique les types publies, sans convertir un identifiant en flottant."""

    missing = [name for name in COLUMNS if name not in frame.columns]

    if missing:
        raise EnrichmentError(
            "colonnes absentes de la reponse : " + ", ".join(missing)
        )

    frame = frame[list(COLUMNS)].copy()

    identifiers = frame["source_id"]

    if identifiers.dtype.kind == "f":
        raise EnrichmentError(
            "source_id recu en flottant : conversion interdite"
        )

    if identifiers.dtype.kind not in ("i", "u"):
        raise EnrichmentError(
            f"source_id de type inattendu : {identifiers.dtype}"
        )

    assert np.all(np.abs(identifiers.to_numpy()) < 2 ** 63)

    frame["source_id"] = identifiers.astype("int64")

    origin = frame["astrometry_origin"].astype("string")

    if origin.isna().any():
        raise EnrichmentError("astrometry_origin vide dans la reponse")

    frame["astrometry_origin"] = origin.astype(str)

    for name in NUMERIC_COLUMNS:

        values = pd.to_numeric(frame[name], errors="raise")

        if name == "astrometric_params":
            frame[name] = values.astype("int16")
        else:
            frame[name] = values.astype("float32")

    return frame.reset_index(drop=True)


def parse_batch(frame, requested) -> tuple:
    """Valide une reponse de lot et rend (table propre, compte rendu)."""

    requested = np.asarray(requested, dtype="int64")

    frame = coerce(frame)

    duplicated = int(frame["source_id"].duplicated().sum())

    if duplicated:
        raise EnrichmentError(
            f"{duplicated} identifiant(s) en doublon dans la reponse"
        )

    unexpected = np.setdiff1d(frame["source_id"].to_numpy(), requested)

    if len(unexpected):
        raise EnrichmentError(
            f"{len(unexpected)} identifiant(s) non demandes dans la reponse"
        )

    found = np.intersect1d(frame["source_id"].to_numpy(), requested)
    missing = np.setdiff1d(requested, found)

    frame = frame.sort_values("source_id").reset_index(drop=True)

    report = {
        "requested": int(len(requested)),
        "returned": int(len(frame)),
        "found": int(len(found)),
        "missing": int(len(missing)),
        "missing_ids": [int(value) for value in missing[:20]],
        "duplicates": 0,
        "unexpected": 0,
        "origins": sorted(frame["astrometry_origin"].unique().tolist())
    }

    return frame, report


def write_batch(path, frame) -> dict:
    """Ecrit un lot atomiquement et rend sa fiche d'integrite."""

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    table = pa.Table.from_pandas(frame, schema=ARROW_SCHEMA, preserve_index=False)

    partial = path.with_suffix(".partial")
    pq.write_table(table, partial, compression="zstd")
    partial.replace(path)

    return {
        "file": path.name,
        "rows": int(table.num_rows),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path)
    }


def read_batch(path) -> pd.DataFrame:
    """Relit un lot et refuse un schema different de celui ecrit."""

    table = pq.read_table(Path(path))

    if not table.schema.equals(ARROW_SCHEMA, check_metadata=False):
        raise EnrichmentError(
            f"schema de lot inattendu dans {Path(path).name}"
        )

    return table.to_pandas()


def existing_batches(directory) -> dict:
    """Lots deja sur disque, indexes par nom, triage stable."""

    directory = Path(directory)

    if not directory.is_dir():
        return {}

    return {
        path.name: path
        for path in sorted(directory.glob(f"{BATCH_PREFIX}*.parquet"))
    }


def format_seconds(seconds) -> str:

    if seconds is None or not np.isfinite(seconds) or seconds < 0:
        return "--:--:--"

    return str(timedelta(seconds=int(seconds))).rjust(8, "0")


class Progress:
    """Compteurs reels : lots, lignes, octets, duree, debit, ETA."""

    def __init__(self, batches, expected_rows):

        self.batches = int(batches)
        self.expected_rows = int(expected_rows)
        self.done = 0
        self.rows = 0
        self.bytes = 0
        self.failed = 0
        self.resumed = 0
        self.started = time.perf_counter()

    def elapsed(self) -> float:
        return time.perf_counter() - self.started

    def add(self, rows, bytes_, resumed=False):

        self.done += 1
        self.rows += int(rows)
        self.bytes += int(bytes_)

        if resumed:
            self.resumed += 1

    def fail(self):
        self.done += 1
        self.failed += 1

    def rate(self) -> float:
        elapsed = self.elapsed()
        return self.rows / elapsed if elapsed > 0 else 0.0

    def eta(self):
        elapsed = self.elapsed()

        if self.done == 0 or elapsed <= 0:
            return None

        remaining = self.batches - self.done

        return elapsed / self.done * remaining

    def percent(self) -> float:
        return 100.0 * self.rows / self.expected_rows if self.expected_rows else 0.0

    def line(self) -> str:

        return (
            f"{self.done}/{self.batches} lots ({self.percent():5.2f} %) "
            f"{self.rows} lignes validees "
            f"{self.bytes / 1e6:8.2f} MB "
            f"{format_seconds(self.elapsed())} "
            f"{self.rate():7.0f} l/s "
            f"ETA {format_seconds(self.eta())}"
            f"{' ' + str(self.failed) + ' echec(s)' if self.failed else ''}"
            f"{' ' + str(self.resumed) + ' repris' if self.resumed else ''}"
        )


def merge_batches(directory, expected_ids) -> tuple:
    """Concatene les lots valides et verifie la couverture exacte."""

    directory = Path(directory)
    expected = np.sort(np.asarray(expected_ids, dtype="int64"))

    frames = []

    for name, path in existing_batches(directory).items():
        frames.append(read_batch(path))

    if not frames:
        raise EnrichmentError("aucun lot valide a assembler")

    frame = pd.concat(frames, ignore_index=True)

    if frame["source_id"].duplicated().any():
        raise EnrichmentError("identifiants en doublon apres assemblage")

    frame = frame.sort_values("source_id").reset_index(drop=True)

    found = np.isin(expected, frame["source_id"].to_numpy())
    missing = expected[~found]

    report = {
        "batches": len(frames),
        "rows": int(len(frame)),
        "expected": int(len(expected)),
        "missing": int(len(missing)),
        "missing_ids": [int(value) for value in missing[:20]],
        "complete": bool(len(missing) == 0)
    }

    return frame, report


def write_table(path, frame) -> dict:
    """Ecrit la table assemblee et rend sa fiche d'integrite."""

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    table = pa.Table.from_pandas(frame, schema=ARROW_SCHEMA, preserve_index=False)

    partial = path.with_suffix(".partial")
    pq.write_table(table, partial, compression="zstd")
    partial.replace(path)

    return {
        "file": path.name,
        "rows": int(table.num_rows),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path)
    }


def write_manifest(path, payload) -> Path:

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    partial = path.with_suffix(".partial")
    partial.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8"
    )
    partial.replace(path)

    return path
