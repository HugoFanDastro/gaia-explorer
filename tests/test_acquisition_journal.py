"""Journalisation des acquisitions, testee avec des donnees synthetiques.

Aucun acces reseau : les reponses TAP sont mockees. Les fichiers vivent dans
``tmp_path``, jamais dans le repertoire de donnees du poste.
"""

import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pandas as pd
import pytest
import requests
from urllib3.exceptions import ReadTimeoutError as Urllib3ReadTimeoutError

from src.catalogs import gaia
from src.observability import journal as journal_module
from src.storage import cache as cache_module


@pytest.fixture(autouse=True)
def enable_journal(monkeypatch):
    """Ces tests ont besoin de la journalisation, coupee ailleurs."""

    monkeypatch.setenv("GAIA_JOURNAL", "1")


def make_release(tmp_path, name="DRT"):

    data_dir = tmp_path / "data"

    return SimpleNamespace(
        name=name,
        source_table="test.gaia_source",
        tap_url="https://example.invalid/tap",
        catalogue_prefix="gaia_test",
        data_dir=data_dir,
        cache_dir=data_dir / "cache",
        raw_dir=data_dir / "raw",
        columns=gaia.COLUMNS,
        schema_tag=None,
        reference_epoch=2016.0
    )


def prepare(monkeypatch, tmp_path, pixels=4, level=2):

    release = make_release(tmp_path)

    monkeypatch.setattr(gaia, "HEALPIX_LEVEL", level)
    monkeypatch.setattr(gaia, "TEST_PIXELS", pixels)
    monkeypatch.setattr(gaia, "check_storage", lambda *args, **kwargs: None)
    monkeypatch.setattr(gaia, "get_storage_size", lambda: 0)
    monkeypatch.setattr(cache_module, "check_storage", lambda *args, **kwargs: None)

    return release


def make_stars(pixel, level, count=2):

    factor = 2 ** (59 - 2 * level)

    data = {column: [1.0] * count for column in gaia.COLUMNS}

    data["source_id"] = [pixel * factor + index for index in range(count)]
    data["ra"] = [10.0 * index for index in range(count)]
    data["dec"] = [0.0] * count
    data["parallax"] = [20.0] * count
    data["parallax_error"] = [1.0] * count

    return pd.DataFrame(data)


def journal_files(release):
    return sorted((release.data_dir / "logs").rglob("*.jsonl"))


def read_events(release):

    files = journal_files(release)

    assert files, "aucun journal ecrit"

    events = []

    for path in files:

        events.extend(
            json.loads(line)
            for line in path.read_text(encoding="utf-8").strip().splitlines()
        )

    return events


def test_nominal_acquisition_is_journalised(monkeypatch, tmp_path):

    release = prepare(monkeypatch, tmp_path)

    tables = [make_stars(pixel, 2) for pixel in (0, 48, 96, 144)]

    with patch.object(gaia, "execute_query", side_effect=tables):

        result = gaia.fetch_nearby_stars(
            limit=10000, radius_pc=100, full_sky=False, release=release
        )

    assert len(result) == 8

    events = read_events(release)
    names = [event["event"] for event in events]

    assert names[0] == "session_start"
    assert names[-1] == "session_end"
    assert events[0]["release"] == release.name
    assert events[0]["parameters"]["radius_pc"] == 100
    assert events[-1]["final_status"] == "ok"
    assert events[-1]["sources"] == 8

    writes = [event for event in events if event["event"] == "write"]

    assert len(writes) == 4
    assert all(len(event["sha256"]) == 64 for event in writes)
    assert all(event["bytes"] > 0 for event in writes)

    ends = [event for event in events if event["event"] == "region_end"]

    assert {event["status"] for event in ends} == {"downloaded"}
    assert all(event["duration_s"] >= 0 for event in ends)

    validations = [event for event in events if event["event"] == "validation"]

    assert len(validations) == 4
    assert all(event["ok"] is True for event in validations)


def test_cache_reuse_is_journalised(monkeypatch, tmp_path):

    release = prepare(monkeypatch, tmp_path)

    tables = [make_stars(pixel, 2) for pixel in (0, 48, 96, 144)]

    with patch.object(gaia, "execute_query", side_effect=tables):
        gaia.fetch_nearby_stars(
            limit=10000, radius_pc=100, full_sky=False, release=release
        )

    with patch.object(gaia, "execute_query") as query:

        gaia.fetch_nearby_stars(
            limit=10000, radius_pc=100, full_sky=False, release=release
        )

        query.assert_not_called()

    events = read_events(release)
    cache_ends = [
        event for event in events
        if event["event"] == "region_end" and event["status"] == "cache"
    ]

    assert len(cache_ends) == 4
    assert all(event["cache_used"] is True for event in cache_ends)


def test_interrupted_acquisition_keeps_its_journal(monkeypatch, tmp_path):

    release = prepare(monkeypatch, tmp_path)

    tables = [make_stars(0, 2), KeyboardInterrupt()]

    with patch.object(gaia, "execute_query", side_effect=tables):

        with pytest.raises(KeyboardInterrupt):

            gaia.fetch_nearby_stars(
                limit=10000, radius_pc=100, full_sky=False, release=release
            )

    events = read_events(release)

    assert events[-1]["event"] == "session_end"
    assert events[-1]["final_status"] == "failed"
    assert events[-1]["error"]["type"] == "KeyboardInterrupt"

    writes = [event for event in events if event["event"] == "write"]

    assert len(writes) == 1
    assert len(list((release.data_dir / "cache").rglob("*.parquet"))) == 1


