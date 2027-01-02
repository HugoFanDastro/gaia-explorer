"""Tests hors ligne de l'inventaire DR4-10-A (tools/dr4_10a_inventory.py).

Toutes les donnees sont synthetiques et vivent dans tmp_path : aucun test ne
lit le catalogue reel, n'ecrit dans le dossier de donnees ni n'accede au
reseau.
"""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from config.releases import DR3, DR4
from tools.dr4_10a_inventory import (
    EXPECTED_COUNTS,
    EXPECTED_SHA256,
    join_enrichment,
    main as inventory_main,
    missing_rate,
    run
)

BIG_ID = 5853498713190525696  # Proxima Centauri, above 2**53


def covariance_values(value=0.1):
    columns = [name for name in DR4.columns if name.endswith("_corr")]
    return {name: value for name in columns}


def dr4_row(source_id, **overrides):
    row = {
        "source_id": np.int64(source_id),
        "ra": 10.0,
        "dec": 20.0,
        "parallax": 50.0,
        "parallax_error": 1.0,
        "pmra": 1.0,
        "pmdec": 2.0,
        "radial_velocity": 10.0,
        "phot_g_mean_mag": 12.0,
        "bp_rp": 0.8,
        "parallax_over_error": 50.0,
        "ra_error": 0.1,
        "dec_error": 0.1,
        "pmra_error": 0.1,
        "pmdec_error": 0.1,
        "radial_velocity_error": 0.5,
        "astrometric_excess_noise": 0.2,
        "ruwe": 1.1,
        "visibility_periods_used": 15,
        "astrometric_n_good_obs_al": 200,
        "astrometric_chi2_al": 150.0,
        "ipd_frac_multi_peak": 5,
        "phot_bp_mean_mag": 12.5,
        "phot_rp_mean_mag": 11.4,
        "phot_bp_mean_flux_error": 0.5,
        "phot_rp_mean_flux_error": 0.5,
        "ref_epoch": 2017.5
    }
    row.update(covariance_values())
    row.update(overrides)
    return row


def build_dataset(tmp_path):
    rows = [
        dr4_row(BIG_ID, ra=10.0, dec=20.0),
        dr4_row(1002, ruwe=np.nan, astrometric_excess_noise=np.nan,
                visibility_periods_used=0, bp_rp=np.nan, radial_velocity=np.nan,
                phot_bp_mean_mag=np.nan, phot_rp_mean_mag=np.nan,
                phot_bp_mean_flux_error=np.nan, phot_rp_mean_flux_error=np.nan,
                astrometric_n_good_obs_al=0, astrometric_chi2_al=np.nan,
                ipd_frac_multi_peak=0),
        dr4_row(1003, ruwe=20.0, astrometric_excess_noise=5.0),
        dr4_row(1004, ruwe=np.nan, astrometric_excess_noise=np.nan,
                visibility_periods_used=12),
        dr4_row(1005, ruwe=np.nan, astrometric_excess_noise=np.nan,
                visibility_periods_used=0),
        dr4_row(1006, ra=359.0, dec=-45.0, parallax=12.0,
                parallax_over_error=12.0, visibility_periods_used=11)
    ]
    catalogue = pd.DataFrame(rows)[list(DR4.columns)]
    catalogue["visibility_periods_used"] = catalogue["visibility_periods_used"].astype("int16")
    catalogue["astrometric_n_good_obs_al"] = catalogue["astrometric_n_good_obs_al"].astype("int16")
    catalogue["ipd_frac_multi_peak"] = catalogue["ipd_frac_multi_peak"].astype("int16")

    enrichment = pd.DataFrame({
        "source_id": np.array(catalogue["source_id"], dtype=np.int64),
        "astrometry_origin": [
            "all_source_astrometry", "gaia_source_environment",
            "all_source_astrometry", "crowded_field_source",
            "nss_two_body_orbit", "all_source_astrometry"
        ],
        "astrometric_params": np.array([95, 31, 95, 95, 2079, 95], dtype=np.int16),
        "astrometric_sigma5d_max": [0.5, np.nan, 10.0, 0.3, np.nan, np.nan],
        "astrometric_gof_al": [0.2, np.nan, 4.0, 1.0, np.nan, np.nan]
    })

    dr3_rows = []
    for index, source_id in enumerate([BIG_ID, 1002, 999999]):
        dr3_rows.append({
            "source_id": np.int64(source_id),
            "ra": 10.0, "dec": 20.0, "parallax": 50.0, "parallax_error": 1.0,
            "pmra": 1.0, "pmdec": 2.0, "radial_velocity": np.nan,
            "phot_g_mean_mag": 12.0, "bp_rp": 0.8
        })
    dr3 = pd.DataFrame(dr3_rows)[list(DR3.columns)]

    paths = {
        "dr4": tmp_path / "dr4.parquet",
        "enrichment": tmp_path / "enrichment.parquet",
        "dr3": tmp_path / "dr3.parquet"
    }
    catalogue.to_parquet(paths["dr4"], index=False)
    enrichment.to_parquet(paths["enrichment"], index=False)
    dr3.to_parquet(paths["dr3"], index=False)
    return paths, catalogue, enrichment, dr3


