
import pandas as pd
import pytest

from src.science.search import SourceSearch


@pytest.fixture
def search():

    stars = pd.DataFrame({
        "source_id": [
            773697268423494912,
            1234567890123456789,
            1234567890123456790
        ]
    })

    return SourceSearch(stars)


def test_exact_id(search):

    assert search.search(
        "773697268423494912"
    ) == 0


def test_prefixed_id(search):

    assert search.search(
        "Gaia DR3 773697268423494912"
    ) == 0


def test_adjacent_large_ids(search):

    assert search.search(
        "1234567890123456789"
    ) == 1

    assert search.search(
        "1234567890123456790"
    ) == 2


def test_unknown_source(search):

    assert search.search("999") is None


def test_invalid_query(search):

    assert search.search("Proxima") is None
    assert search.search("-123") is None
    assert search.search("12.34") is None
    assert search.search("") is None


def test_whitespace(search):

    assert search.search(
        "  773697268423494912  "
    ) == 0


def test_case_insensitive_prefix(search):

    assert search.search(
        "gaia dr3 773697268423494912"
    ) == 0


def test_duplicate_ids():

    stars = pd.DataFrame({
        "source_id": [123, 123]
    })

    with pytest.raises(ValueError):
        SourceSearch(stars)


def test_empty_catalogue():

    stars = pd.DataFrame({
        "source_id": []
    })

    search = SourceSearch(stars)

    assert search.search("123") is None


def test_oversized_id(search):

    assert search.search("9" * 100) is None
