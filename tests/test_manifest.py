"""Manifeste verifie, teste sur des arbres synthetiques.

Les donnees sont generees dans ``tmp_path`` ; rien n'est lu ni ecrit dans le
repertoire de donnees reel.
"""

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from config.settings import DATA_DIR
from src.observability.manifest import (
    build_manifest,
    load_manifest,
    write_manifest
)


def make_release(tmp_path, schema_tag=None, columns=None):

    data_dir = tmp_path / "data"

    return SimpleNamespace(
        name="DRT",
        source_table="test.gaia_source",
        tap_url="https://example.invalid/tap",
        catalogue_prefix="gaia_test",
        data_dir=data_dir,
        cache_dir=data_dir / "cache",
        raw_dir=data_dir / "raw",
        columns=tuple(columns or CORE),
        schema_tag=schema_tag,
        reference_epoch=2016.0
    )


CORE = (
    "source_id", "ra", "dec", "parallax", "parallax_error",
    "pmra", "pmdec", "radial_velocity", "phot_g_mean_mag", "bp_rp"
)


def make_table(pixel, level, count=3, parallax=50.0):

    factor = 2 ** (59 - 2 * level)

    data = {column: np.arange(count, dtype=float) for column in CORE}

    data["source_id"] = np.array(
        [pixel * factor + index for index in range(count)], dtype=np.int64
    )
    data["parallax"] = np.full(count, parallax)
    data["parallax_error"] = np.full(count, parallax / 20.0)
    data["dec"] = np.zeros(count)

    return pd.DataFrame(data)


def region_directory(release, level, schema_tag=None, radius="100"):

    name = f"radius_{radius}_snr10_limit_10000"

    if schema_tag:
        name += f"_schema_{schema_tag}"

    return release.cache_dir / release.catalogue_prefix / f"level_{level}" / name


def write_region(release, level, pixel, table, schema_tag=None, suffix=".parquet"):

    directory = region_directory(release, level, schema_tag)
    directory.mkdir(parents=True, exist_ok=True)

    path = directory / f"pixel_{pixel:05d}{suffix}"

    if suffix == ".parquet":
        table.to_parquet(path, index=False)
    else:
        path.write_text("1", encoding="utf-8")

    return path


def write_catalogue(release, tables, name="gaia_test_full_sky_100pc.parquet"):

    release.raw_dir.mkdir(parents=True, exist_ok=True)

    catalogue = pd.concat(tables, ignore_index=True)
    path = release.raw_dir / name
    catalogue.to_parquet(path, index=False)

    return path, catalogue


def build_level0(tmp_path, schema_tag=None, regions=12):

    release = make_release(tmp_path, schema_tag=schema_tag)

    tables = []
    covered = []

    for pixel in range(regions):

        table = make_table(pixel, 0, count=3)
        write_region(release, 0, pixel, table, schema_tag=schema_tag)
        tables.append(table)
        covered.append(pixel)

    if regions == 12:
        write_catalogue(release, tables)

    return release, tables


def statuses(manifest):
    return {check["name"]: check["status"] for check in manifest["checks"]}


def test_manifest_passes_on_complete_tree(tmp_path):

    release, tables = build_level0(tmp_path)

    manifest = build_manifest(release)

    assert manifest["manifest_version"] == 1
    assert manifest["totals"]["catalogue_rows"] == 36
    assert manifest["totals"]["active_cache_rows"] == 36
    assert manifest["totals"]["terminal_regions"] == 12
    assert manifest["totals"]["initial_regions"] == 12
    assert manifest["healpix_tree"]["initial_regions_missing"] == []
    assert manifest["healpix_tree"]["max_level"] == 0

    states = statuses(manifest)

    assert states["cache_schema_matches_release"] == "ok"
    assert states["source_ids_within_region"] == "ok"
    assert states["source_ids_unique_across_cache"] == "ok"
    assert states["catalogue_rows_match_cache"] == "ok"
    assert states["identifiers_identical_to_catalogue"] == "ok"
    assert states["initial_regions_complete"] == "ok"
    assert "failed" not in states.values()

    for selection in manifest["cache"]["selections"]:
        for record in selection["files"]:
            assert not Path(record["path"]).is_absolute()
            assert len(record["sha256"]) == 64
            assert record["rows"] == 3

    assert str(DATA_DIR) not in json.dumps(manifest["cache"])


def test_manifest_isolates_historical_schemas(tmp_path):

    release = make_release(tmp_path, schema_tag="deadbeef")

    tables = []

    for pixel in range(12):

        table = make_table(pixel, 0, count=2)

        if pixel == 0:
            # Cache historique : autre schema, repertoire sans empreinte.
            legacy = table[["source_id", "ra", "dec"]].copy()
            write_region(release, 0, pixel, legacy)
        else:
            write_region(release, 0, pixel, table, schema_tag="deadbeef")

        tables.append(table)

    write_catalogue(release, tables)

    manifest = build_manifest(release)

    assert manifest["totals"]["historical_cache_files"] == 1
    assert manifest["totals"]["historical_cache_rows"] == 2
    assert manifest["totals"]["active_cache_files"] == 11

    inactive = [
        selection for selection in manifest["cache"]["selections"]
        if not selection["active"]
    ]

    assert len(inactive) == 1
    assert inactive[0]["schema_tag"] is None

    states = statuses(manifest)

    assert states["cache_schema_matches_release"] == "ok"
    assert states["historical_schemas_isolated"] == "ok"


