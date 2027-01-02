"""ACQ03 — enrichissements astrométriques DR4 et relations Source Environment.

Deux enrichissements independants, joints par ``source_id`` local exact :

- ACQ03a : diagnostics astrometriques de ``gaiadr4.gaia_source`` pour les
  1 864 797 identifiants du catalogue local ;
- ACQ03b : relations primaire/secondaire de
  ``gaiadr4.gaia_source_environment`` pour les 1 061 587 sources locales
  d'origine ``gaia_source_environment``. La jointure officielle passe par
  ``gaia_source.winning_source_id_astro = gaia_source_environment.source_id``
  (les identifiants SE portent un numero de composante dans les bits 1-7).

Regles tenues ici :

- ``source_id`` reste un entier signe 64 bits exact de bout en bout ;
- une colonne absente, un type inattendu, un doublon ou une reponse partielle
  font echouer le lot ; rien n'est complete par une valeur arbitraire ;
- un lot deja ecrit n'est jamais reecrit ; il est relu et revalide ;
- les lots sont nommes par leur premier identifiant trie ;
- une valeur nulle publiee n'est jamais confondue avec une absence de reponse.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

SOURCE_TABLE = "gaiadr4.gaia_source"
ENVIRONMENT_TABLE = "gaiadr4.gaia_source_environment"

#: Colonnes ACQ03a officiellement disponibles dans gaiadr4.gaia_source.
A_COLUMNS = [
    "source_id",
    "tentative_parallax_bias",
    "astrometric_n_obs_al",
    "astrometric_n_obs_ac",
    "astrometric_matched_transits",
    "blended",
    "unreliable_astrometry"
]

#: Colonnes ACQ03b : cle locale exacte, pont officiel, relation parent/enfant.
B_SOURCE_COLUMNS = [
    "source_id",
    "winning_source_id_astro",
    "se_source_id",
    "parent_source_id",
    "matched_to_parent",
    "parent_env_flag"
]

KEY_COLUMNS = ["source_id", "winning_source_id_astro"]

ENV_COLUMNS = [
    "source_id",
    "parent_source_id",
    "matched_to_parent",
    "parent_env_flag"
]

B_COLUMNS = [
    "source_id",
    "winning_source_id_astro",
    "parent_source_id",
    "matched_to_parent",
    "parent_env_flag"
]

#: Colonnes candidates du protocole absentes du schema officiel DR4.
A_MISSING = ["matched_transits", "duplicated_source", "astrometric_n_bad_obs_al"]
B_MISSING = ["solution_type"]

ARROW_SCHEMA_A = pa.schema(
    [
        ("source_id", pa.int64()),
        ("tentative_parallax_bias", pa.float64()),
        ("astrometric_n_obs_al", pa.int16()),
        ("astrometric_n_obs_ac", pa.int16()),
        ("astrometric_matched_transits", pa.int16()),
        ("blended", pa.int16()),
        ("unreliable_astrometry", pa.bool_())
    ]
)

ARROW_SCHEMA_B = pa.schema(
    [
        ("source_id", pa.int64()),
        ("winning_source_id_astro", pa.int64()),
        ("parent_source_id", pa.int64()),
        ("matched_to_parent", pa.int16()),
        ("parent_env_flag", pa.int16())
    ]
)

DEFAULT_BATCH_SIZE = 5000

BATCH_PREFIX = "batch_"

#: Domaines documentes par ESA DR4 release 1.0.
MATCHED_TO_PARENT_VALUES = (0, 1, 2, 3)
PARENT_ENV_FLAG_VALUES = (1, 3)


class ACQ03Error(RuntimeError):
    """Reponse ou donnee inutilisable."""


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


def identifier_list(ids) -> str:
    """Liste ADQL d'entiers exacts ; aucun flottant ni notation scientifique."""

    values = np.asarray(ids)
    if values.dtype.kind not in ("i", "u"):
        raise ACQ03Error("identifiants non entiers refuses")
    unique = np.unique(values.astype("int64"))
    if len(unique) != len(values):
        raise ACQ03Error("identifiants en doublon dans le lot")
    return ", ".join(str(int(value)) for value in unique)


