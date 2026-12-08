# Observability, conservation and traceability (OBS01)

What this page fixes: the acquisition of Gaia DR4 on 8 December 2026 left a
catalogue, a cache, and nothing else that could prove how it had been obtained.
This mission adds the missing layer — a verified manifest, a structured
acquisition journal, local statistics, a benchmark store, and a storage layout —
without touching a single existing file.

Guiding rule, inherited from the project: **no measurement is invented**. What
cannot be observed is reported as `unavailable`, with the reason, and a file
modification time is never presented as a download duration.

## What exists now, measured

All figures below were measured on 8 December 2026 by the tools described in
this page, on the local storage root (default `C:\GAIA_Data`).

| Item | Value | How it was measured |
| --- | ---: | --- |
| DR4 catalogue | 1 864 797 rows, 276 280 569 B | Parquet metadata + SHA-256 |
| DR4 secondary extraction (`_sample_`) | 132 400 rows, 18 839 754 B | same |
| DR4 cache, active schema | 540 files, 1 864 797 rows, 351 186 812 B | manifest walk |
| DR4 cache, historical schema (29 columns) | 47 files, 137 133 rows | manifest walk |
| Terminal regions | 540 | manifest |
| Initial regions (level 2) | 192 | manifest |
| Maximum subdivision level | 7 | manifest |
| Internal nodes / `.split` markers (active) | 116 / 116 | manifest |
| `.split` markers in the historical cache | 8 | manifest |
| Sources per terminal region | min 235, median 2 794, P90 6 482, max 9 986 | manifest |
| DR3 catalogue, unchanged | 26 661 426 B, `72b12fff920ff7a2…` | SHA-256, matches the value already recorded in `benchmarks.md` |
| DR3 secondary extraction, unchanged | 2 994 852 B, `0b42ae9cf65a30…` | SHA-256 |
| Manifest run over 646 MB of Parquet | 19.6 s and 22.2 s (two runs) | monotonic clock |
| Manifest run with `--deep`, all 37 columns compared | 20 s | monotonic clock |
| Cache/catalogue scientific values | **0 differing column, 0 dtype difference** over 1 864 797 rows and 37 columns | `--deep` |
| Journal event cost, JSON Lines + `fsync` | **1.375 ms**, 223 B per event | 300 events, monotonic clock |

The `_sample_` extraction predates the full-sky run and is a *different*
selection of the same sky; it is counted separately everywhere, never added to
the full-sky catalogue to check completeness.

## The 411.25 MiB and the 674.73 MiB

The acquisition log printed `Stockage : 411.25 Mio` at the end of the run; the
later cache-only rebuild printed `674.73 Mio`. The difference is explained by
measurement and by code order, not by a hypothesis:

1. `get_storage_size()` sums **every file under the data root** — DR3, DR4,
   caches, logs, audits. It is not a per-release figure.
2. `main.py` calls `fetch_nearby_stars()`, which prints the storage line, and
   only **then** calls `save_cache(stars, output)` to write the concatenated
   catalogue. The 411.25 MiB line therefore could not include that file.
3. Arithmetic on the current tree: the whole root measures
   **707 507 080 B = 674.7332 MiB**, which is the reported 674.73 MiB to the
   printed precision. Subtracting the concatenated catalogue
   (276 280 569 B) leaves 431 226 511 B = 411.2499 MiB, i.e. the reported
   411.25 MiB.
4. The gap between the two printed figures, 707 505 684 − 431 226 880 =
   **276 278 804 B**, and the catalogue is 276 280 569 B: they agree to 1 765 B
   (0.0006 %). The figures are printed to 0.01 MiB, and **0.01 MiB = 10 486 B**:
   a residual of 1 765 B is smaller than the resolution of a single printed
   value, so no further explanation is needed — and none is claimed.

Conclusion: the 411.25 MiB figure is the same tree **before** the concatenated
catalogue was written; no cache file, no deletion and no migration is involved.
The cache was already complete at that point — proven by its 540 files and
1 864 797 rows matching the catalogue row for row.

The 674.73 MiB is therefore not "more data acquired": it is the acquisition plus
the catalogue that was joined from it.

## Manifest (`<DATA_DIR>/manifests/<release>/`)

`python -m tools.obs_manifest --release DR4` walks the catalogue and the cache
in read-only mode and writes `manifest_<UTC>.json` plus a `latest.json` copy.
Nothing is moved, renamed or deleted; the tool only reads and hashes.

Per file: relative path, exact size, SHA-256, row count, row groups, schema
digest, `source_id` range, `ref_epoch` values found. Per selection (level,
radius, limit, schema tag): the same, plus pixel and level, and whether the
selection belongs to the active schema or to a historical one. The schema
itself is stored once per digest (names and Arrow types), not repeated per file.

