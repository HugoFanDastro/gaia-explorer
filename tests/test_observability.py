"""Tests hors ligne de l'infrastructure d'observabilite (OBS01).

Aucun acces reseau, aucune ecriture hors de ``tmp_path``.
"""

import json
from pathlib import Path

import pandas as pd
import pytest

from config.settings import DATA_DIR
from src.observability import benchmarks, journal, layout, stats


def test_journal_writes_versioned_json_lines(tmp_path):

    path = tmp_path / "session.jsonl"
    recorder = journal.AcquisitionJournal(path, meta={"release": "TEST"})

    recorder.record("region_start", region="L2P0", level=2, pixel=0)
    recorder.close(final_status="ok", sources=3)

    lines = path.read_text(encoding="utf-8").strip().splitlines()
    events = [json.loads(line) for line in lines]

    assert events[0]["event"] == "session_start"
    assert events[0]["v"] == journal.VERSION
    assert events[0]["schema"] == journal.SCHEMA
    assert events[-1]["event"] == "session_end"
    assert events[-1]["final_status"] == "ok"

    for index, event in enumerate(events, start=1):
        assert event["seq"] == index
        assert event["session"] == recorder.session_id
        assert event["utc"].endswith("Z")
        assert event["elapsed_s"] >= 0


def test_journal_persists_before_close(tmp_path):

    path = tmp_path / "session.jsonl"
    recorder = journal.AcquisitionJournal(path)

    recorder.record("region_start", region="L2P1")

    # Lecture pendant que la session est ouverte : l'evenement est deja sur
    # disque, une coupure brutale ne le perd pas.
    content = path.read_text(encoding="utf-8")

    assert "region_start" in content

    recorder.close()


def test_journal_redacts_paths_and_user(tmp_path, monkeypatch):

    monkeypatch.setenv("USERNAME", "hugom")

    path = tmp_path / "session.jsonl"
    recorder = journal.AcquisitionJournal(path)

    recorder.record(
        "cache_lookup",
        path=str(DATA_DIR / "raw" / "catalogue.parquet"),
        other="C:\\Users\\hugom\\Desktop\\secret.txt"
    )
    recorder.close()

    text = path.read_text(encoding="utf-8")

    assert "hugom" not in text
    assert "Users" not in text.replace("\\", "/")
    assert "<data>" in text or "<path>" in text


def test_journal_attaches_region_scope(tmp_path):

    path = tmp_path / "session.jsonl"
    recorder = journal.AcquisitionJournal(path)

    with journal.region_scope("L3P7"):
        recorder.record("validation", ok=True)

    recorder.close()

    events = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").strip().splitlines()
    ]

    assert events[1]["region"] == "L3P7"


def test_journal_write_failure_never_raises(tmp_path):

    path = tmp_path / "absent" / "session.jsonl"
    recorder = journal.AcquisitionJournal(path)

    recorder._handle.close()  # simule un disque devenu indisponible

    recorder.record("region_start", region="L2P0")

    assert recorder.write_errors >= 1
    assert recorder.active


def test_null_journal_is_inert():

    recorder = journal.NULL_JOURNAL

    assert recorder.active is False
    assert recorder.record("anything", value=1) is None
    assert recorder.close() is None
    assert recorder.new_id()


def test_open_journal_disabled_for_unknown_release():

    class WithoutDataDir:
        name = "GHOST"

    assert journal.open_journal(WithoutDataDir()) is journal.NULL_JOURNAL


def test_truncated_journal_line_is_ignored(tmp_path):

    path = tmp_path / "session.jsonl"
    path.write_text(
        '{"event": "region_start", "seq": 1}\n{"event": "region_e',
        encoding="utf-8"
    )

    frame = stats.read_journal_file(path)

    assert len(frame) == 1


def test_journal_statistics_without_history():

    result = stats.journal_statistics(pd.DataFrame())

    assert result["available"] is False
    assert result["source"] == "unavailable"
    assert "reason" in result


def test_statistics_distributions_are_exact():

    values = [10, 20, 30, 40]

    summary = stats.describe(values)

    assert summary["count"] == 4
    assert summary["min"] == 10
    assert summary["max"] == 40
    assert summary["mean"] == 25
    assert summary["p50"] == stats.percentile(values, 0.50)


def test_percentile_uses_rank_rule():

    assert stats.percentile([1, 2, 3, 4], 0.5) == 2
    assert stats.percentile([1, 2, 3, 4], 0.95) == 4
    assert stats.percentile([], 0.5) is None


