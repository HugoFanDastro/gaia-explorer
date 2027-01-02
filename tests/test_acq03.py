"""ACQ03 — requetes, lots, reprise, cardinalites et manifestes, sans reseau."""

from __future__ import annotations

from contextlib import nullcontext
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from src.catalogs import acq03 as core
from src.catalogs.acq03 import (
    A_COLUMNS,
    B_COLUMNS,
    B_SOURCE_COLUMNS,
    ACQ03Error,
    batch_name,
    build_query,
    coerce_a,
    coerce_b,
    merge_batches,
    parse_batch,
    payload_to_frame,
    plan_batches,
    read_batch,
    validate_manifest_file,
    write_batch,
    write_json,
    write_table
)

IDS = np.array(
    [5853498713190525696, 9007199254740993, 8114090870908672, 13, 2 ** 62 + 7],
    dtype="int64"
)


def payload_a(ids, **overrides):
    values = {
        "tentative_parallax_bias": [-0.03] * len(ids),
        "astrometric_n_obs_al": [486] * len(ids),
        "astrometric_n_obs_ac": [0] * len(ids),
        "astrometric_matched_transits": [55] * len(ids),
        "blended": [0] * len(ids),
        "unreliable_astrometry": [False] * len(ids)
    }
    values.update(overrides)
    names = list(A_COLUMNS)
    rows = []
    for index, identifier in enumerate(ids):
        row = [int(identifier)]
        for name in names[1:]:
            row.append(values[name][index])
        rows.append(row)
    return {"metadata": [{"name": name} for name in names], "data": rows}


def payload_b(ids, **overrides):
    names = list(B_SOURCE_COLUMNS)
    rows = []
    for index, identifier in enumerate(ids):
        base = {
            "source_id": int(identifier),
            "winning_source_id_astro": int(identifier) + 1,
            "se_source_id": int(identifier) + 1,
            "parent_source_id": int(identifier),
            "matched_to_parent": 0,
            "parent_env_flag": 1
        }
        for key, values in overrides.items():
            base[key] = values[index]
        rows.append([base[name] for name in names])
    return {"metadata": [{"name": name} for name in names], "data": rows}


def test_query_a_is_exact_and_uses_only_available_columns():
    query = build_query("a", IDS)
    assert "gaiadr4.gaia_source" in query
    assert "9007199254740993" in query
    assert "e+" not in query.lower()
    for name in ("tentative_parallax_bias", "astrometric_n_obs_al",
                 "astrometric_n_obs_ac", "astrometric_matched_transits",
                 "blended", "unreliable_astrometry"):
        assert name in query
    assert "duplicated_source" not in query
    assert "astrometric_n_bad_obs_al" not in query
    assert "matched_transits," not in query.replace("astrometric_matched_transits", "")


def test_query_b_uses_the_official_winning_identifier_join():
    query = build_query("b", np.array([8114090870908672, 13], dtype="int64"))
    assert "LEFT JOIN gaiadr4.gaia_source_environment AS se" in query
    assert "se.source_id = gs.winning_source_id_astro" in query
    assert "gs.source_id IN (13, 8114090870908672)" in query
    assert "solution_type" not in query


def test_query_refuses_float_identifiers_and_duplicates():
    with pytest.raises(ACQ03Error):
        build_query("a", np.array([1.0, 2.0]))
    with pytest.raises(ACQ03Error):
        build_query("a", np.array([5, 5], dtype="int64"))


def test_a_types_nulls_and_booleans_are_preserved():
    payload = payload_a(
        IDS[:2],
        tentative_parallax_bias=[None, 0.0],
        astrometric_n_obs_al=[486, None],
        unreliable_astrometry=[None, True],
        blended=[2, None]
    )
    frame = payload_to_frame(payload, "a")
    clean = coerce_a(frame)
    assert clean.loc[0, "source_id"] == int(IDS[0])
    assert clean["source_id"].dtype == np.dtype("int64")
    assert clean["tentative_parallax_bias"].dtype == np.dtype("float64")
    assert pd.isna(clean.loc[0, "tentative_parallax_bias"])
    assert clean.loc[1, "tentative_parallax_bias"] == 0.0
    assert pd.isna(clean.loc[1, "astrometric_n_obs_al"])
    assert pd.isna(clean.loc[0, "unreliable_astrometry"])
    assert bool(clean.loc[1, "unreliable_astrometry"]) is True
    assert int(clean.loc[0, "blended"]) == 2


