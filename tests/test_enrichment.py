"""ACQ02 : lots, schema, reprise et jointure, sans reseau."""

from __future__ import annotations

import json
from contextlib import nullcontext
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import pytest

from src.catalogs import enrichment as acq
from src.catalogs.enrichment import (
    EnrichmentError,
    Progress,
    batch_name,
    build_query,
    catalogue_ids,
    coerce,
    existing_batches,
    merge_batches,
    parse_batch,
    plan_batches,
    read_batch,
    write_batch
)

IDS = np.array(
    [5853498713190525696, 4056206112837830019, 8114090870908672, 13, 9007199254740993],
    dtype="int64"
)


def frame_for(ids, origin="all_source_astrometry", params=95, sigma=0.5, gof=2.0):

    return pd.DataFrame(
        {
            "source_id": np.asarray(ids, dtype="int64"),
            "astrometry_origin": [origin] * len(ids),
            "astrometric_params": [params] * len(ids),
            "astrometric_sigma5d_max": [sigma] * len(ids),
            "astrometric_gof_al": [gof] * len(ids)
        }
    )


def test_batches_are_sorted_sized_and_complete():

    batches = plan_batches(IDS, 2)

    assert [len(batch) for batch in batches] == [2, 2, 1]
    assert np.array_equal(np.concatenate(batches), np.sort(IDS))

    names = [batch_name(batch) for batch in batches]

    assert names[0] == "batch_0000000000000000013.parquet"
    assert len(set(names)) == len(names)


def test_batch_size_is_validated():

    with pytest.raises(EnrichmentError):
        plan_batches(IDS, 0)


def test_query_keeps_identifiers_exact_and_names_dr4_columns():

    query = build_query(IDS[:2])

    assert "5853498713190525696" in query
    assert "4056206112837830019" in query
    assert "e+" not in query.lower()
    assert ".0," not in query
    assert "astrometry_origin" in query
    assert "astrometric_params_solved" not in query
    assert "gaiadr4.gaia_source" in query


def test_a_float_identifier_is_refused():

    frame = frame_for(IDS)

    frame["source_id"] = frame["source_id"].astype("float64")

    with pytest.raises(EnrichmentError, match="flottant"):
        coerce(frame)


def test_a_missing_column_is_refused():

    frame = frame_for(IDS).drop(columns=["astrometry_origin"])

    with pytest.raises(EnrichmentError, match="colonnes absentes"):
        coerce(frame)


def test_types_are_the_published_ones():

    frame = coerce(frame_for(IDS))

    assert frame["source_id"].dtype == np.dtype("int64")
    assert frame["astrometric_params"].dtype == np.dtype("int16")
    assert frame["astrometric_sigma5d_max"].dtype == np.dtype("float32")
    assert pd.api.types.is_string_dtype(frame["astrometry_origin"])


def test_duplicates_are_refused():

    frame = frame_for([IDS[0], IDS[0]])

    with pytest.raises(EnrichmentError, match="doublon"):
        parse_batch(frame, [IDS[0]])


def test_unrequested_identifiers_are_refused():

    frame = frame_for([IDS[0], IDS[1]])

    with pytest.raises(EnrichmentError, match="non demandes"):
        parse_batch(frame, [IDS[0]])


def test_missing_sources_are_counted_not_filled():

    frame = frame_for([IDS[0]])

    clean, report = parse_batch(frame, IDS[:2])

    assert report["missing"] == 1
    assert report["missing_ids"] == [int(IDS[1])]
    assert len(clean) == 1
    assert clean["astrometry_origin"].tolist() == ["all_source_astrometry"]


def test_a_batch_keeps_its_schema_and_its_identifiers(tmp_path):

    path = tmp_path / "batch_0000000000000000013.parquet"
    frame, _ = parse_batch(frame_for(np.sort(IDS)), IDS)

    record = write_batch(path, frame)
    again = read_batch(path)

    assert record["rows"] == len(IDS)
    assert record["sha256"] == acq.sha256_file(path)
    assert again["source_id"].tolist() == sorted(int(value) for value in IDS)
    assert pq.read_table(path).schema.names == acq.COLUMNS
    assert not list(tmp_path.glob("*.partial"))


def test_a_foreign_schema_is_refused(tmp_path):

    path = tmp_path / "batch_bad.parquet"

    pd.DataFrame({"source_id": np.array([1], dtype="int64")}).to_parquet(path)

    with pytest.raises(EnrichmentError, match="schema"):
        read_batch(path)


