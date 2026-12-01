
import numpy as np
import pandas as pd
import pytest

from src.science.kinematics import (
    compute_kinematics,
    propagate_positions,
    compute_closest_approach,
    KM_S_TO_PC_YEAR,
    TANGENTIAL_FACTOR,
    MOTION_COMPLETE,
    MOTION_PARTIAL,
    MOTION_UNAVAILABLE
)


def make_star(**overrides):

    data = {
        "ra": 0.0,
        "dec": 0.0,
        "parallax": 100.0,
        "pmra": 0.0,
        "pmdec": 0.0,
        "radial_velocity": 0.0,
        "x": 10.0,
        "y": 0.0,
        "z": 0.0
    }

    data.update(overrides)

    return pd.DataFrame([data])


def test_radial_velocity_x():

    result = compute_kinematics(
        make_star(radial_velocity=30)
    )

    np.testing.assert_allclose(
        result[
            ["vx_km_s", "vy_km_s", "vz_km_s"]
        ].iloc[0],
        [30, 0, 0],
        atol=1e-10
    )


def test_radial_velocity_y():

    result = compute_kinematics(
        make_star(
            ra=90,
            radial_velocity=30
        )
    )

    np.testing.assert_allclose(
        result[
            ["vx_km_s", "vy_km_s", "vz_km_s"]
        ].iloc[0],
        [0, 30, 0],
        atol=1e-10
    )


def test_radial_velocity_z():

    result = compute_kinematics(
        make_star(
            dec=90,
            radial_velocity=30
        )
    )

    np.testing.assert_allclose(
        result[
            ["vx_km_s", "vy_km_s", "vz_km_s"]
        ].iloc[0],
        [0, 0, 30],
        atol=1e-10
    )


def test_proper_motion_ra():

    result = compute_kinematics(
        make_star(pmra=100)
    )

    assert result.iloc[0]["vy_km_s"] == (
        pytest.approx(TANGENTIAL_FACTOR)
    )


def test_proper_motion_dec():

    result = compute_kinematics(
        make_star(pmdec=100)
    )

    assert result.iloc[0]["vz_km_s"] == (
        pytest.approx(TANGENTIAL_FACTOR)
    )


def test_pmra_cos_declination_convention():

    result = compute_kinematics(
        make_star(dec=60, pmra=100)
    )

    assert result.iloc[0]["vy_km_s"] == (
        pytest.approx(TANGENTIAL_FACTOR)
    )


def test_complete_motion():

    result = compute_kinematics(
        make_star()
    )

    assert result.iloc[0]["motion_status"] == (
        MOTION_COMPLETE
    )


def test_missing_radial_velocity():

    result = compute_kinematics(
        make_star(
            pmra=100,
            radial_velocity=np.nan
        )
    )

    assert result.iloc[0]["motion_status"] == (
        MOTION_PARTIAL
    )

    assert result.iloc[0]["vx_km_s"] == 0


def test_missing_proper_motion():

    result = compute_kinematics(
        make_star(pmra=np.nan)
    )

    assert result.iloc[0]["motion_status"] == (
        MOTION_UNAVAILABLE
    )

    assert np.isnan(
        result.iloc[0]["vx_km_s"]
    )


def test_invalid_parallax():

    result = compute_kinematics(
        make_star(parallax=0)
    )

    assert result.iloc[0]["motion_status"] == (
        MOTION_UNAVAILABLE
    )


def test_velocity_conversion():

    result = compute_kinematics(
        make_star(radial_velocity=1)
    )

    assert result.iloc[0]["vx_pc_year"] == (
        pytest.approx(
            1.022712165e-6,
            rel=1e-8
        )
    )


def test_zero_epoch():

    stars = compute_kinematics(
        make_star(radial_velocity=30)
    )

    np.testing.assert_array_equal(
        propagate_positions(stars, 0),
        [[10, 0, 0]]
    )