def test_overflow_subdivision_is_journalised(monkeypatch, tmp_path):

    release = prepare(monkeypatch, tmp_path, pixels=1)

    tables = [
        gaia.RegionOverflowError("limite"),
        make_stars(0, 3),
        make_stars(1, 3),
        make_stars(2, 3),
        make_stars(3, 3)
    ]

    with patch.object(gaia, "execute_query", side_effect=tables):

        gaia.fetch_nearby_stars(
            limit=10000, radius_pc=100, full_sky=False, release=release
        )

    events = read_events(release)
    subdivisions = [event for event in events if event["event"] == "subdivision"]

    assert len(subdivisions) == 1
    assert subdivisions[0]["reason"] == "overflow"
    assert subdivisions[0]["marker_present"] is True
    assert subdivisions[0]["level"] == 2
    assert subdivisions[0]["pixel"] == 0

    statuses = [
        event["status"]
        for event in events
        if event["event"] == "region_end"
    ]

    assert "subdivided" in statuses


def test_timeout_subdivision_is_journalised_without_marker(monkeypatch, tmp_path):

    release = prepare(monkeypatch, tmp_path, pixels=1)

    tables = [
        gaia.RegionTimeoutError("lente"),
        make_stars(0, 3),
        make_stars(1, 3),
        make_stars(2, 3),
        make_stars(3, 3)
    ]

    with patch.object(gaia, "execute_query", side_effect=tables):

        gaia.fetch_nearby_stars(
            limit=10000, radius_pc=100, full_sky=False, release=release
        )

    subdivisions = [
        event for event in read_events(release)
        if event["event"] == "subdivision"
    ]

    assert subdivisions[0]["reason"] == "timeout"
    assert subdivisions[0]["marker_present"] is False


def test_request_attempts_and_retry_are_recorded(tmp_path):

    recorder = journal_module.AcquisitionJournal(tmp_path / "requests.jsonl")
    token = gaia.ACTIVE_JOURNAL.set(recorder)

    timed_out = Mock()
    timed_out.status_code = 200
    timed_out.iter_content.side_effect = [
        requests.exceptions.ConnectionError(
            Urllib3ReadTimeoutError(None, "/sync", "timeout simule")
        )
    ]

    success = Mock()
    success.status_code = 200
    success.iter_content.return_value = [b"data"]

    try:

        with patch.object(gaia.requests, "post", side_effect=[timed_out, success]):
            with patch.object(
                gaia, "parse_tap_response", return_value=make_stars(0, 2)
            ):
                with patch.object(gaia, "sleep"):
                    gaia.execute_query("SELECT TOP 1 source_id")

    finally:

        gaia.ACTIVE_JOURNAL.reset(token)
        recorder.close()

    events = [
        json.loads(line)
        for line in (tmp_path / "requests.jsonl")
        .read_text(encoding="utf-8").strip().splitlines()
    ]

    starts = [event for event in events if event["event"] == "request_start"]
    ends = [event for event in events if event["event"] == "request_end"]
    retries = [event for event in events if event["event"] == "retry"]

    assert len(starts) == 2
    assert [event["outcome"] for event in ends] == ["timeout", "ok"]
    assert len(retries) == 1
    assert retries[0]["reason"] == "timeout"
    assert ends[1]["bytes_transferred"] == 4
    assert ends[1]["rows"] == 2
    assert ends[1]["http_status"] == 200
    assert ends[1]["network_s"] >= 0
    assert ends[1]["decode_s"] >= 0


def test_write_failure_is_journalised(monkeypatch, tmp_path):

    release = prepare(monkeypatch, tmp_path, pixels=1)

    with patch.object(gaia, "execute_query", return_value=make_stars(0, 2)):
        with patch.object(gaia, "save_cache", side_effect=OSError("disque plein")):

            with pytest.raises(OSError):

                gaia.fetch_nearby_stars(
                    limit=10000, radius_pc=100, full_sky=False, release=release
                )

    events = read_events(release)

    assert events[-1]["event"] == "session_end"
    assert events[-1]["final_status"] == "failed"
    assert events[-1]["error"]["type"] == "OSError"


def test_journal_never_contains_personal_paths(monkeypatch, tmp_path):

    release = prepare(monkeypatch, tmp_path)

    tables = [make_stars(pixel, 2) for pixel in (0, 48, 96, 144)]

    with patch.object(gaia, "execute_query", side_effect=tables):
        gaia.fetch_nearby_stars(
            limit=10000, radius_pc=100, full_sky=False, release=release
        )

    text = journal_files(release)[0].read_text(encoding="utf-8")

    assert "C:\\\\" not in text
    assert "C:/" not in text
    assert "Users" not in text
    assert "OneDrive" not in text
    assert "cache/gaia_test" in text


def test_implicit_release_is_journalised_by_default(monkeypatch, tmp_path):

    release = prepare(monkeypatch, tmp_path)

    monkeypatch.setattr(gaia, "CACHE_DIR", release.cache_dir)
    monkeypatch.setattr(
        journal_module, "_default_release", lambda: release
    )

    tables = [make_stars(pixel, 2) for pixel in (0, 48, 96, 144)]

    with patch.object(gaia, "execute_query", side_effect=tables):
        gaia.fetch_nearby_stars(limit=10000, radius_pc=100, full_sky=False)

    events = read_events(release)

    assert events[0]["event"] == "session_start"
    assert events[0]["release"] == release.name
    assert events[-1]["event"] == "session_end"


def test_environment_disables_journal_even_with_release(monkeypatch, tmp_path):

    monkeypatch.setenv("GAIA_JOURNAL", "0")

    release = prepare(monkeypatch, tmp_path)

    tables = [make_stars(pixel, 2) for pixel in (0, 48, 96, 144)]

    with patch.object(gaia, "execute_query", side_effect=tables):
        gaia.fetch_nearby_stars(
            limit=10000, radius_pc=100, full_sky=False, release=release
        )

    assert journal_files(release) == []