def test_existing_batches_are_listed_in_order(tmp_path):

    write_batch(tmp_path / "batch_0000000000000000002.parquet", frame_for([2]))
    write_batch(tmp_path / "batch_0000000000000000001.parquet", frame_for([1]))

    names = list(existing_batches(tmp_path))

    assert names == [
        "batch_0000000000000000001.parquet",
        "batch_0000000000000000002.parquet"
    ]


def test_merge_reports_incomplete_coverage(tmp_path):

    write_batch(tmp_path / "batch_0000000000000000001.parquet", frame_for([1]))

    frame, report = merge_batches(tmp_path, [1, 2])

    assert report["complete"] is False
    assert report["missing"] == 1
    assert frame["source_id"].tolist() == [1]


def test_merge_refuses_duplicates(tmp_path):

    write_batch(tmp_path / "batch_a.parquet", frame_for([1]))
    write_batch(tmp_path / "batch_b.parquet", frame_for([1]))

    with pytest.raises(EnrichmentError, match="doublon"):
        merge_batches(tmp_path, [1])


def test_merge_covers_the_catalogue(tmp_path):

    for batch in plan_batches(IDS, 2):
        write_batch(tmp_path / batch_name(batch), frame_for(np.sort(batch)))

    frame, report = merge_batches(tmp_path, IDS)

    assert report["complete"] is True
    assert report["rows"] == len(IDS)
    assert frame["source_id"].is_monotonic_increasing


def test_progress_reports_rate_and_eta():

    progress = Progress(10, 1000)

    for _ in range(5):
        progress.add(100, 1000)

    line = progress.line()

    assert "5/10 lots" in line
    assert "50.00 %" in line
    assert "500 lignes validees" in line
    assert "l/s" in line
    assert "ETA" in line


def test_catalogue_ids_are_read_as_integers(tmp_path):

    path = tmp_path / "catalogue.parquet"

    pd.DataFrame({"source_id": IDS}).to_parquet(path)

    assert catalogue_ids(path).tolist() == sorted(int(value) for value in IDS)


# --------------------------------------------------------------- l'outil


def build_catalogue(tmp_path, ids):

    path = tmp_path / "catalogue.parquet"

    pd.DataFrame({"source_id": np.asarray(ids, dtype="int64")}).to_parquet(
        path, index=False
    )

    return path


def arguments(tmp_path, catalogue, **overrides):

    values = {
        "catalogue": str(catalogue),
        "dest": str(tmp_path / "acq02"),
        "batch_size": 2,
        "limit": 0,
        "retries": 1,
        "expected_rows": 0,
        "dry_run": False,
        "verify": False,
        "no_merge": False
    }
    values.update(overrides)

    return SimpleNamespace(**values)


def test_the_tool_resumes_after_a_failure(tmp_path, monkeypatch):

    from tools import enrich_dr4

    catalogue = build_catalogue(tmp_path, IDS)
    monkeypatch.setattr(enrich_dr4, "acquisition_lock", lambda: nullcontext())

    calls = {"count": 0}

    def failing(batch, retries=1, **kwargs):

        calls["count"] += 1

        if calls["count"] == 2:
            raise RuntimeError("coupure simulee")

        return frame_for(np.sort(batch)), {"seconds": 0.1, "bytes": 100, "attempts": 1}

    monkeypatch.setattr(enrich_dr4, "fetch_batch", failing)

    first = enrich_dr4.run(arguments(tmp_path, catalogue))

    assert first == 1
    assert len(existing_batches(tmp_path / "acq02")) == 2

    used = []

    def working(batch, retries=1, **kwargs):

        used.append(int(batch[0]))

        return frame_for(np.sort(batch)), {"seconds": 0.1, "bytes": 100, "attempts": 1}

    monkeypatch.setattr(enrich_dr4, "fetch_batch", working)

    second = enrich_dr4.run(arguments(tmp_path, catalogue))

    assert second == 0
    assert len(used) == 1, "seul le lot manquant est redemande"

    merged = tmp_path / "acq02" / "gaia_dr4_astrometry_origin.parquet"

    assert pq.read_table(merged).num_rows == len(IDS)

    manifest = json.loads(
        (tmp_path / "acq02" / "acquisition.json").read_text(encoding="utf-8")
    )

    assert manifest["coverage"]["complete"] is True
    assert manifest["batches_resumed"] == 2

    failures = (tmp_path / "acq02" / "failures.jsonl").read_text(
        encoding="utf-8"
    )

    assert "coupure simulee" in failures