def test_a_large_identifier_above_two_power_53_stays_exact():
    payload = payload_a([9007199254740993])
    clean, report = parse_batch(payload, [9007199254740993], "a")
    assert int(clean.loc[0, "source_id"]) == 9007199254740993
    assert report["returned"] == 1
    assert report["missing"] == 0


def test_a_float_source_id_is_refused():
    frame = pd.DataFrame({
        "source_id": [9007199254740993.0],
        "tentative_parallax_bias": [0.0],
        "astrometric_n_obs_al": [1],
        "astrometric_n_obs_ac": [0],
        "astrometric_matched_transits": [1],
        "blended": [0],
        "unreliable_astrometry": [False]
    })
    with pytest.raises(ACQ03Error, match="flottant"):
        coerce_a(frame)


def test_a_missing_column_is_refused():
    payload = payload_a(IDS[:1])
    payload["metadata"] = payload["metadata"][:-1]
    payload["data"] = [row[:-1] for row in payload["data"]]
    with pytest.raises(ACQ03Error, match="colonnes absentes"):
        payload_to_frame(payload, "a")


def test_non_json_payload_is_refused():
    with pytest.raises(ACQ03Error):
        payload_to_frame({"QUERY_STATUS": "ERROR"}, "a")


def test_missing_identifiers_are_counted_not_filled():
    raw = payload_to_frame(payload_a([IDS[0]]), "a")
    clean, report = parse_batch(raw, IDS[:2], "a")
    assert report["requested"] == 2
    assert report["missing"] == 1
    assert report["missing_ids"] == [int(IDS[1])]
    assert len(clean) == 1


def test_duplicate_identifiers_are_refused():
    payload = payload_a([IDS[0], IDS[0]])
    with pytest.raises(ACQ03Error, match="doublon"):
        parse_batch(payload, [IDS[0]], "a")


def test_unexpected_identifiers_are_refused():
    payload = payload_a([IDS[0], IDS[1]])
    with pytest.raises(ACQ03Error, match="non demandes"):
        parse_batch(payload, [IDS[0]], "a")


def test_b_join_is_one_row_per_local_id_and_keeps_unmatched_rows():
    ids = [9007199254740993, 8114090870908672]
    payload = payload_b(
        ids,
        se_source_id=[9007199254740994, None],
        parent_source_id=[9007199254740992, None],
        matched_to_parent=[2, None],
        parent_env_flag=[3, None]
    )
    clean, report = parse_batch(payload, ids, "b")
    assert clean["source_id"].tolist() == sorted(ids)
    assert clean["winning_source_id_astro"].tolist() == [
        8114090870908673, 9007199254740994
    ]
    assert report["se_matched"] == 1
    assert report["se_unmatched"] == 1
    assert pd.isna(clean.loc[0, "parent_source_id"])
    # A parent outside the requested batch is preserved unchanged.
    assert int(clean.loc[1, "parent_source_id"]) == 9007199254740992
    assert report["matched_to_parent"] == {"2": 1}
    assert report["parent_env_flag"] == {"3": 1}


def test_b_refuses_se_identifier_that_differs_from_winning_id():
    payload = payload_b(
        [9007199254740993], se_source_id=[8114090870908672]
    )
    with pytest.raises(ACQ03Error, match="winning_source_id_astro"):
        parse_batch(payload, [9007199254740993], "b")


def test_b_refuses_undocumented_status_codes():
    payload = payload_b([9007199254740993], matched_to_parent=[7])
    with pytest.raises(ACQ03Error, match="hors domaine"):
        parse_batch(payload, [9007199254740993], "b")
    payload = payload_b([9007199254740993], parent_env_flag=[9])
    with pytest.raises(ACQ03Error, match="hors domaine"):
        parse_batch(payload, [9007199254740993], "b")


def test_b_refuses_float_local_or_parent_identifier():
    payload = payload_b([9007199254740993], parent_source_id=[9007199254740992])
    frame = payload_to_frame(payload, "b")
    frame["parent_source_id"] = frame["parent_source_id"].astype(float)
    with pytest.raises(ACQ03Error, match="flottant"):
        coerce_b(frame)


def test_batch_round_trip_is_atomic_and_fixed_schema(tmp_path):
    ids = np.sort(IDS)
    payload = payload_a(np.sort(IDS))
    frame, _ = parse_batch(payload, ids, "a")
    path = tmp_path / batch_name(ids)
    record = write_batch(path, frame, "a")
    again = read_batch(path, "a")
    assert record["rows"] == len(ids)
    assert record["sha256"] == core.sha256_file(path)
    assert again["source_id"].tolist() == [int(value) for value in ids]
    assert pq.read_table(path).schema.equals(core.ARROW_SCHEMA_A, check_metadata=False)
    assert not list(tmp_path.glob("*.partial"))