def build_query_a(ids) -> str:
    columns = ", ".join(A_COLUMNS)
    return (
        f"SELECT {columns} FROM {SOURCE_TABLE} "
        f"WHERE source_id IN ({identifier_list(ids)})"
    )


def build_query_b(ids) -> str:
    columns = ", ".join(f"gs.{name}" for name in B_COLUMNS[:2])
    columns += ", se.source_id AS se_source_id"
    columns += ", " + ", ".join(f"se.{name}" for name in B_COLUMNS[2:])
    return (
        f"SELECT {columns} "
        f"FROM {SOURCE_TABLE} AS gs "
        f"LEFT JOIN {ENVIRONMENT_TABLE} AS se "
        f"ON se.source_id = gs.winning_source_id_astro "
        f"WHERE gs.source_id IN ({identifier_list(ids)})"
    )


def build_key_query(ids) -> str:
    """Pont officiel : identifiant local -> gagnant astrometrique DR4."""

    columns = "source_id, winning_source_id_astro"
    return (
        f"SELECT {columns} FROM {SOURCE_TABLE} "
        f"WHERE source_id IN ({identifier_list(ids)})"
    )


def build_environment_query(ids) -> str:
    """Relations Source Environment pour des identifiants SE exacts."""

    columns = ", ".join(ENV_COLUMNS)
    return (
        f"SELECT {columns} FROM {ENVIRONMENT_TABLE} "
        f"WHERE source_id IN ({identifier_list(ids)})"
    )


def build_query(part, ids) -> str:
    if part == "a":
        return build_query_a(ids)
    if part == "b":
        return build_query_b(ids)
    raise ACQ03Error(f"partie inconnue : {part}")


def arrow_schema(part):
    if part == "a":
        return ARROW_SCHEMA_A
    if part == "b":
        return ARROW_SCHEMA_B
    raise ACQ03Error(f"partie inconnue : {part}")


def columns(part):
    if part == "a":
        return list(A_COLUMNS)
    if part == "b":
        return list(B_COLUMNS)
    raise ACQ03Error(f"partie inconnue : {part}")


def catalogue_ids(path) -> np.ndarray:
    column = pq.read_table(Path(path), columns=["source_id"]).column("source_id")
    if column.type != pa.int64():
        raise ACQ03Error(f"source_id doit etre int64, recu {column.type}")
    values = column.to_numpy().astype("int64")
    if len(np.unique(values)) != len(values):
        raise ACQ03Error("source_id en doublon dans le catalogue")
    return np.sort(values)


def plan_batches(ids, size=DEFAULT_BATCH_SIZE) -> list:
    if size < 1:
        raise ACQ03Error("taille de lot invalide")
    ordered = np.sort(np.asarray(ids, dtype="int64"))
    return [ordered[start:start + size] for start in range(0, len(ordered), size)]


def batch_name(ids) -> str:
    return f"{BATCH_PREFIX}{int(np.min(ids)):019d}.parquet"


def _exact_int(series, name, nullable=False):
    """Entier 64 bits exact ; un flottant ou un objet non entier est refuse."""

    if series.dtype.kind in ("i", "u") and not nullable:
        return series.astype("int64")
    if series.dtype.kind == "f":
        raise ACQ03Error(f"{name} recu en flottant : conversion interdite")
    values = []
    for value in series.tolist():
        if value is pd.NA:
            if not nullable:
                raise ACQ03Error(f"{name} vide")
            values.append(pd.NA)
            continue
        if value is None or (isinstance(value, float) and np.isnan(value)):
            if not nullable:
                raise ACQ03Error(f"{name} vide")
            values.append(pd.NA)
            continue
        if isinstance(value, (bool, np.bool_)):
            raise ACQ03Error(f"{name} booleen refuse")
        if not isinstance(value, (int, np.integer)):
            raise ACQ03Error(f"{name} non entier : {type(value).__name__}")
        number = int(value)
        if number < -2 ** 63 or number >= 2 ** 63:
            raise ACQ03Error(f"{name} hors int64")
        values.append(number)
    return pd.Series(values, dtype="Int64" if nullable else "int64")


