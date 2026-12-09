"""Analytic end-to-end test of the time propagation.

One source, one proper motion, one distance: the displacement after a given
time is known in closed form, so the test does not compare the code with a
value the code itself produced.

    14 mas/yr at 30 pc
      = 14e-3 arcsec/yr * 30 pc
      = 2.0362e-6 pc/yr
      = 0.002036 pc in 1 000 yr
      = 2.036 pc in 1 000 000 yr

The last line is the trap this test guards: 2 pc is the displacement after a
million years, not after a thousand.
"""

import numpy as np
import pandas as pd
import pytest

from src.api.catalogue_streams import build_catalogue
from src.science.coordinates import compute_coordinates
from src.science.kinematics import (
    MOTION_PARTIAL,
    compute_kinematics,
    propagate_positions
)

PARSEC_PER_ARCSEC = np.pi / (180.0 * 3600.0)

PROPER_MOTION_MAS_YEAR = 14.0
DISTANCE_PC = 30.0
EXPECTED_PC_PER_YEAR = (
    PROPER_MOTION_MAS_YEAR * 1e-3 * PARSEC_PER_ARCSEC * DISTANCE_PC
)


def one_star():
    return pd.DataFrame(
        {
            "source_id": np.array([5853498713190525696], dtype=np.int64),
            "ra": [0.0],
            "dec": [0.0],
            "parallax": [1000.0 / DISTANCE_PC],
            "parallax_error": [0.1],
            "pmra": [PROPER_MOTION_MAS_YEAR],
            "pmdec": [0.0],
            "radial_velocity": [np.nan],
            "phot_g_mean_mag": [10.0],
            "bp_rp": [0.8]
        }
    )


def test_expected_displacement_is_two_thousandths_of_a_parsec():
    assert EXPECTED_PC_PER_YEAR == pytest.approx(2.0362e-6, rel=1e-3)
    assert EXPECTED_PC_PER_YEAR * 1000 == pytest.approx(0.002036, rel=1e-3)


def test_distance_and_position():
    stars = compute_coordinates(one_star())

    assert stars["distance_pc"].iloc[0] == pytest.approx(DISTANCE_PC)
    assert stars["x"].iloc[0] == pytest.approx(DISTANCE_PC)
    assert stars["y"].iloc[0] == pytest.approx(0.0, abs=1e-12)


def test_velocity_matches_the_analytic_value():
    stars = compute_kinematics(compute_coordinates(one_star()))

    # ra = 0, dec = 0: the east tangent is +y, so the whole motion is on y.
    assert stars["vx_pc_year"].iloc[0] == pytest.approx(0.0, abs=1e-15)
    assert stars["vy_pc_year"].iloc[0] == pytest.approx(
        EXPECTED_PC_PER_YEAR, rel=1e-6
    )
    assert stars["vz_pc_year"].iloc[0] == pytest.approx(0.0, abs=1e-15)

    # 2.0362e-6 pc/yr is 1.991 km/s.
    assert stars["speed_km_s"].iloc[0] == pytest.approx(1.991, rel=1e-3)
    assert stars["motion_status"].iloc[0] == MOTION_PARTIAL


def test_propagation_over_one_thousand_years():
    stars = compute_kinematics(compute_coordinates(one_star()))

    positions = propagate_positions(stars, 1000.0, include_partial=True)

    assert positions[0, 1] == pytest.approx(0.002036, rel=1e-3)

    # The editorial error this test exists for: 2 pc is a million years.
    assert positions[0, 1] < 0.01


def test_propagation_over_the_full_horizon():
    stars = compute_kinematics(compute_coordinates(one_star()))

    positions = propagate_positions(stars, 100_000.0, include_partial=True)

    assert positions[0, 1] == pytest.approx(0.20362, rel=1e-3)


def test_a_million_years_is_outside_the_documented_horizon():
    """2 pc is the displacement after a million years, not after a thousand."""

    stars = compute_kinematics(compute_coordinates(one_star()))

    with pytest.raises(ValueError):
        propagate_positions(stars, 1e6, include_partial=True)


def test_partial_source_stays_fixed_without_the_option():
    stars = compute_kinematics(compute_coordinates(one_star()))

    positions = propagate_positions(stars, 1000.0, include_partial=False)

    assert positions[0, 1] == pytest.approx(0.0, abs=1e-12)


def test_served_buffer_carries_the_analytic_velocity():
    """The whole chain, up to the bytes the browser receives."""

    enriched, buffers = build_catalogue(one_star())

    kinematics = np.frombuffer(
        buffers["kinematics"].tobytes(), dtype="<f4"
    ).reshape(-1, 4)

    assert kinematics.shape == (1, 4)
    assert kinematics[0, 1] == pytest.approx(EXPECTED_PC_PER_YEAR, rel=1e-5)
    assert kinematics[0, 3] == MOTION_PARTIAL

    positions = np.frombuffer(
        buffers["positions"].tobytes(), dtype="<f4"
    ).reshape(-1, 3)

    assert positions[0, 0] == pytest.approx(DISTANCE_PC, rel=1e-6)
    assert enriched["distance_pc"].iloc[0] == pytest.approx(DISTANCE_PC)