def test_foreign_batch_schema_is_refused(tmp_path):
    path = tmp_path / "batch_bad.parquet"
    pd.DataFrame({"source_id": np.array([1], dtype="int64")}).to_parquet(path)
    with pytest.raises(ACQ03Error, match="schema"):
        read_batch(path, "a")


def test_merge_is_sorted_deterministic_and_refuses_duplicates(tmp_path):
    ids = np.sort(IDS)
    for batch in plan_batches(ids, 2):
        frame, _ = parse_batch(payload_a(np.sort(batch)), batch, "a")
        write_batch(tmp_path / batch_name(batch), frame, "a")
    frame, report = merge_batches(tmp_path, ids, "a")
    assert report["complete"] is True
    assert report["rows"] == len(ids)
    assert frame["source_id"].is_monotonic_increasing
    second, _ = merge_batches(tmp_path, ids, "a")
    assert frame.equals(second)

    other = tmp_path / "dup"
    other.mkdir()
    single, _ = parse_batch(payload_a([IDS[0]]), [IDS[0]], "a")
    write_batch(other / "batch_0000000000000000001.parquet", single, "a")
    write_batch(other / "batch_0000000000000000002.parquet", single, "a")
    with pytest.raises(ACQ03Error, match="doublon"):
        merge_batches(other, [IDS[0]], "a")


def test_merge_reports_incomplete_coverage(tmp_path):
    frame, _ = parse_batch(payload_a([IDS[0]]), [IDS[0]], "a")
    write_batch(tmp_path / batch_name([IDS[0]]), frame, "a")
    _, report = merge_batches(tmp_path, IDS[:2], "a")
    assert report["complete"] is False
    assert report["missing"] == 1


def test_tool_resumes_only_missing_batches(tmp_path, monkeypatch):
    from tools import acq03

    ids = np.sort(IDS)
    monkeypatch.setattr(acq03, "acquisition_lock", lambda: nullcontext())
    calls = {"count": 0}

    def failing(part, batch, **kwargs):
        calls["count"] += 1
        if calls["count"] == 2:
            raise ACQ03Error("coupure simulee")
        return payload_a(np.sort(batch)), {"seconds": 0.1, "bytes": 100, "attempts": 1}

    monkeypatch.setattr(acq03, "fetch_batch", failing)
    first = acq03.run_batches(
        "a", ids, tmp_path, batch_size=2, retries=1, verbose=False
    )
    assert first["batches_failed"] == 1
    assert len(core.existing_batches(tmp_path)) == 2
    assert "coupure simulee" in (tmp_path / "failures.jsonl").read_text(encoding="utf-8")

    used = []

    def working(part, batch, **kwargs):
        used.append(int(batch[0]))
        return payload_a(np.sort(batch)), {"seconds": 0.1, "bytes": 100, "attempts": 1}

    monkeypatch.setattr(acq03, "fetch_batch", working)
    second = acq03.run_batches(
        "a", ids, tmp_path, batch_size=2, retries=1, verbose=False
    )
    assert second["batches_failed"] == 0
    assert second["batches_resumed"] == 2
    assert len(used) == 1
    frame, coverage = merge_batches(tmp_path, ids, "a")
    assert coverage["complete"] is True
    assert frame["source_id"].tolist() == [int(value) for value in ids]


def test_tool_refuses_a_partial_response(tmp_path, monkeypatch):
    from tools import acq03

    ids = np.sort(IDS[:3])
    monkeypatch.setattr(acq03, "acquisition_lock", lambda: nullcontext())
    monkeypatch.setattr(
        acq03, "fetch_batch",
        lambda part, batch, **kwargs: (
            payload_a(np.sort(batch)[:1]),
            {"seconds": 0.1, "bytes": 10, "attempts": 1}
        )
    )
    result = acq03.run_batches(
        "a", ids, tmp_path, batch_size=3, retries=1, verbose=False
    )
    assert result["batches_failed"] == 1
    assert not list(core.existing_batches(tmp_path))


class FakeResponse:
    def __init__(self, status, body=b"{}", headers=None):
        self.status_code = status
        self.content = body
        self.headers = headers or {}
        self.text = body.decode("utf-8", errors="replace")

    def json(self):
        import json
        return json.loads(self.content.decode("utf-8"))


