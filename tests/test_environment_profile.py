"""Experimental Source Environment profile and the origin stream.

The profile selects a population, it does not qualify it: no diagnostic
indicator is required, because the Source Environment module publishes none.
These tests lock that rule, the experimental flag, and the byte stream the
browser filter reads.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from config.profiles import (
    DEFAULT_PROFILE,
    PROFILES,
    get_profile,
    public_profile_names
)
from src.api.catalogue_streams import build_catalogue
from src.science.astrometry_origin import (
    CODE_BY_ORIGIN,
    CODES,
    ORIGINS,
    encode
)
from src.science.profiles import evaluate

CORRELATIONS = (
    "ra_dec_corr", "ra_parallax_corr", "ra_pmra_corr", "ra_pmdec_corr",
    "dec_parallax_corr", "dec_pmra_corr", "dec_pmdec_corr",
    "parallax_pmra_corr", "parallax_pmdec_corr", "pmra_pmdec_corr"
)


def frame():

    data = pd.DataFrame(
        {
            "source_id": np.array([1, 2, 3, 4], dtype=np.int64),
            "ra": [10.0, 20.0, 30.0, 40.0],
            "dec": [-5.0, -4.0, -3.0, -2.0],
            "parallax": [20.0, 21.0, 22.0, 23.0],
            "parallax_error": [0.2, 0.2, 0.2, 0.2],
            "pmra": [1.0, 2.0, 3.0, 4.0],
            "pmdec": [-1.0, -2.0, -3.0, -4.0],
            "radial_velocity": [10.0, np.nan, np.nan, np.nan],
            "phot_g_mean_mag": [14.0, 15.0, 16.0, 17.0],
            "bp_rp": [0.5, 1.0, 1.5, 2.0],
            "parallax_over_error": [100.0, 105.0, 110.0, 115.0],
            "ruwe": [1.0, np.nan, np.nan, np.nan],
            "astrometric_excess_noise": [0.1, np.nan, np.nan, np.nan],
            "visibility_periods_used": np.array([20, 0, 0, 0], dtype="int16"),
            "ipd_frac_multi_peak": np.array([2, 2, 2, 2], dtype="int16"),
            "ref_epoch": [2017.5] * 4,
            "astrometry_origin": [
                "all_source_astrometry",
                "gaia_source_environment",
                "gaia_source_environment",
                "nss_two_body_orbit"
            ]
        }
    )

    for column in CORRELATIONS:
        data[column] = 0.0

    return data


# ------------------------------------------------------------------- profile


def test_environment_profile_is_experimental_and_not_default():

    definition = get_profile("environment")

    assert definition.experimental is True
    assert definition.warning
    assert DEFAULT_PROFILE == "raw"
    assert "environment" not in public_profile_names()
    assert "environment" in PROFILES


def test_environment_profile_keeps_only_that_population():

    report = evaluate(frame(), "environment")

    assert report["available"] is True
    assert report["kept"] == 2
    assert report["excluded"] == 2
    assert report["experimental"] is True
    assert report["warning"] in report["warnings"]


def test_environment_profile_asks_no_quality_indicator():

    definition = get_profile("environment")

    assert definition.required_columns == ("astrometry_origin",)

    # Aucun critere numerique : le module ne publie ni RUWE, ni exces de
    # bruit, ni sigma5d, ni gof, ni periodes de visibilite utilisables.
    for criterion in definition.criteria:
        assert criterion.minimum is None
        assert criterion.maximum is None
        assert criterion.value == "gaia_source_environment"


def test_environment_profile_is_unavailable_without_the_origin():

    report = evaluate(frame().drop(columns=["astrometry_origin"]), "environment")

    assert report["available"] is False
    assert "astrometry_origin" in report["reason"]


def test_environment_profile_does_not_touch_the_other_profiles():

    # Les seuils des profils existants ne changent pas.
    assert get_profile("standard").criteria[0].minimum == 10
    assert get_profile("strict").criteria[0].minimum == 10
    ruwe = [
        criterion for criterion in get_profile("strict").criteria
        if criterion.key == "ruwe"
    ][0]

    assert ruwe.maximum == pytest.approx(8.211439180374134)


# -------------------------------------------------------------------- stream


def test_origin_codes_cover_every_documented_origin():

    keys = {entry["key"] for entry in CODES}

    assert keys == {
        "unknown",
        "all_source_astrometry",
        "gaia_source_environment",
        "non_single_star",
        "crowded_field_source"
    }

    for origin, code in CODE_BY_ORIGIN.items():

        assert code in {entry["code"] for entry in CODES}
        assert origin in ORIGINS


def test_encode_gives_one_byte_per_source():

    codes = encode(frame())

    assert codes.dtype == np.uint8
    assert list(codes) == [1, 2, 2, 3]


def test_encode_marks_an_unpublished_origin_as_unknown():

    data = frame()

    data.loc[0, "astrometry_origin"] = None

    assert encode(data)[0] == 0


def test_encode_without_the_column_is_all_unknown():

    codes = encode(frame().drop(columns=["astrometry_origin"]))

    assert list(codes) == [0, 0, 0, 0]


def test_catalogue_streams_carry_the_origin():

    enriched, buffers = build_catalogue(frame())

    assert "origins" in buffers
    assert buffers["origins"].dtype == np.uint8
    assert buffers["origins"].nbytes == len(enriched)
    assert list(buffers["origins"]) == [1, 2, 2, 3]
