"""Tests for the audit measurements and the per-criterion breakdown."""

import numpy as np
import pandas as pd
import pytest

from config.profiles import COVARIANCE_COLUMNS
from src.science.audit import (
    cell_counts,
    density_summary,
    elongation,
    healpix_cell,
    kinematic_reasons
)
from src.science.profiles import criterion_breakdown, evaluate


def covariance_columns(value=0.1):
    return {column: [value] * 4 for column in COVARIANCE_COLUMNS}


def test_healpix_cell_reads_the_identifier():
    pixel = 5
    identifier = (pixel << 35) | 12345

    assert healpix_cell(np.array([identifier]), 12)[0] == pixel
    assert healpix_cell(np.array([identifier]), 0)[0] == pixel >> 24
    assert healpix_cell(np.array([identifier]), 6)[0] == pixel >> 12


def test_healpix_cell_rejects_an_invalid_level():
    with pytest.raises(ValueError):
        healpix_cell(np.array([1]), 13)

    with pytest.raises(ValueError):
        healpix_cell(np.array([1]), -1)

    with pytest.raises(ValueError):
        healpix_cell(np.array([1]), True)


def test_healpix_cell_rejects_a_negative_identifier():
    with pytest.raises(ValueError):
        healpix_cell(np.array([-1]), 5)


def test_cell_counts_keeps_the_empty_cells():
    counts = cell_counts(np.array([0, 0, 3]), 1)

    assert counts.size == 48
    assert counts[0] == 2
    assert counts[3] == 1
    assert counts.sum() == 3


def test_cell_counts_rejects_a_cell_outside_the_grid():
    with pytest.raises(ValueError):
        cell_counts(np.array([48]), 1)


def test_density_summary_measures_the_contrast():
    summary = density_summary(np.array([10, 10, 10, 100]))

    assert summary["median"] == 10
    assert summary["max"] == 100
    assert summary["contrast"] == 10
    assert summary["empty"] == 0


def test_density_summary_rejects_an_empty_map():
    with pytest.raises(ValueError):
        density_summary(np.array([]))


def test_kinematic_reasons_splits_every_cause():
    frame = pd.DataFrame(
        {
            "ra": [1.0, 2.0, 3.0, 4.0],
            "dec": [0.0, 0.0, 0.0, 0.0],
            "parallax": [10.0, 10.0, 10.0, -1.0],
            "pmra": [1.0, 1.0, np.nan, 1.0],
            "pmdec": [1.0, 1.0, 1.0, 1.0],
            "radial_velocity": [5.0, np.nan, 5.0, 5.0]
        }
    )

    reasons = kinematic_reasons(frame)

    assert reasons["total"] == 4
    assert reasons["complete"] == 1
    assert reasons["partial"] == 1
    assert reasons["unavailable"] == 2
    assert reasons["proper_motion_missing"] == 1
    assert reasons["position_invalid"] == 1
    assert reasons["radial_velocity_published"] == 3
    assert reasons["complete"] + reasons["partial"] + reasons["unavailable"] == 4


def test_elongation_detects_a_radial_filament():
    generator = np.random.default_rng(0)
    radius = np.linspace(20.0, 80.0, 500)

    points = (
        radius[:, None] * np.array([1.0, 0.0, 0.0])
        + generator.normal(scale=0.05, size=(500, 3))
    )

    shape = elongation(points)

    assert shape["alignment"] > 0.99
    assert shape["ratio"] > 100
    assert shape["median_distance_pc"] == pytest.approx(50.0, abs=1.0)


def test_elongation_rejects_invalid_input():
    with pytest.raises(ValueError):
        elongation(np.zeros((2, 3)))

    with pytest.raises(ValueError):
        elongation(np.zeros((5, 2)))

    with pytest.raises(ValueError):
        elongation(np.full((5, 3), np.nan))


def test_criterion_breakdown_is_cumulative():
    frame = pd.DataFrame(
        {
            "visibility_periods_used": [5, 20, 20, 20],
            "parallax_over_error": [10.0, 10.0, 30.0, 30.0],
            "ruwe": [1.0, 1.0, 1.0, 50.0],
            "astrometric_excess_noise": [0.0, 0.0, 0.0, 0.0],
            "ipd_frac_multi_peak": [0, 0, 0, 0],
            **covariance_columns()
        }
    )

    report = criterion_breakdown(frame, "strict")

    assert report["kept"] == 1

    first = report["criteria"][0]
    assert first["key"] == "visibility_periods"
    assert first["excluded"] == 1
    assert first["kept_after"] == 3

    assert report["criteria"][-1]["kept_after"] == report["kept"]
    assert report["criteria"][-1]["cumulative_excluded"] == 3


def test_criterion_breakdown_agrees_with_evaluate():
    generator = np.random.default_rng(1)
    size = 200

    frame = pd.DataFrame(
        {
            "visibility_periods_used": generator.integers(0, 40, size),
            "parallax_over_error": generator.uniform(5, 60, size),
            "ruwe": generator.uniform(0.5, 20, size),
            "astrometric_excess_noise": generator.uniform(0, 5, size),
            "ipd_frac_multi_peak": generator.integers(0, 30, size),
            **{
                column: generator.uniform(-0.5, 0.5, size)
                for column in COVARIANCE_COLUMNS
            }
        }
    )

    for name in ("standard", "strict", "custom"):

        assert (
            criterion_breakdown(frame, name)["kept"]
            == evaluate(frame, name)["kept"]
        )


def test_criterion_breakdown_refuses_a_missing_column():
    with pytest.raises(ValueError):
        criterion_breakdown(pd.DataFrame({"ra": [1.0]}), "standard")


def test_criterion_breakdown_of_raw_keeps_everything():
    frame = pd.DataFrame({"ra": [1.0, 2.0, 3.0]})

    report = criterion_breakdown(frame, "raw")

    assert report["kept"] == 3
    assert report["criteria"] == []
