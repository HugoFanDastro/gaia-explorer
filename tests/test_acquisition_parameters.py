from unittest.mock import patch

import pytest

from src.catalogs import gaia


@pytest.mark.parametrize(
    "parameter,value",
    [
        ("level", -1),
        ("level", gaia.MAX_HEALPIX_LEVEL + 1),
        ("level", 2.5),
        ("level", True),
        ("pixel", -1),
        ("pixel", 192),
        ("pixel", 1.5),
        ("pixel", True),
        ("limit", 0),
        ("limit", -1),
        ("limit", 10.5),
        ("limit", True),
        ("radius_pc", 0),
        ("radius_pc", -100),
        ("radius_pc", float("nan")),
        ("radius_pc", float("inf")),
        ("radius_pc", float("-inf")),
        ("radius_pc", "100"),
        ("radius_pc", True),
        ("timeout_depth", -1),
        ("timeout_depth", 1.5),
        ("timeout_depth", True),
    ]
)
def test_invalid_acquisition_parameters(
    parameter,
    value
):
    parameters = {
        "pixel": 0,
        "level": 2,
        "radius_pc": 100,
        "limit": 10000,
        "timeout_depth": 0,
    }

    parameters[parameter] = value

    with (
        patch.object(gaia, "load_cache") as load,
        patch.object(gaia, "execute_query") as query
    ):
        with pytest.raises(ValueError):
            gaia.fetch_region(**parameters)

        load.assert_not_called()
        query.assert_not_called()