def test_future_position():

    stars = compute_kinematics(
        make_star(radial_velocity=30)
    )

    positions = propagate_positions(
        stars,
        10000
    )

    expected = (
        10 + 30 * KM_S_TO_PC_YEAR * 10000
    )

    assert positions[0, 0] == (
        pytest.approx(expected)
    )


def test_past_position():

    stars = compute_kinematics(
        make_star(radial_velocity=30)
    )

    positions = propagate_positions(
        stars,
        -10000
    )

    assert positions[0, 0] < 10


def test_partial_disabled_by_default():

    stars = compute_kinematics(
        make_star(
            pmra=100,
            radial_velocity=np.nan
        )
    )

    np.testing.assert_array_equal(
        propagate_positions(stars, 10000),
        [[10, 0, 0]]
    )


def test_partial_explicitly_enabled():

    stars = compute_kinematics(
        make_star(
            pmra=100,
            radial_velocity=np.nan
        )
    )

    positions = propagate_positions(
        stars,
        10000,
        include_partial=True
    )

    assert positions[0, 1] > 0


def test_unavailable_motion_stays_fixed():

    stars = compute_kinematics(
        make_star(pmra=np.nan)
    )

    np.testing.assert_array_equal(
        propagate_positions(
            stars,
            10000,
            include_partial=True
        ),
        [[10, 0, 0]]
    )


def test_epoch_limit():

    stars = compute_kinematics(
        make_star()
    )

    for epoch in [
        100001,
        -100001,
        np.nan,
        np.inf
    ]:

        with pytest.raises(ValueError):

            propagate_positions(
                stars,
                epoch
            )


def test_closest_approach_future():

    result = compute_closest_approach(
        [10, 2, 0],
        [-0.001, 0, 0]
    )

    assert result["delta_years"] == (
        pytest.approx(10000)
    )

    assert result["distance_pc"] == (
        pytest.approx(2)
    )

    assert result["epoch"] == (
        pytest.approx(12016)
    )


def test_closest_approach_past():

    result = compute_closest_approach(
        [10, 2, 0],
        [0.001, 0, 0]
    )

    assert result["delta_years"] == (
        pytest.approx(-10000)
    )


def test_closest_approach_stationary():

    assert compute_closest_approach(
        [10, 0, 0],
        [0, 0, 0]
    ) is None


def test_closest_approach_outside_range():

    result = compute_closest_approach(
        [10, 0, 0],
        [-0.000001, 0, 0]
    )

    assert not result[
        "within_simulation_range"
    ]


def test_invalid_approach_vectors():

    with pytest.raises(ValueError):

        compute_closest_approach(
            [10, 0, np.nan],
            [1, 0, 0]
        )


def test_original_catalogue_unchanged():

    original = make_star()

    before = original.copy(deep=True)

    compute_kinematics(original)

    pd.testing.assert_frame_equal(
        original,
        before
    )


def test_velocity_against_astropy():

    from astropy.coordinates import SkyCoord
    import astropy.units as u

    stars = make_star(
        ra=123.4,
        dec=-47.2,
        parallax=25,
        pmra=123.5,
        pmdec=-45.7,
        radial_velocity=-31.2
    )

    result = compute_kinematics(stars)

    reference = SkyCoord(
        ra=123.4 * u.deg,
        dec=-47.2 * u.deg,
        distance=40 * u.pc,
        pm_ra_cosdec=123.5 * u.mas / u.yr,
        pm_dec=-45.7 * u.mas / u.yr,
        radial_velocity=-31.2 * u.km / u.s,
        frame="icrs"
    )

    expected = reference.velocity.d_xyz.to_value(
        u.km / u.s
    )

    actual = result[
        ["vx_km_s", "vy_km_s", "vz_km_s"]
    ].iloc[0].to_numpy(dtype=float)

    np.testing.assert_allclose(
        actual,
        expected,
        rtol=1e-10,
        atol=1e-10
    )