def test_fetch_batch_retries_503_and_honours_retry_after(monkeypatch):
    from tools import acq03

    sleeps = []
    monkeypatch.setattr(acq03.time, "sleep", lambda seconds: sleeps.append(seconds))
    responses = [
        FakeResponse(503, b"<html>busy</html>", {"Retry-After": "7"}),
        FakeResponse(503, b"<html>busy</html>", {}),
        FakeResponse(200, b'{"metadata": [], "data": []}')
    ]
    calls = {"n": 0}

    def fake_post(url, data=None, timeout=None):
        calls["n"] += 1
        return responses[calls["n"] - 1]

    monkeypatch.setattr(acq03.requests, "post", fake_post)
    payload, meta = acq03.fetch_batch(
        "a", IDS[:1], retries=4, backoff=5.0, max_backoff=120.0
    )
    assert payload == {"metadata": [], "data": []}
    assert meta["attempts"] == 3
    assert sleeps == [7.0, 10.0]


def test_fetch_batch_treats_400_as_permanent(monkeypatch):
    from tools import acq03

    calls = {"n": 0}

    def fake_post(url, data=None, timeout=None):
        calls["n"] += 1
        return FakeResponse(400, b"<VOTABLE>Cannot parse query</VOTABLE>")

    monkeypatch.setattr(acq03.requests, "post", fake_post)
    with pytest.raises(ACQ03Error, match="HTTP 400"):
        acq03.fetch_batch("a", IDS[:1], retries=4)
    assert calls["n"] == 1


def test_fetch_batch_retries_network_errors(monkeypatch):
    from tools import acq03

    sleeps = []
    monkeypatch.setattr(acq03.time, "sleep", lambda seconds: sleeps.append(seconds))
    import requests
    calls = {"n": 0}

    def fake_post(url, data=None, timeout=None):
        calls["n"] += 1
        if calls["n"] < 3:
            raise requests.Timeout("slow")
        return FakeResponse(200, b'{"metadata": [], "data": []}')

    monkeypatch.setattr(acq03.requests, "post", fake_post)
    _, meta = acq03.fetch_batch("a", IDS[:1], retries=3, backoff=5.0)
    assert meta["attempts"] == 3
    assert sleeps == [5.0, 10.0]


def test_manifest_validation_detects_tampering(tmp_path):
    ids = np.sort(IDS[:2])
    frame, _ = parse_batch(payload_a(ids), ids, "a")
    path = tmp_path / "merged.parquet"
    record = write_table(path, frame, "a")
    manifest = {"merged": record}
    assert validate_manifest_file(path, manifest, "a") == []
    path.write_bytes(path.read_bytes() + b"x")
    problems = validate_manifest_file(path, manifest, "a")
    assert any("taille" in item for item in problems)


def test_offline_validation_accepts_a_consistent_table(tmp_path):
    from tools import acq03

    ids = np.sort(IDS[:3])
    dest = tmp_path / "acq03a"
    dest.mkdir()
    frame, _ = parse_batch(payload_a(ids), ids, "a")
    write_batch(dest / batch_name(ids), frame, "a")
    record = write_table(dest / acq03.MERGED_NAMES["a"], frame, "a")
    write_json(
        dest / "acquisition.json",
        {"merged": record, "columns": A_COLUMNS}
    )
    report = acq03.validate_part("a", dest, ids)
    assert report["ok"] is True
    assert report["merged"]["rows"] == 3
    frame_x = frame.iloc[:1]
    write_table(dest / acq03.MERGED_NAMES["a"], frame_x, "a")
    report = acq03.validate_part("a", dest, ids)
    assert report["ok"] is False


def test_select_ids_is_deterministic_and_respects_quotas():
    from tools import acq03

    rng = np.random.default_rng(7)
    ids = np.array(sorted(rng.choice(
        np.arange(10, 1000, dtype="int64"), size=120, replace=False
    )), dtype="int64")
    ids[:2] = [9007199254740993, 2 ** 62 + 5]
    frame = pd.DataFrame({
        "source_id": ids,
        "population": ["C01"] * 10 + ["C02"] * 10 + ["control"] * 100,
        "origin": ["AGIS"] * 60 + ["SE"] * 60,
        "g_quintile": np.arange(120) % 5,
        "snr_class": ["10-20", "20-50", "50+"] * 40
    })
    fixed = [
        ("C01", frame["population"].eq("C01").to_numpy(), 5),
        ("C02", frame["population"].eq("C02").to_numpy(), 5)
    ]
    mask = frame["population"].eq("control").to_numpy()
    first, quotas = acq03.select_ids(
        frame, fixed, mask, ["origin", "g_quintile"], target=40, seed=20270102
    )
    second, _ = acq03.select_ids(
        frame, fixed, mask, ["origin", "g_quintile"], target=40, seed=20270102
    )
    other, _ = acq03.select_ids(
        frame, fixed, mask, ["origin", "g_quintile"], target=40, seed=20270103
    )
    assert np.array_equal(first, second)
    assert len(first) == 40
    assert len(np.unique(first)) == 40
    assert first.dtype == np.dtype("int64")
    assert 9007199254740993 in {int(v) for v in ids}
    assert not np.array_equal(first, other)
    by_name = {entry["stratum"]: entry for entry in quotas}
    assert by_name["C01"]["selected"] == 5
    assert by_name["C02"]["selected"] == 5