def _nullable_int16(series, name):
    if series.dtype.kind == "f":
        values = series.dropna().to_numpy(dtype=float)
        if not np.all(values == np.floor(values)):
            raise ACQ03Error(f"{name} non entier")
    return pd.to_numeric(series, errors="raise").astype("Int16")


def _nullable_bool(series, name):
    converted = []
    for value in series.tolist():
        if value is None or (isinstance(value, float) and np.isnan(value)):
            converted.append(pd.NA)
        elif isinstance(value, (bool, np.bool_)):
            converted.append(bool(value))
        elif isinstance(value, (int, np.integer)) and int(value) in (0, 1):
            converted.append(bool(value))
        elif isinstance(value, str) and value.strip().lower() in ("true", "false"):
            converted.append(value.strip().lower() == "true")
        else:
            raise ACQ03Error(f"{name} valeur booleenne invalide : {value!r}")
    return pd.Series(converted, dtype="boolean")


def coerce_a(frame) -> pd.DataFrame:
    missing = [name for name in A_COLUMNS if name not in frame.columns]
    if missing:
        raise ACQ03Error("colonnes absentes de la reponse : " + ", ".join(missing))
    frame = frame[list(A_COLUMNS)].copy()
    frame["source_id"] = _exact_int(frame["source_id"], "source_id")
    frame["tentative_parallax_bias"] = pd.to_numeric(
        frame["tentative_parallax_bias"], errors="raise"
    ).astype("float64")
    for name in (
        "astrometric_n_obs_al",
        "astrometric_n_obs_ac",
        "astrometric_matched_transits",
        "blended"
    ):
        frame[name] = _nullable_int16(frame[name], name)
    frame["unreliable_astrometry"] = _nullable_bool(
        frame["unreliable_astrometry"], "unreliable_astrometry"
    )
    return frame.reset_index(drop=True)


def _validate_b_domains(frame):
    known = frame["matched_to_parent"].dropna()
    invalid = sorted(set(int(v) for v in known) - set(MATCHED_TO_PARENT_VALUES))
    if invalid:
        raise ACQ03Error(f"matched_to_parent hors domaine : {invalid}")
    flags = frame["parent_env_flag"].dropna()
    invalid_flags = sorted(set(int(v) for v in flags) - set(PARENT_ENV_FLAG_VALUES))
    if invalid_flags:
        raise ACQ03Error(f"parent_env_flag hors domaine : {invalid_flags}")


def coerce_b(frame) -> pd.DataFrame:
    missing = [name for name in B_SOURCE_COLUMNS if name not in frame.columns]
    if missing:
        raise ACQ03Error("colonnes absentes de la reponse : " + ", ".join(missing))
    frame = frame[list(B_SOURCE_COLUMNS)].copy()
    frame["source_id"] = _exact_int(frame["source_id"], "source_id")
    frame["winning_source_id_astro"] = _exact_int(
        frame["winning_source_id_astro"], "winning_source_id_astro"
    )
    se_values = _exact_int(frame["se_source_id"], "se_source_id", nullable=True)
    present = se_values.notna().to_numpy()
    if present.any():
        matched_values = se_values[present].astype("int64").to_numpy()
        expected = frame.loc[present, "winning_source_id_astro"].to_numpy()
        if not (matched_values == expected).all():
            raise ACQ03Error("se_source_id differe de winning_source_id_astro")
    frame["se_source_id"] = se_values
    frame["parent_source_id"] = _exact_int(
        frame["parent_source_id"], "parent_source_id", nullable=True
    )
    frame["matched_to_parent"] = _nullable_int16(
        frame["matched_to_parent"], "matched_to_parent"
    )
    frame["parent_env_flag"] = _nullable_int16(
        frame["parent_env_flag"], "parent_env_flag"
    )
    _validate_b_domains(frame)
    return frame[list(B_COLUMNS)].reset_index(drop=True)


