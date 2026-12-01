# Manual verification tools

Small scripts that inspect an existing installation. They are **not** part of
the automated test suite: they run on demand, on real or synthetic data, and
they are not executed by the CI.

## Guarantees

Every tool in this directory:

- is **read-only** — it never writes, moves or deletes a catalogue, a cache
  file or a log;
- performs **no network access** — no TAP query, no SIMBAD lookup;
- takes its paths from an explicit argument (`--data-dir`, `--catalogue`) and
  never from a hard-coded personal path;
- returns `0` on success, `1` when a check fails, `2` when its inputs are
  missing or invalid;
- prints its report to standard output only. **Redirected output must never be
  committed**: reports can describe a local installation.

They are excluded from the test suite by design. Offline tests for their logic
live in `tests/test_tools.py`.

## Available tools

### `audit_cache`

Validates every terminal HEALPix region of the local cache: schema, integer
identifiers, parallax and signal-to-noise selection, and agreement between the
`source_id` encoding and the pixel declared by the file path.

```bash
python -m tools.audit_cache
python -m tools.audit_cache --data-dir D:/astronomy/gaia --quiet
```

### `audit_catalogue_integrity`

Independent integrity audit. It rebuilds the final catalogue from the cached
regions, checks that the partition covers the sky exactly once, then compares
the result with `raw/` column by column. It deliberately does not call the
project's own selection code.

```bash
python -m tools.audit_catalogue_integrity
python -m tools.audit_catalogue_integrity --expected-count 372226
```

Scope: it establishes the **local** integrity of the catalogue and its cache.
It does **not** demonstrate remote exhaustiveness or astrophysical reliability.

### `benchmark_kinematics`

Runs the kinematic chain on the local catalogue and reports availability
counts, speed percentiles, propagation timings and a few well-known nearby
stars. Timings are measurements on the current machine, not a guaranteed
performance figure.

```bash
python -m tools.benchmark_kinematics
python -m tools.benchmark_kinematics --catalogue D:/gaia/raw/custom.parquet
```

## Not published

These tools were extracted from internal audit scripts. Tools that require a
live TAP query, or whose result depends on a dated archive state, are
deliberately kept private: they are not reproducible for an outside user.

## Data

No tool downloads anything. Point `--data-dir` at the directory described in
`docs/data.md`; the Gaia catalogue itself is subject to the licence terms in
that document and is never distributed with this repository.
