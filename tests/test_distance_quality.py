"""Tests for the per-source qualification of the parallax distance."""

import numpy as np
import pandas as pd
import pytest

from config.profiles import COVARIANCE_COLUMNS, STRICT_CRITERIA
from src.science.distance_quality import (
    CAUTION,
    INSUFFICIENT,
    QUALIFIED,
    UNDETERMINED,
    classify,
    describe
)


def frame(rows):
    """Build a frame from a list of indicator dictionaries."""

    base = {
        "visibility_periods_used": 20,
        "ruwe": 1.0,
        "astrometric_excess_noise": 0.0,
        "ipd_frac_multi_peak": 0,
        **{column: 0.1 for column in COVARIANCE_COLUMNS}
    }

    return pd.DataFrame([{**base, **row} for row in rows])


def test_the_four_levels_are_assigned():
    levels, report = classify(
        frame(
            [
                {},
                {"ruwe": 50.0},
                {"visibility_periods_used": 5},
                {"visibility_periods_used": 0, "ruwe": np.nan}
            ]
        )
    )

    assert levels.tolist() == [
        QUALIFIED,
        CAUTION,
        INSUFFICIENT,
        UNDETERMINED
    ]

    assert report["available"] is True
    assert report["calibrated"] is False
    assert sum(report["counts"].values()) == 4


def test_a_missing_indicator_never_counts_as_qualified():
    levels, _ = classify(
        frame([{"ruwe": np.nan}, {"astrometric_excess_noise": np.nan}])
    )

    assert levels.tolist() == [CAUTION, CAUTION]


def test_an_unknown_covariance_is_not_qualified():
    levels, _ = classify(frame([{"ra_dec_corr": np.nan}]))

    assert levels.tolist() == [CAUTION]


def test_thresholds_come_from_the_profile_declaration():
    _, report = classify(frame([{}]))

    declared = {
        criterion.key: criterion.maximum
        for criterion in STRICT_CRITERIA
        if criterion.maximum is not None
    }

    assert report["thresholds"]["ruwe_max"] == declared["ruwe"]
    assert (
        report["thresholds"]["excess_noise_max_mas"]
        == declared["astrometric_excess_noise"]
    )
    assert (
        report["thresholds"]["ipd_frac_multi_peak_max"]
        == declared["ipd_frac_multi_peak"]
    )
    assert report["visibility_floor"] == 10


def test_a_release_without_the_indicators_is_not_classified():
    levels, report = classify(pd.DataFrame({"ra": [1.0], "dec": [2.0]}))

    assert levels is None
    assert report["available"] is False
    assert report["levels"] == []


def test_the_report_states_that_it_is_not_a_probability():
    _, report = classify(frame([{}]))

    assert report["calibrated"] is False
    assert "probabilite" in report["caveat"]


def test_describe_returns_the_documented_entry():
    entry = describe(UNDETERMINED)

    assert entry["key"] == "undetermined"
    assert "n'est pas calculé" in entry["definition"]
    assert describe(None) is None
    assert describe(99) is None


def test_counts_are_monotone_with_the_indicators():
    levels, report = classify(
        frame(
            [
                {},
                {"ruwe": 9.0},
                {"visibility_periods_used": 9},
                {"visibility_periods_used": 0}
            ]
        )
    )

    assert report["counts"]["qualified"] == 1
    assert report["counts"]["caution"] == 1
    assert report["counts"]["insufficient"] == 1
    assert report["counts"]["undetermined"] == 1
    assert levels[0] == QUALIFIED
