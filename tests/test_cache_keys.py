import pytest

from src.storage.cache_keys import radius_key


@pytest.mark.parametrize(
    "radius,expected",
    [
        (100, "100"),
        (100.0, "100"),
        (50, "50"),
        (10.5, "10.5"),
        (100.00001, "100.00001"),
        (100.00002, "100.00002"),
    ]
)
def test_radius_key(radius, expected):
    assert radius_key(radius) == expected


def test_distinct_radius_keys():
    radii = [
        100,
        100.00001,
        100.00002,
        99.99999,
    ]

    keys = [radius_key(radius) for radius in radii]

    assert len(set(keys)) == len(radii)


@pytest.mark.parametrize(
    "radius",
    [
        0,
        -100,
        float("nan"),
        float("inf"),
        float("-inf"),
        True,
        "100",
    ]
)
def test_invalid_radius(radius):
    with pytest.raises(ValueError):
        radius_key(radius)


def test_existing_catalogue_compatibility():
    assert (
        f"gaia_dr3_full_sky_{radius_key(100)}pc.parquet"
        == "gaia_dr3_full_sky_100pc.parquet"
    )


def test_existing_cache_compatibility():
    assert (
        f"radius_{radius_key(100)}_snr10_limit_10000"
        == "radius_100_snr10_limit_10000"
    )