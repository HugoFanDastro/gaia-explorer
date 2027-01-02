# Operational tools

Scripts that inspect or snapshot an existing installation. They are **not part
of the automated test suite**: they run on demand, on real or synthetic data,
and they are not executed by the CI.

## Guarantees

**Inspection tools** (`audit_cache`, `audit_catalogue_integrity`,
`benchmark_kinematics`) are **read-only** — they never write, move or delete a
catalogue, a cache file or a log.

**Snapshot tools** (`backup_snapshot`, `restore_snapshot`) write, but only where
they are told to: a backup destination must carry the `GAIA_BACKUP_VOLUME`
marker, and a restore target must be a new or empty directory outside the
project and the data directory.

All five:

- perform **no network access** — no TAP query, no SIMBAD lookup (the optional
  dependency rebuild of `restore_snapshot` is the single exception, and it is
  explicit);
- take their paths from an explicit argument (`--data-dir`, `--catalogue`,
  `--dest`, `--snapshot`, `--target`) and never from a hard-coded personal path;
- return `0` on success, `1` when a check fails, `2` when their inputs are
  missing or invalid;
- print to standard output only. **Redirected output must never be committed**:
  reports can describe a local installation.

Offline tests live in `tests/test_tools.py` and `tests/test_backup_snapshot.py`;
every fixture is synthetic and created under `tmp_path`.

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

### `dr4_10a_inventory`

DR4-10-A provenance audit and data inventory. Read-only, no network access:
it verifies the DR4, ACQ02 and DR3 fingerprints, inventories every column
(type, unit, definition, availability, missing rate, missing rate by
astrometric origin), reproduces the documented profile populations and checks
the selection. The JSON report is written outside the repository, under
`<DATA_DIR>/audits/dr4_10a/`.

```bash
python -m tools.dr4_10a_inventory
python -m tools.dr4_10a_inventory --dry-run
```

Protocol and results: [docs/dr4_10.md](../docs/dr4_10.md).

### `dr4_10b_synthetic`

DR4-10-B synthetic validation (step B1). Builds isotropic and galactic-gradient
null maps, injects compact clusters, radial/transverse structures, cone
selections, outliers and a contaminated background; calibrates the primary
detection rule (q\*, `n_min`) and records every parameter and seed. No network
access; writes `<DATA_DIR>/audits/dr4_10b/synthetic_validation.json`.

```bash
python -m tools.dr4_10b_synthetic
python -m tools.dr4_10b_synthetic --dry-run
```

### `dr4_10b_analysis`

DR4-10-B real-catalogue analysis (stages `maps`, `geometry`, `astrometry`,
`figures` or `all`). Verifies the three input fingerprints, builds measured
HEALPix maps L4–L7, runs the calibrated detection, segmentations, 3-D
geometry, real and synthetic controls, matched astrometric comparisons
S1/S2/S3 and writes figures, tables, per-source lists and a SHA-256 manifest
outside the repository under `<DATA_DIR>/audits/dr4_10b/`. Read-only on the
inputs; requires `synthetic_validation.json` from the previous tool.

```bash
python -m tools.dr4_10b_analysis --stage all
python -m tools.dr4_10b_analysis --stage maps --output <AUDIT_DIR>
```

Report: [docs/dr4_10b.md](../docs/dr4_10b.md).

### `backup_snapshot`

Copies the project and the data root into a timestamped, verified snapshot with
a SHA-256 manifest, checks free space and the destination marker first, and
leaves an explicit `.partial` directory if anything fails.

```bash
python -m tools.backup_snapshot --dest E:/ --dry-run
python -m tools.backup_snapshot --dest E:/
python -m tools.backup_snapshot --verify E:/GAIA_Explorer_2026-12-07_120000
```

### `restore_snapshot`

Restores a snapshot into a new directory: verifies every hash, confines every
path to the target, runs `git fsck`, then — on request — rebuilds the
dependencies and starts the restored server on a free local port for an
offline check of the API and the assets.

```bash
python -m tools.restore_snapshot --snapshot E:/GAIA_Explorer_… --target D:/restauration --dry-run
python -m tools.restore_snapshot --snapshot E:/GAIA_Explorer_… --target D:/restauration
```

Policy, manifest format, restore stages and limits: [docs/backup.md](../docs/backup.md).

## Not published

These tools were extracted from internal audit scripts. Tools that require a
live TAP query, or whose result depends on a dated archive state, are
deliberately kept private: they are not reproducible for an outside user.

## Data

No inspection tool downloads anything. Point `--data-dir` at the directory
described in `docs/data.md`; the Gaia catalogue itself is subject to the licence
terms in that document and is never distributed with this repository.
