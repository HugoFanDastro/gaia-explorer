
from unittest.mock import Mock

import pytest

from src.catalogs.simbad import (
    extract_gaia_ids,
    SimbadResolver,
    SimbadUnavailableError
)


def test_extract_ids():

    result = extract_gaia_ids([
        "HD 123",
        "Gaia DR2 456",
        "Gaia DR3 1234567890123456789"
    ])

    assert result == ["1234567890123456789"]


def test_duplicate_ids():

    assert extract_gaia_ids([
        "Gaia DR3 123",
        "Gaia DR3 123"
    ]) == ["123"]


def test_multiple_ids():

    assert extract_gaia_ids([
        "Gaia DR3 456",
        "Gaia DR3 123"
    ]) == ["123", "456"]


def test_invalid_ids():

    assert extract_gaia_ids([
        "Gaia DR3 -123",
        "Gaia DR3 abc",
        "Gaia DR3 0",
        "Gaia DR3 9999999999999999999"
    ]) == []


@pytest.mark.parametrize(
    "rows, expected",
    [
        (
            [{"id": "Gaia DR3 123"}],
            "resolved"
        ),
        (
            [{"id": "HD 123"}],
            "no_gaia_dr3"
        ),
        (
            [
                {"id": "Gaia DR3 123"},
                {"id": "Gaia DR3 456"}
            ],
            "ambiguous"
        ),
        (
            [],
            "not_found"
        )
    ]
)
def test_resolver_status(
    monkeypatch,
    rows,
    expected
):

    simbad = Mock()

    simbad.query_objectids.return_value = rows

    monkeypatch.setattr(
        "src.catalogs.simbad.Simbad",
        lambda: simbad
    )

    result = SimbadResolver().resolve("Test")

    assert result["status"] == expected
    assert result["provider"] == "SIMBAD"
    assert result["gaia_release"] == "DR3"


def test_server_failover(monkeypatch):

    first = Mock()
    second = Mock()

    first.query_objectids.side_effect = (
        RuntimeError("Unavailable")
    )

    second.query_objectids.return_value = [
        {"id": "Gaia DR3 123"}
    ]

    instances = iter([first, second])

    monkeypatch.setattr(
        "src.catalogs.simbad.Simbad",
        lambda: next(instances)
    )

    resolver = SimbadResolver(
        servers=("first", "second")
    )

    result = resolver.resolve("Test")

    assert result["server"] == "second"
    assert result["gaia_ids"] == ["123"]


def test_all_servers_unavailable(monkeypatch):

    simbad = Mock()

    simbad.query_objectids.side_effect = (
        RuntimeError("Unavailable")
    )

    monkeypatch.setattr(
        "src.catalogs.simbad.Simbad",
        lambda: simbad
    )

    with pytest.raises(SimbadUnavailableError):

        SimbadResolver().resolve("Test")

def test_reject_other_gaia_releases():

    assert extract_gaia_ids([
        "Gaia DR1 111",
        "Gaia DR2 222",
        "Gaia EDR3 333",
        "Gaia DR4 444",
        "Gaia DR3 555"
    ]) == ["555"]


def test_simulated_dr4_resolution(monkeypatch):

    monkeypatch.setattr(
        "src.catalogs.simbad.GAIA_RELEASE",
        "DR4"
    )

    simbad = Mock()

    simbad.query_objectids.return_value = [
        {"id": "Gaia DR3 123"},
        {"id": "Gaia DR4 456"}
    ]

    monkeypatch.setattr(
        "src.catalogs.simbad.Simbad",
        lambda: simbad
    )

    result = SimbadResolver().resolve("Test")

    assert result["status"] == "resolved"
    assert result["gaia_ids"] == ["456"]
    assert result["gaia_release"] == "DR4"
    assert result["provider"] == "SIMBAD"