The HEALPix tree is rebuilt from the paths: `<level, pixel>` nodes, parent
`(level − 1, pixel // 4)`, terminal nodes (Parquet) and internal nodes
(`.split` marker), the initial region each node belongs to, and the depth
reached per initial region.

`--deep` adds a value-by-value comparison between the active cache and the
concatenated catalogue, on all 37 columns: both sides are sorted by
`source_id`, then compared column by column. A missing value is never read as
zero — two NULLs are equal, a NULL and a value are not — and a dtype difference
is reported even when the values happen to agree. On the DR4 tree the result is
`0 differing column, 0 dtype difference` over 1 864 797 rows.

Structural checks, with their verdict in the file:

| Check | What it proves |
| --- | --- |
| `cache_schema_matches_release` | every active file carries exactly the release column list |
| `historical_schemas_isolated` | legacy caches are recognised as a different schema |
| `source_ids_within_region` | every identifier lies inside its pixel range |
| `source_ids_unique_across_cache` | no identifier appears twice |
| `catalogue_rows_match_cache` | catalogue rows = active cache rows |
| `identifiers_identical_to_catalogue` | the two identifier sets are equal, not merely the same size |
| `initial_regions_complete` | all 192 initial regions are covered |
| `parents_declared` | informational: a node without a declared parent |
| `subdivision_markers_consistency` | markers vs internal nodes; informational only, see below |
| `reference_epoch_reported` | the epochs actually present (`2017.5` for DR4) |

All nine substantive checks pass on the DR4 tree as acquired, the last one being
the deep comparison of the 37 columns.

Two limits on what the markers say. A subdivision by **timeout** never writes a
marker, and a marker is written for an **overflow** only after the decision; the
marker set therefore proves which subdivisions happened, not that no others
were attempted. The count in this manifest is `116 markers for 116 internal
nodes`, which is consistent with the final tree and says nothing about the
number of timeouts met earlier: a re-downloaded region, a resumed session or a
retried attempt leaves no trace of that kind. Only a session journal can
establish the absence or the count of timeouts.

## Acquisition journal (`<DATA_DIR>/logs/acquisition/<release>/*.jsonl`)

Format: JSON Lines, one event per line, UTF-8, append-only, written and flushed
after every event. File schema version `v: 1`, `schema:
"gaia-explorer/acquisition-journal"`. Journaling is on by default, including for
the implicit DR3 release; `GAIA_JOURNAL=0` turns it off, which is how the test
suite stays free of side effects.

Why JSON Lines: an interrupted write can only truncate the last line, so the
file stays readable line by line; no index, no rewrite, no lock; readable by
hand, by `pandas.read_json(lines=True)`, by `jq`; adding a field never breaks an
older reader. An incompatible change opens `v: 2` and both versions stay
readable side by side — that is the evolution plan.

Every line carries `v`, `schema`, `session`, `seq`, `utc`, `elapsed_s` and
`event`. Events:

| Event | Fields |
| --- | --- |
| `session_start` | release, source table, TAP URL, schema tag, columns, parameters (radius, limit, parallax minimum, SNR minimum), command, runtime versions, host fingerprint |
| `session_plan` | region count, initial pixels |
| `region_start` | `region` (`L<level>P<pixel>`), level, pixel, parent pixel, initial region, timeout depth |
| `cache_lookup` | relative path, hit, rows |
| `cache_recovery` | recovered subtree, cached regions, rows |
| `validation` | ok/failed, rows, duration, source (`cache` or `network`), error |
| `write` | relative path, bytes, rows, SHA-256, duration |
| `subdivision` | level, pixel, reason (`overflow`/`timeout`/`marker`), marker present, error type, limit |
| `request_start` | request id, attempt id, attempt number, URL, exact ADQL |
| `request_end` | HTTP status, TAP outcome, bytes transferred, rows, `network_s`, `transfer_s`, `decode_s`, total duration, or `error {type, message}` |
| `retry` | delay, reason |
| `region_end` | level, pixel, status (`downloaded`/`cache`/`recovered`/`subdivided`/`failed`), rows, cache used, stored bytes, duration |
| `session_end` | duration, sources, HTTP attempts, budget, `final_status`, error |

Measured cost: **1.375 ms and 223 B per event**. A 10-hour acquisition issues
about 2 200 requests and 540 regions, i.e. roughly 5 000 events, about **7 s**
in total — 0.02 % of the run. That is the justification for `fsync` on every
event: at this rate, durability costs nothing measurable.

Failed attempts are always recorded: the `request_end` event carries
`outcome` and the error type, and an interrupted session still ends with
`session_end` (`final_status: failed`) because the journal is closed in a
`finally` block.

