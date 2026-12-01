import numpy as np
import pandas as pd
import pytest

from src.science.validation import (
    validate_region,
    ScientificValidationError
)


@pytest.fixture
def valid_stars():

    pixel = 10
    level = 2

    factor = 2 ** (59 - 2 * level)

    return pd.DataFrame({
        "source_id": [pixel * factor + 1],
        "ra": [120.0],
        "dec": [30.0],
        "parallax": [20.0],
        "parallax_error": [1.0],
        "pmra": [10.0],
        "pmdec": [-5.0],
        "radial_velocity": [np.nan],
        "phot_g_mean_mag": [12.0],
        "bp_rp": [0.8]
    })


def test_valid_region(valid_stars):

    validate_region(valid_stars, 10, 2, 100)


@pytest.mark.parametrize(
    "column, value",
    [
        ("ra", 360.0),
        ("ra", np.nan),
        ("dec", 91.0),
        ("parallax", -1.0),
        ("parallax", 5.0),
        ("parallax_error", 0.0),
        ("parallax_error", 3.0),
        ("source_id", 1),
        ("radial_velocity", np.inf)
    ]
)
def test_invalid_scientific_value(
    valid_stars,
    column,
    value
):

    valid_stars.loc[0, column] = value

    with pytest.raises(ScientificValidationError):

        validate_region(valid_stars, 10, 2, 100)


def test_duplicate_ids(valid_stars):

    stars = pd.concat(
        [valid_stars, valid_stars],
        ignore_index=True
    )

    with pytest.raises(ScientificValidationError):

        validate_region(stars, 10, 2, 100)


def test_missing_optional_values(valid_stars):

    valid_stars["bp_rp"] = np.nan
    valid_stars["pmra"] = np.nan

    validate_region(valid_stars, 10, 2, 100)


def test_empty_region(valid_stars):

    validate_region(
        valid_stars.iloc[:0],
        10,
        2,
        100
    )


def test_float_source_id(valid_stars):

    valid_stars["source_id"] = (
        valid_stars["source_id"].astype(float)
    )

    with pytest.raises(ScientificValidationError):

        validate_region(valid_stars, 10, 2, 100)


def test_missing_column(valid_stars):

    stars = valid_stars.drop(columns=["ra"])

    with pytest.raises(ScientificValidationError):

        validate_region(stars, 10, 2, 100)

from unittest.mock import patch

from src.catalogs import gaia

def test_invalid_download_not_saved(
    monkeypatch,
    tmp_path,
    valid_stars
):

    monkeypatch.setattr(
        gaia, "CACHE_DIR", tmp_path
    )

    monkeypatch.setattr(
        gaia, "check_storage",
        lambda *args, **kwargs: None
    )

    valid_stars["parallax"] = -5.0

    with patch.object(
        gaia,
        "execute_query",
        return_value=valid_stars
    ):

        with patch.object(
            gaia,
            "save_cache"
        ) as mock_save:

            with pytest.raises(
                ScientificValidationError
            ):

                gaia.fetch_region(
                    pixel=10,
                    level=2,
                    radius_pc=100,
                    limit=10000
                )

            mock_save.assert_not_called()


def test_invalid_cache_redownloaded(
    monkeypatch,
    tmp_path,
    valid_stars
):

    monkeypatch.setattr(
        gaia, "CACHE_DIR", tmp_path
    )

    monkeypatch.setattr(
        gaia, "check_storage",
        lambda *args, **kwargs: None
    )

    invalid = valid_stars.copy()
    invalid["dec"] = 100.0

    with patch.object(
        gaia,
        "load_cache",
        return_value=invalid
    ):

        with patch.object(
            gaia,
            "execute_query",
            return_value=valid_stars
        ) as mock_query:

            with patch.object(
                gaia,
                "save_cache"
            ) as mock_save:

                result, downloaded, cached = (
                    gaia.fetch_region(
                        pixel=10,
                        level=2,
                        radius_pc=100,
                        limit=10000
                    )
                )

    assert downloaded == 1
    assert cached == 0

    mock_query.assert_called_once()
    mock_save.assert_called_once()

    pd.testing.assert_frame_equal(
        result,
        valid_stars
    )

def test_unexpected_column(valid_stars):

    valid_stars["unexpected"] = 1.0

    with pytest.raises(ScientificValidationError):

        validate_region(valid_stars, 10, 2, 100)


def test_duplicate_column(valid_stars):

    stars = pd.concat(
        [valid_stars, valid_stars[["ra"]]],
        axis=1
    )

    with pytest.raises(ScientificValidationError):

        validate_region(stars, 10, 2, 100)


def test_empty_float_source_id(valid_stars):

    stars = valid_stars.iloc[:0].copy()

    stars["source_id"] = (
        stars["source_id"].astype(float)
    )

    with pytest.raises(ScientificValidationError):

        validate_region(stars, 10, 2, 100)


@pytest.mark.parametrize(
    "value",
    ["20.0", True, 20 + 1j]
)
def test_invalid_scientific_dtype(
    valid_stars,
    value
):

    valid_stars["parallax"] = [value]

    with pytest.raises(ScientificValidationError):

        validate_region(valid_stars, 10, 2, 100)


def test_reordered_columns(valid_stars):

    stars = valid_stars[
        list(reversed(valid_stars.columns))
    ]

    validate_region(stars, 10, 2, 100)


def test_invalid_schema_not_saved(
    monkeypatch,
    tmp_path,
    valid_stars
):

    monkeypatch.setattr(
        gaia, "CACHE_DIR", tmp_path
    )

    monkeypatch.setattr(
        gaia, "check_storage",
        lambda *args, **kwargs: None
    )

    valid_stars["unexpected"] = 1.0

    with patch.object(
        gaia,
        "execute_query",
        return_value=valid_stars
    ):

        with patch.object(
            gaia,
            "save_cache"
        ) as mock_save:

            with pytest.raises(
                ScientificValidationError
            ):

                gaia.fetch_region(
                    pixel=10,
                    level=2,
                    radius_pc=100,
                    limit=10000
                )

            mock_save.assert_not_called()

    assert not list(tmp_path.rglob("*.parquet"))