def test_the_tool_reports_an_unusable_batch(tmp_path, monkeypatch):

    from tools import enrich_dr4

    catalogue = build_catalogue(tmp_path, IDS[:2])
    monkeypatch.setattr(enrich_dr4, "acquisition_lock", lambda: nullcontext())

    def partial(batch, retries=1, **kwargs):

        return frame_for([np.sort(batch)[0]]), {
            "seconds": 0.1, "bytes": 10, "attempts": 1
        }

    monkeypatch.setattr(enrich_dr4, "fetch_batch", partial)

    assert enrich_dr4.run(arguments(tmp_path, catalogue)) == 1
    assert not list((tmp_path / "acq02").glob("batch_*.parquet"))

    failures = (tmp_path / "acq02" / "failures.jsonl").read_text(encoding="utf-8")

    assert "sans reponse" in failures


def test_the_tool_dry_run_writes_nothing(tmp_path, monkeypatch):

    from tools import enrich_dr4

    catalogue = build_catalogue(tmp_path, IDS)
    monkeypatch.setattr(enrich_dr4, "acquisition_lock", lambda: nullcontext())

    assert enrich_dr4.run(arguments(tmp_path, catalogue, dry_run=True)) == 0
    assert not (tmp_path / "acq02").exists()


def test_the_tool_verify_mode_reports_the_coverage(tmp_path, monkeypatch, capsys):

    from tools import enrich_dr4

    catalogue = build_catalogue(tmp_path, IDS)
    monkeypatch.setattr(enrich_dr4, "acquisition_lock", lambda: nullcontext())

    destination = tmp_path / "acq02"
    destination.mkdir()

    for batch in plan_batches(IDS, 2):
        write_batch(destination / batch_name(batch), frame_for(np.sort(batch)))

    assert enrich_dr4.run(arguments(tmp_path, catalogue, verify=True)) == 0

    output = capsys.readouterr().out

    assert "Manquants    : 0" in output


def test_propagation_explains_a_large_pair():

    from tools.audit_dr4_origin import propagate, separation_arcsec, unit_vectors

    # 1.5 arcsec on the sky, a transverse motion of 70 mas/yr over 1.5 yr.
    ra, dec = 10.0, 20.0
    ra_other = ra + 1.5 / 3600.0

    published = separation_arcsec(
        unit_vectors([ra], [dec]), unit_vectors([ra_other], [dec])
    )

    assert 1.4 < float(published[0]) < 1.6

    moved_ra, moved_dec = propagate(
        [ra_other], [dec], [-70.0], [0.0], 2016.0, 2017.5
    )

    after = separation_arcsec(
        unit_vectors([ra], [dec]), unit_vectors(moved_ra, moved_dec)
    )

    assert float(after[0]) < float(published[0])


# ------------------------------------------------------- l'audit par origine


def test_top_cells_reads_the_bincount_array():

    from tools.audit_dr4_origin import top_cells

    counts = np.zeros(20, dtype="int64")
    counts[[3, 7, 11]] = [5, 40, 12]

    assert top_cells(counts, 2) == [7, 11]
    assert top_cells(counts, 10) == [7, 11, 3]


def test_origin_statistics_measure_one_origin():

    from tools.audit_dr4_origin import origin_statistics

    frame = pd.DataFrame(
        {
            "astrometry_origin": ["all_source_astrometry"] * 3
            + ["gaia_source_environment"] * 2,
            "astrometric_params": [95, 95, 95, 31, 31],
            "astrometric_sigma5d_max": [1.0, 2.0, 3.0, np.nan, np.nan],
            "astrometric_gof_al": [0.5, 1.0, 1.5, np.nan, np.nan],
            "phot_g_mean_mag": [10.0, 12.0, 14.0, 20.0, 21.0],
            "parallax": [10.0, 20.0, 40.0, 10.0, 20.0],
            "parallax_error": [0.1, 0.2, 0.3, 0.5, 0.6],
            "ruwe": [1.0, 1.1, 1.2, np.nan, np.nan],
            "visibility_periods_used": [20, 20, 20, 0, 0],
            "bp_rp": [0.5, 0.6, 0.7, np.nan, np.nan],
            "radial_velocity": [10.0, np.nan, np.nan, np.nan, np.nan]
        }
    )

    entry = origin_statistics(frame, "all_source_astrometry")

    assert entry["count"] == 3
    assert entry["share"] == pytest.approx(0.6)
    assert entry["solution_types"] == {"params_95": 3}
    assert entry["available"]["ruwe"] == 1.0
    assert entry["available"]["radial_velocity"] == pytest.approx(1 / 3, rel=1e-3)
    assert entry["visibility_zero"] == 0
    assert entry["distance"]["p50"] == pytest.approx(50.0)

    environment = origin_statistics(frame, "gaia_source_environment")

    assert environment["available"]["ruwe"] == 0.0
    assert environment["visibility_zero"] == 2
    assert environment["sigma5d_max"] is None