def test_missing_rate_distinguishes_zero_from_missing():
    assert missing_rate([0.0, 0.0]) == 0.0
    assert missing_rate([0.0, None, 1.0]) == pytest.approx(1 / 3, rel=1e-5)
    assert missing_rate([]) is None


def test_inventory_run_reports_origins_missing_and_profiles(tmp_path):
    paths, catalogue, enrichment, _ = build_dataset(tmp_path)
    report, code = run(
        paths["dr4"], paths["enrichment"], paths["dr3"],
        tmp_path / "out", reference_hashes=False, dry_run=True
    )
    assert code == 0
    assert report["failures"] == []
    assert report["join"]["complete"] is True
    assert report["catalogue"]["source_id_is_int64"] is True
    assert report["catalogue"]["ref_epoch_all_j2017_5"] is True

    origins = report["origin_populations"]
    assert origins["all_source_astrometry"]["count"] == 3
    assert origins["gaia_source_environment"]["count"] == 1
    assert origins["gaia_source_environment"]["missing_rate"]["ruwe"] == 1.0
    assert origins["all_source_astrometry"]["missing_rate"]["ruwe"] == 0.0
    # zero visibility periods is a published value, not a missing value
    assert origins["gaia_source_environment"]["missing_rate"][
        "visibility_periods_used"
    ] == 0.0

    # standard keeps the 3 AGIS rows with >= 10 periods + the crowded-field row
    assert report["profiles"]["raw"]["kept"] == len(catalogue)
    assert report["profiles"]["standard"]["kept"] == 4
    # strict removes the high-RUWE AGIS row, the crowded-field row (no ruwe)
    # and the faint AGIS row (parallax_over_error 12 < 20)
    assert report["profiles"]["strict"]["kept"] == 1

    entry = next(
        item for item in report["column_inventory"]["dr4"] if item["column"] == "ruwe"
    )
    assert entry["available"] is True
    assert entry["dtype"] == "float64" or entry["dtype"] == "float32"
    assert entry["missing"] == 3
    assert entry["missing_rate_by_origin"]["gaia_source_environment"] == 1.0


def test_join_preserves_64_bit_identifiers(tmp_path):
    _, catalogue, enrichment, _ = build_dataset(tmp_path)
    merged, summary = join_enrichment(catalogue, enrichment)
    assert summary["complete"] is True
    assert int(merged["source_id"].iloc[0]) == BIG_ID
    assert str(merged["source_id"].dtype) == "int64"


def test_join_refuses_float_identifiers():
    catalogue = pd.DataFrame({"source_id": [1.0, 2.0]})
    enrichment = pd.DataFrame({"source_id": [1, 2]})
    with pytest.raises(ValueError):
        join_enrichment(catalogue, enrichment)


def test_join_refuses_duplicate_identifiers():
    catalogue = pd.DataFrame({"source_id": np.array([1, 1], dtype=np.int64)})
    enrichment = pd.DataFrame({"source_id": np.array([1, 2], dtype=np.int64)})
    with pytest.raises(ValueError):
        join_enrichment(catalogue, enrichment)


def test_inventory_flags_missing_reference_hash(tmp_path):
    paths, _, _, _ = build_dataset(tmp_path)
    report, code = run(
        paths["dr4"], paths["enrichment"], paths["dr3"],
        tmp_path / "out", reference_hashes=True, dry_run=True
    )
    assert code == 1
    assert report["files"]["dr4"]["match"] is False
    assert "reference_hashes_match" in report["failures"]


def test_inventory_main_missing_file(tmp_path):
    assert inventory_main([
        "--catalogue", str(tmp_path / "absent.parquet"),
        "--enrichment", str(tmp_path / "absent2.parquet"),
        "--dr3", str(tmp_path / "absent3.parquet"),
        "--dry-run"
    ]) == 2


def test_inventory_main_writes_report(tmp_path, capsys):
    paths, _, _, _ = build_dataset(tmp_path)
    output = tmp_path / "audits"
    code = inventory_main([
        "--catalogue", str(paths["dr4"]),
        "--enrichment", str(paths["enrichment"]),
        "--dr3", str(paths["dr3"]),
        "--output", str(output),
        "--no-reference-hashes"
    ])
    assert code == 0
    assert (output / "inventory.json").is_file()
    assert "Rapport DR4-10-A : 0 echec" in capsys.readouterr().out


def test_reference_constants_are_documented_fingerprints():
    assert len(EXPECTED_SHA256["dr4"]) == 64
    assert len(EXPECTED_SHA256["enrichment"]) == 64
    assert EXPECTED_COUNTS["dr4"] == 1864797
    assert EXPECTED_COUNTS["dr3"] == 372226
