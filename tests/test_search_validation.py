from unittest.mock import Mock

import pytest

from config.settings import GAIA_RELEASE

from src.science.search_validation import (
    validate_search_text,
    MAX_SEARCH_LENGTH,
    MAX_GAIA_SOURCE_ID
)

from src.science.search import SourceSearch
from src.science.name_search import AstronomicalNameSearch
from src.catalogs.simbad import SimbadResolver


# ==================================================
# Validation des limites de longueur
# ==================================================

@pytest.mark.parametrize("length", [1, 119, 120])
def test_valid_search_length(length):

    query = "a" * length

    assert validate_search_text(query) == query


@pytest.mark.parametrize("length", [121, 256, 4096])
def test_invalid_search_length(length):

    with pytest.raises(ValueError):

        validate_search_text("a" * length)


def test_search_length_before_strip():

    query = " " + "a" * MAX_SEARCH_LENGTH

    with pytest.raises(ValueError):

        validate_search_text(query)


# ==================================================
# Compatibilite astronomique et Unicode
# ==================================================

@pytest.mark.parametrize("query", [
    "Proxima Centauri",
    "Barnard's Star",
    "Étoile de Barnard",
    "α Centauri",
    "β Pictoris",
    "Épsilon Eridani",
    "Wolf 359",
    "🌟",
    "<b>GAIA</b>"
])
def test_valid_astronomical_text(query):

    assert validate_search_text(query) == query


def test_search_strip():

    assert validate_search_text(
        "  Proxima Centauri  "
    ) == "Proxima Centauri"


# ==================================================
# Entrees invalides
# ==================================================

INVALID_QUERIES = [
    "",
    "   ",
    "\t",
    "Gaia\tDR3",
    "Gaia\nDR3",
    "Gaia\rDR3",
    "Gaia\x00DR3",
    "Gaia\x1bDR3",
    "Gaia\x7fDR3",
    "Gaia\x85DR3",
    "Gaia\u2028DR3",
    "Gaia\u2029DR3",
    "Gaia\ud800DR3",
    "a" * 121,
    None,
    True,
    123,
    1.5,
    [],
    {}
]


@pytest.mark.parametrize("query", INVALID_QUERIES)
def test_invalid_search_text(query):

    with pytest.raises(ValueError):

        validate_search_text(query)


# ==================================================
# Recherche locale : identifiants Gaia
# ==================================================

def make_source_search():

    search = SourceSearch.__new__(SourceSearch)

    search.index_by_id = {
        1: 0,
        MAX_GAIA_SOURCE_ID: 1
    }

    return search


@pytest.mark.parametrize("query", [
    "1",
    1,
    "0001",
    f"Gaia {GAIA_RELEASE} 1",
    f"gaia {GAIA_RELEASE.lower()} 1"
])
def test_valid_gaia_id(query):

    search = make_source_search()

    assert search.search(query) == 0


def test_maximum_gaia_id():

    search = make_source_search()

    assert search.search(
        str(MAX_GAIA_SOURCE_ID)
    ) == 1


@pytest.mark.parametrize("query", [
    "0",
    "-1",
    str(MAX_GAIA_SOURCE_ID + 1),
    "9" * 100,
    "9" * 4096,
    "1.0",
    "1e3",
    "NaN",
    "Infinity",
    "١",
    "１",
    True,
    f"Gaia\t{GAIA_RELEASE} 1",
    f"Gaia\n{GAIA_RELEASE} 1",
    "1\x00"
])
def test_invalid_gaia_id(query):

    search = make_source_search()

    assert search.search(query) is None


# ==================================================
# Rejet avant consultation du cache ou du reseau
# ==================================================

@pytest.mark.parametrize("query", INVALID_QUERIES)
@pytest.mark.parametrize("offline", [True, False])
def test_invalid_name_never_accesses_services(
    query,
    offline
):

    source_search = Mock()
    resolver = Mock()
    cache = Mock()

    search = AstronomicalNameSearch(
        source_search=source_search,
        resolver=resolver,
        cache=cache
    )

    with pytest.raises(ValueError):

        search.search(query, offline=offline)

    assert cache.mock_calls == []
    assert resolver.mock_calls == []
    assert source_search.mock_calls == []


# ==================================================
# Rejet avant reservation d'un creneau SIMBAD
# ==================================================

@pytest.mark.parametrize("query", INVALID_QUERIES)
def test_invalid_simbad_query_never_acquires_slot(
    query,
    monkeypatch
):

    resolver = SimbadResolver()

    slots = Mock()
    remote_resolve = Mock()

    monkeypatch.setattr(
        resolver,
        "_slots",
        slots
    )

    monkeypatch.setattr(
        resolver,
        "_resolve",
        remote_resolve
    )

    with pytest.raises(ValueError):

        resolver.resolve(query)

    assert slots.mock_calls == []

    remote_resolve.assert_not_called()