Confidentiality: no absolute path, no user name, no secret. Paths are relative
to the release root; the machine is a 12-character hash of its name; anything
matching a drive-letter path, or remaining after a masked prefix
(`<data>`, `<home>`, `<user>`), is replaced by `<path>`. The ADQL text contains
only numeric identifiers and column names, normalised onto one line.

## Statistics (`<DATA_DIR>/stats/<release>/`)

`python -m tools.obs_stats --release DR4` writes `stats_<UTC>.json`,
`latest.json`, `healpix_level2_density.parquet` and
`healpix_level3_density.parquet`.

- distributions of rows per terminal region, globally and per level;
- depth histogram and number of subdivisions per initial region;
- density maps: rows, covered area, coverage fraction and density per pixel;
- journal-derived durations, throughputs, retry rate, cache share and session
  list — or `available: false` with a reason when no journal exists;
- remarkable regions, described and not explained.

Percentiles use the rank rule already used by the benchmark procedure:
sort, take `ceil(q·n) − 1`, clamped. The level-3 map is partial by
construction — a terminal region coarser than level 3 cannot be split — so each
pixel carries `coverage_fraction` and the coarse rows are exposed separately.

The DR4 catalogue is very uneven: median 2 794 sources per terminal region
against 9 986 maximum, and **initial region 112 alone holds 493 248 sources
(26.45 % of the catalogue)** with 112 terminal regions down to level 7. That is
a density statement; its origin (cluster, contamination, disc structure) is not
determined here and is left to DR4-02.

## Benchmark store (`<DATA_DIR>/benchmarks/<kind>.jsonl`)

One JSON line per measurement: kind, UTC, environment (machine fingerprint,
OS, CPU, core count, RAM, Python/pandas/numpy/pyarrow/astropy versions, Git
commit), protocol (name, description, warmup, repetitions), dataset, and
measurements. Each measurement is `{value, unit, method}` and a method must be
one of the declared ones — an unknown method is refused, as is a missing unit,
because a number without provenance is not a measurement.

The methods deliberately separate what is usually conflated:

| Method | Meaning |
| --- | --- |
| `fps_raf` | cadence of `requestAnimationFrame` callbacks — not presented frames |
| `fps_presented` | images actually presented |
| `gpu_time` | GPU time from a timer query — never inferred from frame intervals |
| `wall_clock`, `monotonic` | wall and monotonic clocks |
| `cpu_time`, `peak_memory` | process CPU time, maximum resident memory |
| `bytes`, `count` | exact byte and element counts |

No graphics benchmark was run in this mission; the store records only what was
actually measured, starting with the journal cost above.

## Storage layout

Existing paths are untouched. DR3 stays at the root, DR4 in its own subtree,
and the observability spaces are added at the root:

```
<root>/raw/                  DR3 catalogues (unchanged)
<root>/cache/gaia_dr3/       DR3 caches (unchanged)
<root>/DR4/raw|processed|cache|acquisition.lock
<root>/manifests/<release>/  verified inventories
<root>/stats/<release>/      statistics + HEALPix maps
<root>/validations/          reserved for DR4-02 reports
<root>/derived/              reproducible derived products
<root>/benchmarks/           measurements
<root>/logs/acquisition/     journals
<root>/logs/, audits/        server logs and existing audits (unchanged)
```

`python -m tools.obs_storage` reports space by space, the project cap
(20 GiB), the free-space floor (10 GiB), and the backup estimate. It creates
only missing directories; it never migrates, moves or deletes.

Regenerable vs irreplaceable: a cache can be re-queried, but nothing here
proves it is reproducible to the byte — `SELECT TOP n` without `ORDER BY` may
return a different subset, and no acquisition has been replayed and compared
byte for byte. A raw catalogue is not reproducible either. So the backup
priority is `raw/` plus `manifests/`, which is why the manifest records the
SHA-256 of every catalogue. `tools.obs_storage --backup-plan` reports both the
full volume and what a verifiable incremental backup would require: a SHA-256
manifest of a previous backup, which does not exist on this machine yet.

Measured at the end of OBS01-FINAL: **603.86 GiB free** on the disk, 20 GiB
project cap, **677.62 MiB of data** (1 037 files), of which **312.62 MiB
irreplaceable** (raw catalogues and manifests), 364.52 MiB regenerable at
network cost (caches) and 490 KiB of small files (logs, benchmarks, audits).

A full backup of the project and the data:

