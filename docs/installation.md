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

A clean rebuild of the locked environment has not yet been validated on a
fresh machine; `requirements-lock.txt` is the reference to use for that test.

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

### Known limitation: log location

`config/uvicorn_logging.json` contains an absolute path
(`C:/GAIA_Data/logs/uvicorn.log`). The uvicorn log configuration file format
does not support environment variable expansion, so **changing `GAIA_DATA_DIR`
does not move the log file**. Make sure `C:/GAIA_Data/logs/` exists and is
writable, or pass a different `--log-config` file, when using a custom data
directory. Aligning the two is tracked as a follow-up.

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

## Running the tests

```powershell
# Python
python -m pytest -q

# JavaScript
Push-Location web
npm test
Pop-Location
```

Reference results at the current commit: **417 Python tests** and **256
JavaScript tests**, all passing. The suites are offline: network calls and
filesystem writes are mocked, and `tests/test_offline.py` fails the run if the
offline path attempts either.

## Portability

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
| Log file errors on a custom data directory | Log path is absolute in `config/uvicorn_logging.json` | Create `C:/GAIA_Data/logs/` or supply a custom `--log-config` |
