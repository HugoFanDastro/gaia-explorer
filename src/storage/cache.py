from pathlib import Path
import shutil
import pandas as pd
from uuid import uuid4
import re
import os

from config.settings import (
    RAW_DIR,
    CACHE_DIR,
    GAIA_CATALOGUE_PREFIX
)
from config.settings import (
    DATA_DIR,
    MAX_STORAGE_BYTES,
    MIN_FREE_BYTES
)


def get_storage_size():

    return sum(
        file.stat().st_size
        for file in DATA_DIR.rglob("*")
        if file.is_file()
    )


def check_storage(extra_bytes=0):

    used = get_storage_size()
    free = shutil.disk_usage(DATA_DIR).free

    if used + extra_bytes > MAX_STORAGE_BYTES:
        raise RuntimeError(
            "Limite de stockage GAIA Explorer atteinte."
        )

    if free - extra_bytes < MIN_FREE_BYTES:
        raise RuntimeError(
            "Espace disque libre insuffisant."
        )


def load_cache(path, required_columns):

    path = Path(path)

    if not path.exists():
        return None

    try:

        data = pd.read_parquet(path)

        if not set(required_columns).issubset(data.columns):
            raise ValueError("Colonnes manquantes")

        if data["source_id"].isna().any():
            raise ValueError("Identifiants manquants")

        if data["source_id"].duplicated().any():
            raise ValueError("Identifiants dupliques")

        return data

    except Exception as error:

        print(
            f"Cache invalide : {path.name} | {error}",
            flush=True
        )

        return None


def save_cache(data, path):

    path = Path(path)

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    estimated_bytes = int(
        data.memory_usage(
            index=True,
            deep=True
        ).sum() * 1.5
    ) + 1024**2

    check_storage(
        extra_bytes=estimated_bytes
    )

    temporary = path.with_name(
        f"{path.name}.{uuid4().hex}.tmp"
    )

    try:

        data.to_parquet(
            temporary,
            index=False
        )

        check_storage()

        temporary.replace(path)

    finally:

        if temporary.exists():
            temporary.unlink()


def is_subdivided(path):

    marker = Path(path).with_suffix(".split")

    return marker.is_file()


def mark_subdivided(path):

    marker = Path(path).with_suffix(".split")
    marker.parent.mkdir(parents=True, exist_ok=True)

    check_storage(extra_bytes=1)

    temporary = marker.with_name(
        f"{marker.name}.{uuid4().hex}.tmp"
    )

    try:
        temporary.write_bytes(b"1")
        temporary.replace(marker)

    finally:
        if temporary.exists():
            temporary.unlink()

def cleanup_acquisition_temporary_files(
    raw_dir=None,
    cache_dir=None,
    prefix=None
):
    """
    Nettoie les fichiers temporaires d'acquisition.

    L'appelant doit detenir le verrou d'acquisition.
    """

    if raw_dir is None:
        raw_dir = RAW_DIR

    if cache_dir is None:
        cache_dir = CACHE_DIR

    raw_dir = Path(raw_dir)

    catalogue_prefix = prefix or GAIA_CATALOGUE_PREFIX

    region_dir = Path(cache_dir) / catalogue_prefix

    escaped_prefix = re.escape(catalogue_prefix)

    raw_pattern = re.compile(
        rf"{escaped_prefix}_(?:full_sky|sample)_"
        r"[0-9.eE+-]+pc\.parquet\."
        r"[0-9a-f]{32}\.tmp"
    )

    region_pattern = re.compile(
        r"pixel_[0-9]+\.(?:parquet|split)\."
        r"[0-9a-f]{32}\.tmp"
    )

    level_pattern = re.compile(r"level_[0-9]+")

    # Le suffixe de schema n'existe que pour les releases qui en declarent un
    # (DR4) : les repertoires historiques restent reconnus tels quels.
    selection_pattern = re.compile(
        r"radius_[0-9.eE+-]+_snr10_limit_[0-9]+"
        r"(?:_schema_[0-9a-f]{8})?"
    )

    removed = 0

    def safe_directory(path):
        return (
            path.is_dir()
            and not path.is_symlink()
            and not path.is_junction()
        )

    def remove_matching(directory, pattern):

        count = 0

        for path in directory.iterdir():

            if not pattern.fullmatch(path.name):
                continue

            if (
                path.is_symlink()
                or path.is_junction()
                or not path.is_file()
            ):
                continue

            path.unlink()
            count += 1

        return count

    if safe_directory(raw_dir):
        removed += remove_matching(
            raw_dir,
            raw_pattern
        )

    if safe_directory(Path(cache_dir)) and safe_directory(region_dir):

        for level_dir in region_dir.iterdir():

            if not level_pattern.fullmatch(level_dir.name):
                continue

            if not safe_directory(level_dir):
                continue

            for selection_dir in level_dir.iterdir():

                if not selection_pattern.fullmatch(
                    selection_dir.name
                ):
                    continue

                if not safe_directory(selection_dir):
                    continue

                removed += remove_matching(
                    selection_dir,
                    region_pattern
                )

    return removed