| Component | Volume |
| --- | ---: |
| Project, files tracked by Git (175 files) | 1.60 MiB |
| Git history (`.git`, 268 files) | 1.92 MiB |
| Data (DR3 + DR4, caches, manifests, logs) | 677.62 MiB |
| **Full backup** | **681.15 MiB, 1 915 files** |
| Virtual environment, excluded (recreatable from `requirements-lock.txt`) | 547.17 MiB |

A **verifiable incremental** backup has no reference on this machine yet: its
volume is the sum of the files whose SHA-256 differs from the reference
manifest, so it cannot be stated without a previous backup. What is measurable
now is the verification cost — re-reading and re-hashing all 681.15 MiB — and
the size of the digest manifest that would make it verifiable, about 150 KiB.
No backup was run, and VeraCrypt was not touched.

## Historical reconstruction: what could be recovered

| Item | Value | Status |
| --- | ---: | --- |
| Sources in the catalogue | 1 864 797 | measured |
| Initial / terminal regions | 192 / 540 | measured |
| Maximum level | 7 | measured |
| Initial regions subdivided | 23 | reconstructed from the tree |
| Depth histogram | 2: 169, 3: 6, 4: 5, 5: 10, 6: 1, 7: 1 | reconstructed |
| Rows per level | 406 258 / 181 064 / 467 270 / 445 267 / 343 203 / 21 735 | measured |
| `.split` markers, active cache | 116 (one per internal node) | measured |
| HTTP attempts, last session | 501 | **reported by the user, not verifiable locally** |
| Regions downloaded / from cache, last session | 395 / 145 | reported, not verifiable |
| Session duration | 6 299.98 s (last session only) | reported, not a cumulative time |
| Cache-only rebuild | 4.27 s | reported |
| Per-region durations, throughputs | — | **unavailable**: no journal existed |
| Retry counts, TAP errors | — | **unavailable** |
| Cumulative acquisition time | — | **unavailable** |

File modification times exist (the full-sky catalogue at 20:46, the sample at
00:10 on 8 December) but they bound nothing: they are not durations, and they
mix sessions, retries and rewrites. The two terminal logs the user reported are
not on disk — the local `logs/` directory holds only server logs (`uvicorn`,
`supervisor`, `server`) — so the per-region history of the earlier sessions can
only be completed from them if they are supplied.

## Recovery procedures

- **Interrupted acquisition**: run the same command. The journal of the
  interrupted session stays complete up to its last event; the next session is
  a new file with its own identifier.
- **Rebuild statistics**: `python -m tools.obs_stats --release DR4` — needs only
  the manifest.
- **Re-verify the catalogue**: `python -m tools.obs_manifest --release DR4`
  recomputes every hash and re-runs the structural checks; a mismatch between
  the stored and recomputed SHA-256 is evidence of a changed file.
- **Read a journal**: `pandas.read_json(path, lines=True)`; a truncated last
  line is skipped by the reader, never repaired.
- **Capacity alarm**: `tools.obs_storage` exits 1 when the project cap or the
  free-space floor is reached.

## Archiving the textual journals of past sessions

The sessions that ran before the journal existed only left terminal output.
`python -m tools.obs_archive --release DR4 session1.txt session2.txt` copies
each file byte for byte into `<release>/logs/archive/<UTC>/originals/`, records
its exact size and SHA-256, and writes the extracted facts into `extracted/`.
The originals are never modified, moved or renamed.

What the extraction can state: the header (release, table, mode, radius, HEALPix
level, planned regions), one entry per progress line with index, status,
sources added, cumulative total, region duration, remaining-time estimate and
reported rate, the region announced by each `Telechargement niveau L, region
P...` line, the subdivision lines, the final balance, and the lines carrying
`Delai reseau depasse`, `Erreur reseau`, `Erreur TAP` or a storage error.

What it cannot: bytes transferred, retry counts that printed nothing, TAP
statuses, per-request durations. A `CACHE` progress line is not preceded by a
region announcement, so its pixel is recorded as **unknown** rather than
guessed. And a log with no timeout line does not prove there was no timeout —
only a structured journal can.

`--compare` confronts the extracted totals with the verified manifest: total
sources and final region count must agree, and the number of subdivisions seen
in the text is reported without being treated as a contradiction when it is
lower, because a text log only prints what it prints.

## Limits

- The manifest hashes and reads every file: about 20 s for 646 MB. It is
  designed for verification, not for every run.
- The journal records what the engine knows. DNS, TCP retransmissions and TLS
  handshakes are not isolated: `network_s` is the time from request emission to
  response headers, `transfer_s` the body read, `decode_s` the VOTable parse.
- The statistics can only describe the cache as it exists now; a region
  re-downloaded under a new schema would appear as a new selection, not as
  history.
- File-level hashes prove content, not provenance: a manifest says what is on
  disk, not who produced it. Provenance comes from the journal of each session.