def test_manifest_detects_duplicate_identifiers(tmp_path):

    release, tables = build_level0(tmp_path)

    duplicated = make_table(3, 0, count=2)
    duplicated.loc[1, "source_id"] = duplicated.loc[0, "source_id"]
    write_region(release, 0, 3, duplicated)

    manifest = build_manifest(release)

    assert statuses(manifest)["source_ids_unique_across_cache"] == "failed"


def test_manifest_detects_missing_initial_region(tmp_path):

    release, tables = build_level0(tmp_path)

    (region_directory(release, 0) / "pixel_00005.parquet").unlink()

    manifest = build_manifest(release)

    states = statuses(manifest)

    assert states["initial_regions_complete"] == "failed"
    assert states["catalogue_rows_match_cache"] == "failed"
    assert manifest["healpix_tree"]["initial_regions_missing"] == [5]


def test_manifest_detects_rows_outside_pixel(tmp_path):

    release, tables = build_level0(tmp_path)

    write_region(release, 0, 2, make_table(9, 0, count=3))

    manifest = build_manifest(release)

    assert statuses(manifest)["source_ids_within_region"] == "failed"


def test_manifest_subdivision_tree(tmp_path):

    release = make_release(tmp_path)

    # Region 0 subdivisee : aucun parquet terminal, seulement le marqueur.
    write_region(release, 0, 0, make_table(0, 0, count=1), suffix=".split")

    children = []

    for pixel in range(0, 4):

        table = make_table(pixel, 1, count=1)
        write_region(release, 1, pixel, table)
        children.append(table)

    tables = []

    for pixel in range(1, 12):

        table = make_table(pixel, 0, count=1)
        write_region(release, 0, pixel, table)
        tables.append(table)

    write_catalogue(release, tables + children)

    manifest = build_manifest(release)

    tree = manifest["healpix_tree"]

    assert tree["initial_level"] == 0
    assert tree["terminal_regions"] == 15
    assert tree["internal_regions"] == 1
    assert tree["max_level"] == 1
    assert tree["initial_regions_missing"] == []

    internal = [
        node for node in tree["nodes"]
        if node["status"] == "internal"
    ]

    assert internal[0]["pixel"] == 0

    child = [
        node for node in tree["nodes"]
        if node["level"] == 1 and node["pixel"] == 3
    ][0]

    assert child["parent"] == {"level": 0, "pixel": 0}
    assert child["initial_region"] == 0


def test_manifest_roundtrip_on_disk(tmp_path):

    release, tables = build_level0(tmp_path)

    manifest = build_manifest(release, with_hash=False)
    path = write_manifest(manifest, data_dir=release.data_dir)

    assert path.is_file()
    assert (path.parent / "latest.json").is_file()

    reloaded = load_manifest(path)

    assert reloaded["totals"] == manifest["totals"]
    assert all("sha256" not in record for record in reloaded["catalogues"])


def test_manifest_deep_comparison_passes_on_identical_values(tmp_path):

    release, tables = build_level0(tmp_path)

    manifest = build_manifest(release, deep=True)
    verification = manifest["value_verification"]

    assert verification["performed"] is True
    assert verification["identical"] is True
    assert verification["columns_compared"] == len(CORE)
    assert verification["rows_catalogue"] == verification["rows_cache"] == 36
    assert verification["mismatched_columns"] == []
    assert verification["identifier_sets_equal"] is True
    assert statuses(manifest)["scientific_values_identical"] == "ok"


def test_manifest_deep_comparison_detects_changed_value(tmp_path):

    release, tables = build_level0(tmp_path)

    catalogue = release.raw_dir / "gaia_test_full_sky_100pc.parquet"
    frame = pd.read_parquet(catalogue)
    frame.loc[frame.index[0], "parallax"] = 99.0
    frame.to_parquet(catalogue, index=False)

    manifest = build_manifest(release, deep=True)

    assert statuses(manifest)["scientific_values_identical"] == "failed"
    assert manifest["value_verification"]["mismatched_columns"] == [
        {"column": "parallax", "differences": 1}
    ]


def test_manifest_deep_comparison_treats_nan_as_equal(tmp_path):

    release = make_release(tmp_path)
    nan_table = make_table(0, 0, count=3)
    nan_table.loc[1, "radial_velocity"] = np.nan

    write_region(release, 0, 0, nan_table)
    tables = [nan_table]

    for pixel in range(1, 12):
        table = make_table(pixel, 0, count=3)
        write_region(release, 0, pixel, table)
        tables.append(table)

    write_catalogue(release, tables)

    manifest = build_manifest(release, deep=True)

    assert manifest["value_verification"]["identical"] is True
    assert manifest["value_verification"]["mismatched_columns"] == []
    assert statuses(manifest)["scientific_values_identical"] == "ok"
