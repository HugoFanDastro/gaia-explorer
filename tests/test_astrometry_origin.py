"""Astrometric origin: vocabulary, join, metadata and inspector block.

The enrichment is a real file outside the repository. These tests build a small
one in a temporary directory, so they run on a machine without the data and
never read the 21 MB ACQ02 table.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from fastapi.testclient import TestClient

from config.releases import CORE_COLUMNS, DR4_COLUMNS
from src.api import release_runtime, server
from src.api.release_runtime import ReleaseManager
from src.science.astrometry_origin import (
    COLUMNS,
    ORIGINS,
    attach,
    describe,
    summarise
)
from src.science.source_details import build_source_details
from src.storage.cache import load_cache

CORRELATIONS = (
    "ra_dec_corr", "ra_parallax_corr", "ra_pmra_corr", "ra_pmdec_corr",
    "dec_parallax_corr", "dec_pmra_corr", "dec_pmdec_corr",
    "parallax_pmra_corr", "parallax_pmdec_corr", "pmra_pmdec_corr"
)

IDS = np.array(
    [5853498713190525696, 4056202062637638016, 4056206112837830019],
    dtype=np.int64
)


def dr4_frame():

    frame = pd.DataFrame(
        {
            "source_id": IDS,
            "ra": [10.0, 20.0, 30.0],
            "dec": [-5.0, -4.0, -3.0],
            "parallax": [20.0, 21.0, 22.0],
            "parallax_error": [0.2, 0.2, 0.2],
            "pmra": [1.0, 2.0, 3.0],
            "pmdec": [-1.0, -2.0, -3.0],
            "radial_velocity": [10.0, np.nan, np.nan],
            "phot_g_mean_mag": [14.0, 15.0, 16.0],
            "bp_rp": [0.5, 1.0, 1.5],
            "parallax_over_error": [100.0, 105.0, 110.0],
            "ra_error": [0.1] * 3,
            "dec_error": [0.1] * 3,
            "pmra_error": [0.1] * 3,
            "pmdec_error": [0.1] * 3,
            "radial_velocity_error": [1.0] * 3,
            "astrometric_excess_noise": [0.1] * 3,
            "ruwe": [1.0, np.nan, np.nan],
            "visibility_periods_used": np.array([20, 0, 0], dtype="int16"),
            "astrometric_n_good_obs_al": np.array([200] * 3, dtype="int16"),
            "astrometric_chi2_al": [100.0] * 3,
            "ipd_frac_multi_peak": np.array([2, 2, 2], dtype="int16"),
            "phot_bp_mean_mag": [14.5, 16.0, 17.5],
            "phot_rp_mean_mag": [14.0, 15.0, 16.0],
            "phot_bp_mean_flux_error": [0.01] * 3,
            "phot_rp_mean_flux_error": [0.01] * 3,
            "ref_epoch": [2017.5] * 3
        }
    )

    for column in CORRELATIONS:
        frame[column] = 0.0

    return frame[list(DR4_COLUMNS)]


def enrichment_frame():

    return pd.DataFrame(
        {
            "source_id": IDS,
            "astrometry_origin": [
                "all_source_astrometry",
                "gaia_source_environment",
                "nss_two_body_orbit"
            ],
            "astrometric_params": np.array([95, 31, 2079], dtype="int16"),
            "astrometric_sigma5d_max": np.array(
                [1.5, np.nan, np.nan], dtype="float32"
            ),
            "astrometric_gof_al": np.array(
                [0.5, np.nan, 2.0], dtype="float32"
            )
        }
    )


def write_enrichment(path, frame=None):

    frame = enrichment_frame() if frame is None else frame

    pq.write_table(
        pa.Table.from_pandas(frame[list(COLUMNS)], preserve_index=False),
        path
    )

    return path


# ------------------------------------------------------------------ vocabulary


def test_every_origin_has_a_documented_reading():

    for origin, entry in ORIGINS.items():

        assert entry["label"]
        assert entry["definition"]
        assert entry["distance_reading"]

        described = describe(origin)

        assert described["origin"] == origin
        assert described["indicators"] == list(entry["indicators"])


def test_unknown_origin_is_not_described():

    assert describe("something_else") is None
    assert describe(None) is None
    assert describe(float("nan")) is None


def test_ruwe_is_claimed_only_where_it_is_published():

    with_ruwe = [
        origin for origin, entry in ORIGINS.items()
        if "ruwe" in entry["indicators"]
    ]

    assert with_ruwe == ["all_source_astrometry"]


# --------------------------------------------------------------------- summary


def test_summary_counts_and_availability():

    frame = dr4_frame().merge(
        enrichment_frame(), on="source_id", how="left", validate="one_to_one"
    )

    report = summarise(frame)

    assert report["available"] is True
    assert report["counts"] == {
        "all_source_astrometry": 1,
        "gaia_source_environment": 1,
        "nss_two_body_orbit": 1
    }
    assert report["unknown_count"] == 0

    agis = next(
        entry for entry in report["origins"]
        if entry["origin"] == "all_source_astrometry"
    )

    assert agis["published"]["ruwe"] == 1.0
    assert agis["published"]["sigma5d_max"] == 1.0

    environment = next(
        entry for entry in report["origins"]
        if entry["origin"] == "gaia_source_environment"
    )

    assert environment["published"]["ruwe"] == 0.0
    assert environment["published"]["sigma5d_max"] == 0.0


def test_summary_without_the_column_says_so():

    report = summarise(dr4_frame())

    assert report["available"] is False
    assert "origine" in report["reason"]


def test_summary_counts_uncovered_rows_as_unknown():

    frame = dr4_frame()

    frame["astrometry_origin"] = ["all_source_astrometry", None, None]

    report = summarise(frame)

    assert report["counts"] == {"all_source_astrometry": 1}
    assert report["unknown_count"] == 2


# ------------------------------------------------------------------------ join


def test_attach_joins_by_exact_identifier(tmp_path):

    path = write_enrichment(tmp_path / "enrichment.parquet")

    stars, report = attach(dr4_frame(), path)

    assert report["available"] is True
    assert report["coverage"] == 1.0
    assert list(stars["source_id"]) == list(IDS)
    assert stars["astrometry_origin"].iloc[0] == "all_source_astrometry"
    assert stars["astrometric_params"].iloc[2] == 2079


def test_attach_without_file_changes_nothing():

    frame = dr4_frame()

    stars, report = attach(frame, None)

    assert report["available"] is False
    assert stars is frame
    assert "astrometry_origin" not in stars.columns


def test_attach_rejects_duplicate_identifiers(tmp_path):

    frame = enrichment_frame()

    frame = pd.concat([frame, frame.iloc[[0]]], ignore_index=True)

    path = write_enrichment(tmp_path / "duplicates.parquet", frame)

    with pytest.raises(ValueError):

        attach(dr4_frame(), path)


def test_attach_rejects_float_identifiers(tmp_path):

    frame = enrichment_frame()

    frame["source_id"] = frame["source_id"].astype("float64")

    path = write_enrichment(tmp_path / "floats.parquet", frame)

    with pytest.raises(ValueError):

        attach(dr4_frame(), path)


# ------------------------------------------------------------------- inspector


def test_inspector_shows_the_origin_and_the_indicators():

    frame = dr4_frame().merge(
        enrichment_frame(), on="source_id", how="left", validate="one_to_one"
    )

    frame["distance_pc"] = 1000.0 / frame["parallax"]
    frame["absolute_g_mag"] = 1.0
    frame["x"] = 1.0
    frame["y"] = 2.0
    frame["z"] = 3.0

    details = build_source_details(frame, 0)

    assert details["astrometry"]["origin"] == "all_source_astrometry"
    assert details["astrometry"]["label"] == "Astronomie nominale (AGIS)"
    assert details["astrometry"]["astrometric_params"] == 95
    assert details["astrometry"]["astrometric_sigma5d_max"] == pytest.approx(
        1.5, rel=1e-6
    )


def test_inspector_reports_a_missing_indicator_as_null():

    frame = dr4_frame().merge(
        enrichment_frame(), on="source_id", how="left", validate="one_to_one"
    )

    frame["distance_pc"] = 1000.0 / frame["parallax"]
    frame["absolute_g_mag"] = 1.0
    frame["x"] = 1.0
    frame["y"] = 2.0
    frame["z"] = 3.0

    details = build_source_details(frame, 1)

    assert details["astrometry"]["origin"] == "gaia_source_environment"
    assert details["astrometry"]["astrometric_sigma5d_max"] is None
    assert details["astrometry"]["astrometric_gof_al"] is None


def test_inspector_without_origin_keeps_the_dr3_shape():

    frame = dr4_frame()

    frame["distance_pc"] = 1000.0 / frame["parallax"]
    frame["absolute_g_mag"] = 1.0
    frame["x"] = 1.0
    frame["y"] = 2.0
    frame["z"] = 3.0

    details = build_source_details(frame, 0)

    assert details["astrometry"] is None


# ------------------------------------------------------------------------- API


@pytest.fixture
def client(monkeypatch, tmp_path):

    dr3_path = tmp_path / "gaia_dr3_full_sky_100pc.parquet"
    dr4_path = tmp_path / "gaia_dr4_full_sky_100pc.parquet"

    pd.DataFrame(
        {
            "source_id": np.array([123, 456], dtype=np.int64),
            "ra": [0.0, 90.0],
            "dec": [0.0, 0.0],
            "parallax": [10.0, 20.0],
            "parallax_error": [0.5, 1.0],
            "pmra": [10.0, np.nan],
            "pmdec": [5.0, np.nan],
            "radial_velocity": [15.0, np.nan],
            "bp_rp": [0.82, 2.5],
            "phot_g_mean_mag": [10.0, 12.0]
        }
    )[list(CORE_COLUMNS)].to_parquet(dr3_path, index=False)

    dr4_frame().to_parquet(dr4_path, index=False)

    path = write_enrichment(tmp_path / "enrichment.parquet")

    monkeypatch.setattr(
        release_runtime,
        "enrichment_path_for",
        lambda release: path if release.name == "DR4" else None
    )

    manager = ReleaseManager(
        loader=load_cache,
        paths={"DR3": dr3_path, "DR4": dr4_path},
        record_benchmarks=False
    )

    monkeypatch.setattr(server, "create_manager", lambda: manager)

    with TestClient(server.app) as test_client:
        yield test_client


def test_metadata_publishes_the_origin_counts(client):

    client.post("/api/release", json={"release": "DR4", "profile": "raw"})

    metadata = client.get("/api/metadata").json()
    report = metadata["astrometry_origin"]

    assert report["available"] is True
    assert report["enrichment"]["coverage"] == 1.0
    assert sum(report["counts"].values()) == metadata["source_count"]
    assert report["counts"]["gaia_source_environment"] == 1


def test_metadata_keeps_the_distance_qualification_unchanged(client):

    client.post("/api/release", json={"release": "DR4", "profile": "raw"})

    metadata = client.get("/api/metadata").json()

    # L'origine ne remplace jamais la qualification : les deux blocs coexistent
    # et la qualification garde ses quatre niveaux documentes.
    assert metadata["distance_quality"]["available"] is True
    assert sum(metadata["distance_quality"]["counts"].values()) == (
        metadata["source_count"]
    )


def test_dr3_publishes_no_origin(client):

    metadata = client.get("/api/metadata").json()

    assert metadata["astrometry_origin"]["available"] is False

    details = client.get("/api/source/0").json()

    assert details["astrometry"] is None