def payload_to_frame(payload, part) -> pd.DataFrame:
    if not isinstance(payload, dict) or "metadata" not in payload or "data" not in payload:
        raise ACQ03Error("reponse TAP sans metadata/data (VOTable ou HTML ?)")
    names = [entry["name"] for entry in payload["metadata"]]
    required = B_SOURCE_COLUMNS if part == "b" else A_COLUMNS
    missing = [name for name in required if name not in names]
    if missing:
        raise ACQ03Error("colonnes absentes de la reponse : " + ", ".join(missing))
    rows = payload["data"]
    for row in rows:
        if len(row) != len(names):
            raise ACQ03Error("ligne TAP de largeur inattendue")
    # dtype=object preserve les entiers Python > 2^53 et les valeurs nulles ;
    # un DataFrame numpy les convertirait silencieusement en flottants.
    frame = pd.DataFrame(rows, columns=names, dtype=object)
    return frame


def _tap_frame(payload, required):
    if not isinstance(payload, dict) or "metadata" not in payload or "data" not in payload:
        raise ACQ03Error("reponse TAP sans metadata/data (VOTable ou HTML ?)")
    names = [entry["name"] for entry in payload["metadata"]]
    missing = [name for name in required if name not in names]
    if missing:
        raise ACQ03Error("colonnes absentes de la reponse : " + ", ".join(missing))
    rows = payload["data"]
    for row in rows:
        if len(row) != len(names):
            raise ACQ03Error("ligne TAP de largeur inattendue")
    return pd.DataFrame(rows, columns=names, dtype=object)


def parse_key_payload(payload, requested) -> pd.DataFrame:
    """Pont local -> gagnant astrometrique : couverture exacte exigee."""

    requested = np.sort(np.asarray(requested, dtype="int64"))
    frame = _tap_frame(payload, KEY_COLUMNS)[list(KEY_COLUMNS)].copy()
    frame["source_id"] = _exact_int(frame["source_id"], "source_id")
    frame["winning_source_id_astro"] = _exact_int(
        frame["winning_source_id_astro"], "winning_source_id_astro"
    )
    if frame["source_id"].duplicated().any():
        raise ACQ03Error("identifiant local en doublon dans le pont astrometrique")
    returned = frame["source_id"].to_numpy(dtype="int64")
    unexpected = np.setdiff1d(returned, requested)
    if len(unexpected):
        raise ACQ03Error(f"{len(unexpected)} identifiant(s) local(aux) non demande(s)")
    missing = np.setdiff1d(requested, returned)
    if len(missing):
        raise ACQ03Error(
            f"{len(missing)} identifiant(s) local(aux) sans gagnant astrometrique"
        )
    return frame.sort_values("source_id").reset_index(drop=True)


def parse_environment_payload(payload, requested) -> tuple:
    """Relations SE ; une relation absente est un non-appariement, pas un null force."""

    requested = np.sort(np.asarray(requested, dtype="int64"))
    frame = _tap_frame(payload, ENV_COLUMNS)[list(ENV_COLUMNS)].copy()
    frame["source_id"] = _exact_int(frame["source_id"], "source_id")
    frame["parent_source_id"] = _exact_int(
        frame["parent_source_id"], "parent_source_id", nullable=True
    )
    frame["matched_to_parent"] = _nullable_int16(
        frame["matched_to_parent"], "matched_to_parent"
    )
    frame["parent_env_flag"] = _nullable_int16(
        frame["parent_env_flag"], "parent_env_flag"
    )
    _validate_b_domains(frame)
    if frame["source_id"].duplicated().any():
        raise ACQ03Error("source_id SE en doublon dans la reponse")
    returned = frame["source_id"].to_numpy(dtype="int64")
    unexpected = np.setdiff1d(returned, requested)
    if len(unexpected):
        raise ACQ03Error(f"{len(unexpected)} identifiant(s) SE non demande(s)")
    frame = frame.sort_values("source_id").reset_index(drop=True)
    missing = np.setdiff1d(requested, returned)
    report = {
        "requested": int(len(requested)),
        "returned": int(len(frame)),
        "missing": int(len(missing)),
        "duplicates": 0,
        "unexpected": 0
    }
    return frame, report