def test_largest_remainder_allocates_the_exact_total():
    from tools import acq03

    allocations = acq03._largest_remainder(10, [1, 1, 1])
    assert allocations.tolist() == [4, 3, 3]
    assert int(allocations.sum()) == 10


def test_b_two_step_queries_preserve_exact_ids_and_unmatched_rows(monkeypatch):
    from tools import acq03

    ids = np.array([9007199254740993, 8114090870908672], dtype="int64")
    key = {
        "metadata": [{"name": name} for name in core.KEY_COLUMNS],
        "data": [[8114090870908672, 8114090870908673],
                 [9007199254740993, 9007199254741100]]
    }
    env = {
        "metadata": [{"name": name} for name in core.ENV_COLUMNS],
        "data": [[8114090870908673, 8114090870908600, 2, 1]]
    }
    responses = [
        FakeResponse(503, b"<html>busy</html>", {"Retry-After": "1"}),
        FakeResponse(200, __import__("json").dumps(key).encode()),
        FakeResponse(200, __import__("json").dumps(env).encode())
    ]
    queries = []
    sleeps = []
    calls = {"n": 0}

    def fake_post(url, data=None, timeout=None):
        queries.append(data["QUERY"])
        calls["n"] += 1
        return responses[calls["n"] - 1]

    monkeypatch.setattr(acq03.requests, "post", fake_post)
    monkeypatch.setattr(acq03.time, "sleep", lambda seconds: sleeps.append(seconds))
    payload, meta = acq03.fetch_batch("b", ids, retries=4, backoff=5.0)
    assert calls["n"] == 3
    assert sleeps == [1.0]
    assert meta["queries"] == 2
    assert meta["attempts"] == 3
    assert "winning_source_id_astro" in queries[1]
    assert "gaia_source_environment" in queries[2]
    assert "JOIN" not in queries[2]
    assert "9007199254741100" in queries[2]
    frame, report = parse_batch(payload, ids, "b")
    assert report["missing"] == 0
    assert report["se_matched"] == 1
    assert report["se_unmatched"] == 1
    assert frame["source_id"].tolist() == sorted(int(v) for v in ids)
    assert frame.loc[0, "winning_source_id_astro"] == 8114090870908673
    assert frame.loc[0, "parent_source_id"] == 8114090870908600
    assert pd.isna(frame.loc[1, "parent_source_id"])
    assert pd.isna(frame.loc[1, "matched_to_parent"])


def test_b_key_missing_or_env_inconsistent_fails_the_batch():
    ids = np.array([13, 42], dtype="int64")
    key_missing = {
        "metadata": [{"name": name} for name in core.KEY_COLUMNS],
        "data": [[13, 13]]
    }
    with pytest.raises(ACQ03Error, match="sans gagnant"):
        core.parse_key_payload(key_missing, ids)
    with pytest.raises(ACQ03Error, match="doublon"):
        core.parse_key_payload({
            "metadata": [{"name": name} for name in core.KEY_COLUMNS],
            "data": [[13, 13], [13, 13]]
        }, np.array([13], dtype="int64"))
    with pytest.raises(ACQ03Error, match="non demande"):
        core.parse_environment_payload({
            "metadata": [{"name": name} for name in core.ENV_COLUMNS],
            "data": [[99, 1, 0, 1]]
        }, np.array([13], dtype="int64"))
    with pytest.raises(ACQ03Error, match="hors domaine"):
        core.parse_environment_payload({
            "metadata": [{"name": name} for name in core.ENV_COLUMNS],
            "data": [[13, 1, 7, 1]]
        }, np.array([13], dtype="int64"))
    frame, report = core.parse_environment_payload({
        "metadata": [{"name": name} for name in core.ENV_COLUMNS],
        "data": []
    }, np.array([13, 42], dtype="int64"))
    assert report["missing"] == 2
    assert len(frame) == 0
