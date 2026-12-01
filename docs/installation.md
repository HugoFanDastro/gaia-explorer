# Installation

## Tested environment

GAIA Explorer has been developed and tested on **Windows** with:

| Component | Version |
|---|---|
| Python | 3.14.7 (virtual environment) |
| pip | 26.3 |
| Node.js | 26.13.0 |
| npm | 11.20.0 |
| three.js | 0.187.0 |

No other platform has been validated. See [Portability](#portability) below
before trying Linux or macOS.

Python packages are pinned in `requirements.txt` (direct dependencies) and
`requirements-lock.txt` (full resolved environment). JavaScript dependencies
are pinned in `web/package.json` and `web/package-lock.json`.

## Quick start

From the repository root, in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-lock.txt

Push-Location web
npm ci
Pop-Location
```

The locked environment has been validated from scratch on **1 December 2026**:
a new Python 3.14.7 virtual environment installed from `requirements-lock.txt`
runs the full Python suite, and `npm ci` in a copy of `web/` reinstalls
`three@0.187.0` and passes the JavaScript suite. No dependency had to be
changed or upgraded for the test.

## Storage configuration

Catalogues and caches are never stored inside the repository. The storage root
is resolved in `config/settings.py` as follows:

1. If the environment variable `GAIA_DATA_DIR` is set to a non-blank value,
   that path is used (`~` is expanded).
2. Otherwise the default is `C:\GAIA_Data` on Windows, or
   `$HOME/GAIA_Data` on other platforms.

```powershell
# PowerShell
$env:GAIA_DATA_DIR = "D:\astronomy\gaia"
python main.py --offline --no-map
```

```bash
# bash
export GAIA_DATA_DIR=/mnt/data/gaia
python main.py --offline --no-map
```

The directory layout created under the root is:

```
<GAIA_DATA_DIR>/raw/         catalogues produced by the acquisition CLI
<GAIA_DATA_DIR>/processed/   reserved for derived products
<GAIA_DATA_DIR>/cache/       per-region HEALPix cache and SIMBAD name index
```

Three sub-directories (`raw`, `processed`, `cache`) are created **at import
time** of `config/settings.py`. This is intentional: `main.py` and the API
assume they exist. It also means that importing the configuration module has a
filesystem side effect, and that an unwritable root fails at import.

Existing data is never moved or rewritten by these settings.

### Log location

Server logs follow the data directory. `config/logging_config.py` resolves the
file path from the storage root, and the application installs the rotating file
handler at startup:

```
<root>/logs/uvicorn.log      rotating, 5 MiB per file, 3 backups, UTF-8
```

With `GAIA_DATA_DIR` unset this resolves to `C:\GAIA_Data\logs\uvicorn.log`,
the historical location, so an existing installation is unaffected.

`config/uvicorn_logging.json` no longer contains any machine path: it describes
console output only and is still accepted by `uvicorn --log-config`. If a file
handler pointing elsewhere is already attached — for instance from an older
configuration file — it is replaced at startup, so the log cannot silently stay
in a previous directory.

To materialise an equivalent resolved configuration file:

```powershell
python -m config.logging_config
```

This writes `<root>/logs/uvicorn_logging.json` and prints the path.

Messages emitted by uvicorn *before* the application starts ("Started server
process", "Waiting for application startup") go to the console only and are not
repeated in the file. A supervisor that redirects the console to its own file
still captures them.

## Acquiring the catalogue

```powershell
# Full sky, 100 pc, no 3D map window
python main.py --full-sky --radius 100 --no-map

# Sample of regions (faster, for testing)
python main.py --radius 100 --no-map
```

Both commands contact the Gaia TAP service. Acquisition is adaptive: a region
that reaches the row limit or times out is split into four sub-regions. A
single acquisition runs at a time, guarded by an OS file lock.

Output: `<GAIA_DATA_DIR>/raw/gaia_dr3_full_sky_100pc.parquet`.

## Offline loading

```powershell
python main.py --full-sky --offline --no-map
```

This only reads the local catalogue. It performs no network request and writes
nothing; if the catalogue is missing or invalid, it exits with status 1.

## Starting the application

```powershell
python -m uvicorn src.api.server:app --host 127.0.0.1 --port 8000
```

Then open <http://127.0.0.1:8000/explorer/>.

The server loads the catalogue into memory at startup. Do not start a second
instance on the same port; uvicorn will fail to bind.

The interface was measured at 1366×768, 1440×900 and 1920×1080. Below about
900 px of window height, opening the HR diagram and the time control together
leaves a small plot; see [interface.md](interface.md) for the layout rules and
the measured geometry.

## Running the tests

```powershell
# Python
python -m pytest -q

# JavaScript
Push-Location web
npm test
Pop-Location
```

Reference results at the current commit: **449 Python tests** and **256
JavaScript tests**, all passing. The suites are offline: network calls and
filesystem writes are mocked, and `tests/test_offline.py` fails the run if the
offline path attempts either.

`npm test` also runs a syntax check of every `.js`/`.mjs` file first (the
`pretest` hook).

## Manual verification tools

`tools/` holds read-only scripts that inspect an existing installation. They
are not part of the automated suite and are never run by the CI.

```powershell
python -m tools.audit_cache                       # validate the HEALPix cache
python -m tools.audit_catalogue_integrity         # rebuild and compare
python -m tools.benchmark_kinematics              # kinematic chain, timings
```

Every tool takes its paths from `--data-dir` or `--catalogue`, never from a
hard-coded path, performs no network access, and writes nothing. Exit codes:
`0` success, `1` failed check, `2` missing inputs. See
[tools/README.md](../tools/README.md).

## Secret scanning

The repository ships a `.gitleaks.toml` configuration. Scan before pushing:

```powershell
gitleaks git --redact --config .gitleaks.toml .
gitleaks git --staged --redact --config .gitleaks.toml .
```

Gitleaks is not a Python dependency; install it from its official releases. The
CI downloads a pinned version, verifies its SHA-256, and extracts it outside
the workspace so that the working-tree scan only sees repository files.

## Continuous integration

`.github/workflows/ci.yml` runs three jobs on `windows-latest`: the Python suite
against the locked environment, `npm ci` followed by the syntax check and the
JavaScript suite, and a gitleaks scan of the full history and the working tree.
It requests read-only repository permissions and uses no secret. Because the
static-asset tests request `/vendor/three/*`, which the server serves from
`web/node_modules/three`, the Python job also runs `npm ci` in `web/` before
`pytest`. Every action is pinned to a commit SHA, with the tag it corresponds
to in a trailing comment, so a moved tag cannot change what the runner
executes.

It was executed on GitHub on 1 December 2026 and all three jobs passed (run
46696081447, commit `3293df2`). Dependency updates are proposed monthly by
Dependabot (`.github/dependabot.yml`), grouped by ecosystem and limited to
patch and minor versions; major versions are upgraded by hand. GitHub's own
secret scanning, push protection and Dependabot alerts are enabled since
the repository became public on 1 December 2026; the gitleaks job stays the
control that runs on every push.

Two modules use Windows-only APIs:

| Module | API | Consequence |
|---|---|---|
| `src/storage/acquisition_lock.py` | `msvcrt.locking` | `ImportError` on Linux/macOS |
| `src/storage/cache.py` | `Path.is_junction()` | Attribute error on Python builds without it |

The storage root is configurable, but these two points must be addressed
before any cross-platform claim. A POSIX lock fallback and a portable junction
check are the minimum requirements.

## Troubleshooting

| Symptom | Cause | Action |
|---|---|---|
| `Catalogue absent ou invalide` at startup | The expected Parquet file is missing | Run an acquisition, or set `GAIA_DATA_DIR` to the directory holding it |
| `Une autre acquisition GAIA est deja en cours` | Lock held by another process | Wait for it to finish; do not delete the lock file while a process runs |
| Port 8000 already in use | A previous server is still running | Reuse or stop the existing instance |
| `Service SIMBAD indisponible` | Both SIMBAD mirrors failed or are saturated | Retry later; offline name search returns `offline_unavailable` instead |
| `Journal serveur indisponible : ...` at startup | `<root>/logs/` is not writable | The server still starts; fix permissions or point `GAIA_DATA_DIR` at a writable directory |
