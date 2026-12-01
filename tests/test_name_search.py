
from unittest.mock import Mock

import pandas as pd
import pytest

from src.science.search import SourceSearch

from src.science.name_search import (
    AstronomicalNameSearch
)


@pytest.fixture
def engine():

    stars = pd.DataFrame({
        "source_id": [123, 456]
    })

    resolver = Mock()

    cache = Mock()

    cache.get.return_value = None

    return AstronomicalNameSearch(
        SourceSearch(stars),
        resolver,
        cache
    )


def test_found(engine):

    engine.resolver.resolve.return_value = {
        "status": "resolved",
        "gaia_ids": ["123"]
    }

    result = engine.search("Test")

    assert result["status"] == "found"
    assert result["index"] == 0
    assert not result["from_cache"]

    engine.cache.put.assert_called_once()


def test_not_in_catalogue(engine):

    engine.resolver.resolve.return_value = {
        "status": "resolved",
        "gaia_ids": ["999"]
    }

    result = engine.search("Test")

    assert result["status"] == (
        "not_in_local_catalogue"
    )

    assert result["index"] is None


def test_cached_source(engine):

    engine.cache.get.return_value = {
        "status": "resolved",
        "gaia_ids": ["456"]
    }

    result = engine.search("Test")

    assert result["index"] == 1
    assert result["from_cache"]

    engine.resolver.resolve.assert_not_called()


def test_offline_cached(engine):

    engine.cache.get.return_value = {
        "status": "resolved",
        "gaia_ids": ["123"]
    }

    result = engine.search(
        "Test",
        offline=True
    )

    assert result["status"] == "found"

    engine.resolver.resolve.assert_not_called()


def test_offline_unknown(engine):

    result = engine.search(
        "Test",
        offline=True
    )

    assert result["status"] == (
        "offline_unavailable"
    )

    engine.resolver.resolve.assert_not_called()


@pytest.mark.parametrize(
    "status",
    [
        "not_found",
        "no_gaia_dr3",
        "ambiguous"
    ]
)
def test_unresolved_source(engine, status):

    engine.resolver.resolve.return_value = {
        "status": status,
        "gaia_ids": []
    }

    result = engine.search("Test")

    assert result["status"] == status
    assert result["index"] is None

    engine.cache.put.assert_not_called()


def test_empty_query(engine):

    with pytest.raises(ValueError):

        engine.search(" ")
