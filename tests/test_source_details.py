
import numpy as np
import pandas as pd
import pytest

from src.science.source_details import (
    build_source_details,
    safe_float
)


@pytest.fixture
def catalogue():

    return pd.DataFrame({
        "source_id": [
            1234567890123456789,
            1234567890123456790
        ],

        "distance_pc": [10.0, 20.0],

        "ra": [0.0, 90.0],
        "dec": [0.0, 0.0],

        "parallax": [100.0, 50.0],
        "parallax_error": [1.0, 2.0],

        "pmra": [10.0, np.nan],
        "pmdec": [-5.0, np.nan],

        "radial_velocity": [12.0, np.nan],

        "phot_g_mean_mag": [5.0, 10.0],
        "absolute_g_mag": [5.0, 8.49485],

        "bp_rp": [0.82, np.nan],

        "x": [10.0, 0.0],
        "y": [0.0, 20.0],
        "z": [0.0, 0.0]
    })


def test_exact_source_id(catalogue):

    result = build_source_details(catalogue, 0)

    assert result["source_id"] == (
        "1234567890123456789"
    )


def test_adjacent_source_ids(catalogue):

    first = build_source_details(catalogue, 0)
    second = build_source_details(catalogue, 1)

    assert first["source_id"] != second["source_id"]


def test_distance_conversion(catalogue):

    result = build_source_details(catalogue, 0)

    assert result["distance_ly"] == pytest.approx(
        32.61563777
    )


def test_missing_values(catalogue):

    result = build_source_details(catalogue, 1)

    assert result["bp_rp"] is None
    assert result["pmra_mas_yr"] is None
    assert result["pmdec_mas_yr"] is None
    assert result["radial_velocity_km_s"] is None


def test_parallax_snr(catalogue):

    result = build_source_details(catalogue, 0)

    assert result["parallax_snr"] == 100.0


def test_position(catalogue):

    result = build_source_details(catalogue, 0)

    assert result["position_pc"] == {
        "x": 10.0,
        "y": 0.0,
        "z": 0.0
    }


def test_negative_index(catalogue):

    with pytest.raises(IndexError):
        build_source_details(catalogue, -1)


def test_out_of_bounds_index(catalogue):

    with pytest.raises(IndexError):
        build_source_details(catalogue, 2)


def test_safe_float():

    assert safe_float(np.nan) is None
    assert safe_float(np.inf) is None
    assert safe_float(-np.inf) is None
    assert safe_float(None) is None
    assert safe_float(0.0) == 0.0
    assert safe_float(12.5) == 12.5
