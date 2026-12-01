
import numpy as np
import pandas as pd

from src.science.photometry import (
    compute_photometry,
    compute_stellar_colors
)


def test_absolute_magnitude_10pc():

    stars = pd.DataFrame({
        "phot_g_mean_mag": [5.0],
        "distance_pc": [10.0]
    })

    result = compute_photometry(stars)

    assert result["absolute_g_mag"].iloc[0] == 5.0


def test_absolute_magnitude_100pc():

    stars = pd.DataFrame({
        "phot_g_mean_mag": [10.0],
        "distance_pc": [100.0]
    })

    result = compute_photometry(stars)

    assert result["absolute_g_mag"].iloc[0] == 5.0


def test_absolute_magnitude_1pc():

    stars = pd.DataFrame({
        "phot_g_mean_mag": [0.0],
        "distance_pc": [1.0]
    })

    result = compute_photometry(stars)

    assert result["absolute_g_mag"].iloc[0] == 5.0


def test_invalid_photometry():

    stars = pd.DataFrame({
        "phot_g_mean_mag": [np.nan, 5.0, 5.0, 5.0, np.inf],
        "distance_pc": [10.0, 0.0, -10.0, np.inf, 10.0]
    })

    result = compute_photometry(stars)

    assert result["absolute_g_mag"].isna().all()


def test_original_data_preserved():

    stars = pd.DataFrame({
        "phot_g_mean_mag": [5.0],
        "distance_pc": [10.0]
    })

    original = stars.copy(deep=True)

    compute_photometry(stars)

    pd.testing.assert_frame_equal(stars, original)


def test_reference_colors():

    colors = compute_stellar_colors(
        [-0.5, 0.82, 4.0]
    )

    expected = np.array([
        [145, 181, 255],
        [255, 244, 218],
        [230, 109, 72]
    ], dtype=np.uint8)

    np.testing.assert_array_equal(colors, expected)


def test_missing_colors():

    colors = compute_stellar_colors(
        [np.nan, np.inf, -np.inf]
    )

    expected = np.full(
        (3, 3),
        150,
        dtype=np.uint8
    )

    np.testing.assert_array_equal(colors, expected)


def test_color_boundaries():

    colors = compute_stellar_colors(
        [-10.0, 10.0]
    )

    expected = np.array([
        [145, 181, 255],
        [230, 109, 72]
    ], dtype=np.uint8)

    np.testing.assert_array_equal(colors, expected)


def test_color_interpolation():

    colors = compute_stellar_colors([0.25])

    expected = np.array([
        [215, 228, 255]
    ], dtype=np.uint8)

    np.testing.assert_array_equal(colors, expected)


def test_empty_colors():

    colors = compute_stellar_colors([])

    assert colors.shape == (0, 3)
    assert colors.dtype == np.uint8