def test_benchmark_record_requires_method_and_unit(tmp_path):

    with pytest.raises(ValueError):
        benchmarks.record_benchmark(
            "demo",
            {"fps": {"value": 60.0, "unit": "Hz"}},
            data_dir=tmp_path
        )

    with pytest.raises(ValueError):
        benchmarks.record_benchmark(
            "demo",
            {"fps": {"value": 60.0, "unit": "Hz", "method": "guess"}},
            data_dir=tmp_path
        )


def test_benchmark_store_keeps_protocol_and_environment(tmp_path):

    path = benchmarks.record_benchmark(
        "acquisition",
        {
            "duration_s": {"value": 4.27, "unit": "s", "method": "monotonic"},
            "rows": {"value": 1864797, "unit": "sources", "method": "count"}
        },
        protocol={"name": "cache-only rebuild", "repetitions": 1},
        dataset={"release": "DR4", "rows": 1864797},
        data_dir=tmp_path
    )

    assert path.is_file()

    records = benchmarks.read_benchmarks("acquisition", data_dir=tmp_path)

    assert len(records) == 1
    assert records[0]["protocol"]["name"] == "cache-only rebuild"
    assert records[0]["measurements"]["duration_s"]["method"] == "monotonic"
    assert len(records[0]["environment"]["machine_id"]) == 12
    assert "git_commit" in records[0]["environment"]


def test_benchmark_methods_distinguish_fps_sources():

    assert benchmarks.METHODS["fps_raf"] != benchmarks.METHODS["fps_presented"]
    assert "presentees" in benchmarks.METHODS["fps_presented"]
    assert "GPU" in benchmarks.METHODS["gpu_time"]


def test_layout_only_creates_missing_directories(tmp_path):

    first = layout.ensure_layout(tmp_path)
    second = layout.ensure_layout(tmp_path)

    assert len(first["created"]) == len(layout.SPACES)
    assert second["created"] == []

    for name in layout.SPACES:
        assert (tmp_path / name).is_dir()


def test_layout_capacity_and_backup_report(tmp_path):

    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "a.parquet").write_bytes(b"0123456789")
    (tmp_path / "cache").mkdir()

    capacity = layout.capacity_report(tmp_path)
    backup = layout.backup_estimate(tmp_path)

    assert capacity["data_bytes"] == 10
    assert capacity["saturated"] is False
    assert backup["irreplaceable_bytes"] >= 10
    assert backup["total_bytes"] >= backup["irreplaceable_bytes"]


def test_layout_release_report_separates_raw_and_cache(tmp_path):

    class Release:
        name = "DRX"
        raw_dir = tmp_path / "raw"
        cache_dir = tmp_path / "cache"

    Release.raw_dir.mkdir()
    Release.cache_dir.mkdir()
    (Release.raw_dir / "catalogue.parquet").write_bytes(b"x" * 5)
    (Release.cache_dir / "region.parquet").write_bytes(b"y" * 7)

    report = layout.release_report(Release)

    assert report["raw"]["bytes"] == 5
    assert report["cache"]["bytes"] == 7
    assert report["total_bytes"] == 12


def test_backup_plan_reports_full_volume_and_no_incremental_baseline(tmp_path):

    project = tmp_path / "project"
    data = tmp_path / "data"

    project.mkdir()
    data.mkdir()
    (data / "raw").mkdir()
    (data / "raw" / "catalogue.parquet").write_bytes(b"x" * 100)
    (data / "cache").mkdir()
    (data / "cache" / "region.parquet").write_bytes(b"y" * 40)

    plan = layout.backup_plan(project_dir=project, data_dir=data)

    assert plan["data"]["bytes"] == 140
    assert plan["full_bytes"] >= 140
    assert plan["incremental"]["available"] is False
    assert "reference" in plan["incremental"]["reason"]
    assert plan["verification_read_bytes"] == plan["full_bytes"]


def test_backup_estimate_separates_regenerable_data(tmp_path):

    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "catalogue.parquet").write_bytes(b"x" * 10)
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "region.parquet").write_bytes(b"y" * 30)

    estimate = layout.backup_estimate(tmp_path)

    assert estimate["irreplaceable_bytes"] == 10
    assert estimate["regenerable_bytes"] == 30
    assert "reproductibles" in estimate["note"]