def parse_batch(raw, requested, part) -> tuple:
    requested = np.asarray(requested, dtype="int64")
    frame_source = raw if isinstance(raw, pd.DataFrame) else payload_to_frame(raw, part)
    se_column = (
        frame_source["se_source_id"]
        if part == "b" and "se_source_id" in frame_source.columns else None
    )
    frame = coerce_b(frame_source) if part == "b" else coerce_a(frame_source)
    duplicated = int(frame["source_id"].duplicated().sum())
    if duplicated:
        raise ACQ03Error(f"{duplicated} identifiant(s) en doublon dans la reponse")
    unexpected = np.setdiff1d(frame["source_id"].to_numpy(), requested)
    if len(unexpected):
        raise ACQ03Error(f"{len(unexpected)} identifiant(s) non demandes dans la reponse")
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
        "unexpected": 0
    }
    if part == "b":
        if se_column is not None:
            report["se_matched"] = int(se_column.notna().sum())
            report["se_unmatched"] = int(se_column.isna().sum())
        else:
            report["se_matched"] = int(frame["parent_source_id"].notna().sum())
            report["se_unmatched"] = int(frame["parent_source_id"].isna().sum())
        report["matched_to_parent"] = {
            str(int(key)): int(value)
            for key, value in frame["matched_to_parent"].value_counts(dropna=False).sort_index().items()
            if not pd.isna(key)
        }
        report["matched_to_parent_null"] = int(frame["matched_to_parent"].isna().sum())
        report["parent_env_flag"] = {
            str(int(key)): int(value)
            for key, value in frame["parent_env_flag"].value_counts(dropna=False).sort_index().items()
            if not pd.isna(key)
        }
        report["parent_env_flag_null"] = int(frame["parent_env_flag"].isna().sum())
    return frame, report


def write_batch(path, frame, part) -> dict:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pandas(frame, schema=arrow_schema(part), preserve_index=False)
    partial = path.with_suffix(".partial")
    pq.write_table(table, partial, compression="zstd")
    partial.replace(path)
    return {
        "file": path.name,
        "rows": int(table.num_rows),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path)
    }


def read_batch(path, part) -> pd.DataFrame:
    table = pq.read_table(Path(path))
    if not table.schema.equals(arrow_schema(part), check_metadata=False):
        raise ACQ03Error(f"schema de lot inattendu dans {Path(path).name}")
    return table.to_pandas()


def existing_batches(directory) -> dict:
    directory = Path(directory)
    if not directory.is_dir():
        return {}
    return {
        path.name: path
        for path in sorted(directory.glob(f"{BATCH_PREFIX}*.parquet"))
    }


def merge_batches(directory, expected_ids, part) -> tuple:
    directory = Path(directory)
    expected = np.sort(np.asarray(expected_ids, dtype="int64"))
    frames = [read_batch(path, part) for path in existing_batches(directory).values()]
    if not frames:
        raise ACQ03Error("aucun lot valide a assembler")
    frame = pd.concat(frames, ignore_index=True)
    if frame["source_id"].duplicated().any():
        raise ACQ03Error("identifiants en doublon apres assemblage")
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


def write_table(path, frame, part) -> dict:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pandas(frame, schema=arrow_schema(part), preserve_index=False)
    partial = path.with_suffix(".partial")
    pq.write_table(table, partial, compression="zstd")
    partial.replace(path)
    return {
        "file": path.name,
        "rows": int(table.num_rows),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path)
    }


def write_json(path, payload) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(path.suffix + ".partial")
    partial.write_text(
        __import__("json").dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8"
    )
    partial.replace(path)
    return path


def load_manifest(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def validate_manifest_file(path, manifest, part) -> list:
    """Checks that the merged file on disk matches its recorded record."""

    problems = []
    path = Path(path)
    if not path.is_file():
        return [f"fichier absent : {path}"]
    record = manifest.get("merged") or {}
    if path.stat().st_size != record.get("bytes"):
        problems.append("taille du fichier assemblee differente du manifeste")
    digest = sha256_file(path)
    if digest != record.get("sha256"):
        problems.append("empreinte du fichier assemblee differente du manifeste")
    try:
        table = pq.read_table(path)
    except Exception as error:
        return problems + [f"lecture impossible : {error}"]
    if not table.schema.equals(arrow_schema(part), check_metadata=False):
        problems.append("schema du fichier assemblee inattendu")
    if table.num_rows != record.get("rows"):
        problems.append("nombre de lignes assemblees different du manifeste")
    return problems
