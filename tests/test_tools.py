"""Tests hors ligne des outils de `tools/`.

Aucun test ne lit le catalogue reel, n'ecrit dans C:\\GAIA_Data, ni n'accede
au reseau : toutes les donnees sont synthetiques et vivent dans tmp_path.
"""

import io
from pathlib import Path

import numpy as np
import pandas as pd

from tools.audit_cache import (
    audit_cache,
    cache_root_for,
    main as audit_cache_main
)
from tools.audit_catalogue_integrity import (
    CatalogueAudit,
    main as integrity_main
)
from tools.benchmark_kinematics import (
    benchmark,
    main as kinematics_main
)

REGION_DIRECTORY = "radius_100_snr10_limit_10000"

TOOLS_DIRECTORY = Path(__file__).resolve().parents[1] / "tools"


def make_table(pixel, level, count=3, parallax=50.0, radial_velocity=None):

    """Region synthetique valide, encodee sur le pixel HEALPix demande."""

    shift = 59 - 2 * level

    source_id = (np.int64(pixel) << shift) + np.arange(count, dtype=np.int64)

    if radial_velocity is None:
        radial_velocity = np.linspace(10.0, 20.0, count)

    return pd.DataFrame({
        "source_id": source_id,
        "ra": np.linspace(10.0, 350.0, count),
        "dec": np.linspace(-60.0, 60.0, count),
        "parallax": np.full(count, parallax),
        "parallax_error": np.full(count, parallax / 20.0),
        "pmra": np.linspace(-30.0, 30.0, count),
        "pmdec": np.linspace(30.0, -30.0, count),
        "radial_velocity": radial_velocity,
        "phot_g_mean_mag": np.linspace(6.0, 14.0, count),
        "bp_rp": np.linspace(0.4, 2.2, count)
    })


def write_region(cache_root, level, pixel, table):

    directory = (
        Path(cache_root) / f"level_{level}" / REGION_DIRECTORY
    )

    directory.mkdir(parents=True, exist_ok=True)

    path = directory / f"pixel_{pixel:05d}.parquet"

    table.to_parquet(path, index=False)

    return path


def build_partition(tmp_path, level=0):

    """Partition complete : 12 * 4**level regions terminales."""

    data_dir = tmp_path / "data"

    cache_root = cache_root_for(data_dir)

    tables = []

    for pixel in range(12 * 4 ** level):

        table = make_table(pixel, level)

        write_region(cache_root, level, pixel, table)

        tables.append(table)

    catalogue = pd.concat(tables, ignore_index=True)

    raw_dir = data_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    catalogue_path = raw_dir / "gaia_dr3_full_sky_100pc.parquet"

    catalogue.to_parquet(catalogue_path, index=False)

    return data_dir, cache_root, catalogue_path, catalogue


def test_audit_cache_accepts_valid_regions(tmp_path):

    cache_root = cache_root_for(tmp_path / "data")

    write_region(cache_root, 2, 0, make_table(0, 2))
    write_region(cache_root, 2, 1, make_table(1, 2))

    summary = audit_cache(cache_root, quiet=True, stream=io.StringIO())

    assert summary["files"] == 2
    assert summary["valid"] == 2
    assert summary["invalid"] == 0
    assert summary["records"] == 6
    assert summary["unique_sources"] == 6
    assert summary["errors"] == []


def test_audit_cache_detects_scientific_violation(tmp_path):

    cache_root = cache_root_for(tmp_path / "data")

    write_region(cache_root, 2, 0, make_table(0, 2))
    write_region(cache_root, 2, 1, make_table(1, 2, parallax=5.0))

    summary = audit_cache(cache_root, quiet=True, stream=io.StringIO())

    assert summary["valid"] == 1
    assert summary["invalid"] == 1
    assert len(summary["errors"]) == 1


def test_audit_cache_detects_sources_outside_pixel(tmp_path):

    cache_root = cache_root_for(tmp_path / "data")

    # Region declaree pixel 3 mais contenant des identifiants du pixel 4.
    write_region(cache_root, 2, 3, make_table(4, 2))

    summary = audit_cache(cache_root, quiet=True, stream=io.StringIO())

    assert summary["invalid"] == 1
    assert "hors region" in summary["errors"][0][1]


def test_audit_cache_main_reports_failure(tmp_path):

    data_dir, _, _, _ = build_partition(tmp_path)

    assert audit_cache_main([
        "--data-dir", str(data_dir), "--quiet"
    ]) == 0

    cache_root = cache_root_for(data_dir)

    write_region(cache_root, 0, 0, make_table(0, 0, parallax=2.0))

    assert audit_cache_main([
        "--data-dir", str(data_dir), "--quiet"
    ]) == 1


def test_audit_cache_main_missing_cache(tmp_path):

    assert audit_cache_main([
        "--data-dir", str(tmp_path / "absent"), "--quiet"
    ]) == 2


def test_integrity_audit_passes_on_synthetic_partition(tmp_path):

    data_dir, _, _, catalogue = build_partition(tmp_path)

    audit = CatalogueAudit(
        data_dir,
        initial_level=0,
        max_level=8,
        expected_count=len(catalogue),
        stream=io.StringIO()
    )

    assert audit.run() == 0
    assert len(audit.regions) == 12
    assert audit.splits == []


def test_integrity_audit_detects_wrong_expected_count(tmp_path):

    data_dir, _, _, _ = build_partition(tmp_path)

    stream = io.StringIO()

    audit = CatalogueAudit(
        data_dir,
        initial_level=0,
        max_level=8,
        expected_count=999999,
        stream=stream
    )

    try:
        audit.run()
    except Exception as error:
        assert "attendu" in str(error)
    else:
        raise AssertionError("l'audit aurait du echouer")


def test_integrity_audit_detects_missing_region(tmp_path):

    data_dir, cache_root, _, _ = build_partition(tmp_path)

    (cache_root / "level_0" / REGION_DIRECTORY / "pixel_00005.parquet").unlink()

    audit = CatalogueAudit(
        data_dir,
        initial_level=0,
        max_level=8,
        stream=io.StringIO()
    )

    try:
        audit.run()
    except Exception as error:
        assert "manquante" in str(error)
    else:
        raise AssertionError("l'audit aurait du echouer")


def test_integrity_main_missing_catalogue(tmp_path):

    assert integrity_main([
        "--data-dir", str(tmp_path / "absent"),
        "--initial-level", "0"
    ]) == 1


def test_benchmark_kinematics_runs_offline(tmp_path):

    _, _, catalogue_path, catalogue = build_partition(tmp_path)

    summary = benchmark(catalogue_path, stream=io.StringIO())

    assert summary["sources"] == len(catalogue)
    assert sum(summary["motion_counts"].values()) == len(catalogue)


def test_benchmark_kinematics_missing_catalogue(tmp_path):

    assert kinematics_main([
        "--catalogue", str(tmp_path / "absent.parquet")
    ]) == 2


def test_tools_contain_no_personal_path():

    """Aucun chemin personnel ne doit reapparaitre dans les outils publies."""

    forbidden = [
        "C:\\\\GAIA_Data",
        "C:/GAIA_Data",
        "C:\\\\Users",
        "C:/Users",
        "OneDrive"
    ]

    for path in sorted(TOOLS_DIRECTORY.glob("*.py")):

        text = path.read_text(encoding="utf-8")

        for pattern in forbidden:

            assert pattern not in text, f"{path.name} contient {pattern}"
