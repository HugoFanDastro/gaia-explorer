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

Linux **aarch64** was validated on 7 December 2026 with the same versions: see
[Linux (aarch64)](#linux-aarch64). macOS remains unvalidated. See
[Portability](#portability) below.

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

## Linux (aarch64)

Both suites were run on Linux on 7 December 2026, on an Ubuntu 22.04 LTS
aarch64 machine (1 vCPU, 6 GiB RAM), with the versions above unchanged:

| Check | Result |
|---|---|
| Python suite | 719 passed, 0 failed, 0 skipped (7 s) |
| JavaScript suite | 331 passed, 0 failed |
| Syntax check (`web/check_syntax.mjs`) | 42 files, 0 error |
| Peak resident memory of the Python suite | 202 MiB |
| Acquisition lock, two independent processes | second process refused; lock released by the kernel after `SIGKILL` of the holder |

The Windows run has one skip — `test_posix_branch_uses_fcntl_without_msvcrt`,
guarded to POSIX — so the two totals differ by exactly that test.

```bash
python3.14 -m venv .venv
. .venv/bin/activate
pip install --only-binary :all: -r requirements-lock.txt
cd web && npm ci && cd ..
python -m pytest -q
cd web && npm test
```

`--only-binary :all:` makes the install refuse to build from a source
distribution. Every pin publishes a CPython 3.14 `manylinux` `aarch64` wheel, so
nothing is compiled; if a future pin loses that property, the command fails
instead of starting a long build on a small machine. `uv` installs the same
lock the same way (`uv pip install --only-binary :all: -r requirements-lock.txt`
--python <venv>/bin/python) and is faster on a slow host.

### Platform differences in the locked environment

- `requirements-lock.txt` was generated on Windows and lists
  `pywin32-ctypes==0.2.3`, the Windows backend of `keyring`. It is a pure-Python
  wheel, so it installs on Linux and is never imported there: `keyring` selects
  `secretstorage` on Linux, which pulls `jeepney`, `cryptography`, `cffi` and
  `pycparser`. Those five distributions are **not** in the lock file and were
  resolved at install time, at these versions:

  | Distribution | Version resolved on Linux aarch64 |
  |---|---|
  | `secretstorage` | 3.5.0 |
  | `jeepney` | 0.9.0 |
  | `cryptography` | 51.0.1 |
  | `cffi` | 2.1.1 |
  | `pycparser` | 3.12 |

  `requirements-lock.txt` is therefore **not a complete closure across
  platforms**: the same file describes a Windows environment completely and a
  Linux one partially. The five distributions were not edited into the lock —
  changing pins is out of scope for a platform validation, and the versions
  above are the ones `uv` resolved from the pinned constraints of `keyring` and
  `cryptography`, not a choice made here. Regenerating the lock with
  environment markers is a **release requirement**: it must be closed before
  the V1.0 publication, without changing the pinned versions arbitrarily.
- `tools/backup_snapshot.py` writes manifest entries with `\` separators, so a
  snapshot produced on Linux keeps Windows-shaped relative paths; the reader
  normalises both forms before comparing. Snapshots stay comparable, not
  byte-identical, across platforms.
- The default storage root is `$HOME/GAIA_Data` on POSIX instead of
  `C:\GAIA_Data`; `GAIA_DATA_DIR` overrides both, and `~` is expanded.
- `tests/test_acquisition_lock.py` takes `fcntl.flock` on POSIX instead of
  `msvcrt.locking`, with the same lock file and the same refusal message.

### Paths and permissions

A deployment keeps code, tools, data and configuration separate:

| Path | Owner | Mode | Contents |
|---|---|---|---|
| `/opt/gaia-explorer/tools` | root | 0755 | interpreters (`python/current`, `node/current`, `uv`, versioned directories behind symbolic links) |
| `/opt/gaia-explorer/app` (created at deployment) | root | 0755 | checked-out code, read-only for the service account |
| `/var/lib/gaia-explorer` | service account | 0750 | catalogues, caches, `acquisition.lock`, logs |
| `/etc/gaia-explorer` | root, group = service account | 0750 | configuration |

The service account never owns code or tools, so a compromised process cannot
rewrite what it executes; it owns only its data root, which is where the lock
file is created. Every directory on the path to an interpreter must be
traversable by the service account.

### Deploying an existing verified catalogue

A host that must not query the Gaia archive can receive a catalogue acquired
and verified elsewhere. The Parquet file is the only transferable artefact:
HEALPix caches, archives, snapshots and audit reports are never copied, since
the server does not read them.

The file is staged in a non-privileged directory, checked there, then promoted
atomically into the data root so that it lands with the service account's
ownership:

```bash
sha256sum /var/tmp/staging/gaia_dr3_full_sky_100pc.parquet

install -d -m 0750 -o gaia -g gaia /var/lib/gaia-explorer/raw
TMP=/var/lib/gaia-explorer/raw/.gaia_dr3_full_sky_100pc.parquet.$$.tmp
cp --no-clobber --preserve=mode,timestamps \
   /var/tmp/staging/gaia_dr3_full_sky_100pc.parquet "$TMP"
chown gaia:gaia "$TMP"
chmod 0640 "$TMP"
sha256sum "$TMP"
mv -n "$TMP" /var/lib/gaia-explorer/raw/gaia_dr3_full_sky_100pc.parquet
```

The copy is written under a temporary name in the destination directory,
checksummed, then renamed with `mv -n`. A file already in place is compared by
checksum: identical content is left alone, different content aborts instead of
being overwritten, and the temporary file is removed on failure. The promoted
file is `gaia:gaia`, mode `0640`, in a `0750` directory; `raw/`, `processed/`
and `cache/` are then created at import time as usual.

The server is then started against the promoted file, on loopback only, and
stopped once `/api/metadata` reports the expected `source_count` (372 226 for
the full-sky 100 pc extraction):

```bash
GAIA_DATA_DIR=/var/lib/gaia-explorer \
  /opt/gaia-explorer/app/.venv/bin/uvicorn src.api.server:app \
  --host 127.0.0.1 --port 8793
```

With that catalogue (10 columns, 26 661 426 bytes), startup takes about 7 s on
1 vCPU and 6 GiB of RAM; the process holds about 480 MiB resident and peaks
around 550 MiB while the binary buffers are served, so a 1 GiB memory ceiling
comfortably covers it. Nothing in this path contacts
the Gaia archive: name search and designations answer `offline_unavailable`
when called with `offline=true`.

### Remaining limitations on Linux

- No real acquisition has been run there: the suites are offline and the TAP
  download path, the HEALPix splitting and the disk budget were exercised only
  on Windows. The Linux host received a catalogue acquired and verified
  elsewhere, which it now serves.
- The interface was not driven in a browser on Linux.
- The workflow in `.github/workflows/ci.yml` still runs on `windows-latest`
  only.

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
python -m uvicorn src.api.server:app --host 127.0.0.1 --port 8000 --no-server-header
```

Then open <http://127.0.0.1:8000/explorer/>. `--no-server-header` removes the
`Server: uvicorn` banner; the command above is the one to reproduce, and the
port is the only value you may need to change.

The server loads the whole catalogue into memory at startup, so the port only
answers once that load is finished. `/api/metadata` is the readiness probe: it
returns `200` with the catalogue identity and the buffer descriptions when the
server is ready, and the connection is refused while it is still loading. The
`/` route only reports that the process is alive.

Logs go to `<GAIA_DATA_DIR>/logs/uvicorn.log`, rotating at 5 MiB with three
backups.

The interface was measured at 1366×768, 1440×900 and 1920×1080. Below about
900 px of window height, opening the HR diagram and the time control together
leaves a small plot; see [interface.md](interface.md) for the layout rules and
the measured geometry.

### Running as a permanent service

`deploy/gaia-explorer.service` runs the same command as a systemd unit under
the dedicated service account, bound to loopback and to a fixed budget:

| Setting | Value | Reason |
|---|---|---|
| `User` / `Group` | `gaia` / `gaia` | the account owns only its data root, never the code |
| `ExecStart` | `uvicorn src.api.server:app --host 127.0.0.1 --port 8010 --no-server-header` | loopback only, banner off |
| `CPUQuota` | `50%` | leaves half of a single vCPU to the other services |
| `MemoryHigh` / `MemoryMax` | `768M` / `1G` | the process peaks around 550 MiB with the full catalogue |
| `Restart` / `RestartSec` | `on-failure` / `5s` | recovers from a crash, not from a deliberate stop |
| `StartLimitIntervalSec` / `StartLimitBurst` | `300` / `5` | five failures in five minutes stop the loop instead of restarting forever |
| `TimeoutStopSec` | `30s` | `SIGTERM` first, then the cgroup is killed |
| `ProtectSystem=strict`, `ProtectHome`, `PrivateTmp`, `NoNewPrivileges`, empty `CapabilityBoundingSet`, `SystemCallFilter=@system-service` | — | read-only code, writes only in the data root, no privilege escalation |

Outbound connections are deliberately left available: name search and
designations resolve identifiers against SIMBAD at runtime, so filtering
egress would break them. Only the listening side is constrained, by binding to
`127.0.0.1`.

```bash
systemd-analyze verify deploy/gaia-explorer.service
install -m 0644 deploy/gaia-explorer.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now gaia-explorer.service
systemctl show gaia-explorer.service -p MainPID -p CPUQuotaPerSecUSec -p MemoryMax
curl -fsS http://127.0.0.1:8010/api/metadata
```

`systemd-analyze verify` reports nothing for this unit on systemd 249. Deploy
it from a root-owned directory that ordinary accounts cannot write to, with the
unit's SHA-256 pinned: the installation procedure refuses a file whose hash
differs from the reviewed one, installs it as `root:root 0644`, and rejects a
pre-existing unit that does not match, so a writable source tree cannot become
the service definition. The unit has since been installed on a Linux host: enabled, active under the
service account, with the full catalogue served and the interface rendered on
desktop and mobile clients. What remains outstanding is the end-to-end run of
the validation procedure below, which restarts the service, exercises every
route and re-checks the other services on that host.

Logs are kept twice on purpose: the journal carries stdout/stderr under
`SyslogIdentifier=gaia-explorer` (`journalctl -u gaia-explorer -f`), and the
application keeps its own rotating file in
`/var/lib/gaia-explorer/logs/uvicorn.log`. `/api/metadata` is the readiness
probe; the unit is only useful once that route answers.

### Private HTTPS access

The service never listens outside loopback. Remote access goes through a
private mesh-VPN front end running on the same host: it terminates TLS with the
node's own certificate and proxies to `127.0.0.1:8010` over a **dedicated
HTTPS port**, so any route already served on 443 keeps working untouched.

The resulting address is `https://<host>.<private-domain>:8443/`, with the
explorer at `/explorer/`. Only devices belonging to that private network can
reach it: the front end has no public listener and its public-tunnel feature is
never enabled, so nothing is published to the internet. A path-mounted prefix
is not an option here — the application serves `/api/*`, `/vendor/three/*` and
`/explorer/` from the origin root, so a prefix would break those URLs.

The final validation fails when that route is missing or points at another
target, so the service is never reported ready while remote access is broken.
It also fails if a check cannot be performed at all.

On a host whose own name is not resolvable locally, the checks pass
`--resolve <name>:8443:<node address>` to curl: the URL keeps the certificate's
hostname, so TLS verification stays on and only name resolution is bypassed.
The script tries the normal name first and reports which path answered, so a
regression in local resolution is visible rather than silently masked.

### Updating a deployment

Code updates travel as an archive built from the development checkout, never as
a `git pull` on the host: the host's tree is root-owned and the service account
cannot write to it. The archive is `git archive --format=tar.gz <commit>` and
the script that applies it is reviewed in the repository as
`deploy/linux/gaia-update.sh`:

```bash
sudo deploy/linux/gaia-update.sh \
    --archive /var/tmp/gaia-explorer-<commit>.tar.gz --sha256 <sha256>
```

Before anything is unpacked it checks the archive hash, then reads the member
list and refuses absolute paths, `..` components, links, device nodes, setuid or
sticky bits, members over 64 MiB, and any `.env`, `.venv`, `.git`,
`web/node_modules` or `__pycache__` entry; extraction runs with
`--no-same-owner --no-same-permissions` inside a `0700` directory. It requires
the four sentinels (`main.py`, `config/settings.py`, `src/api/server.py`,
`web/index.html`) and refuses an archive whose `requirements-lock.txt` differs
from the installed one: a dependency change is a deliberate step, never a side
effect of a code swap.

It then saves the current code (without `.venv`, `web/node_modules`, the data
directory or caches), stops the unit, synchronises with `rsync --delete` while
preserving those paths, restarts and replays the validation. If validation fails
it restores the saved tree, restarts, reports the state and exits non-zero; the
archive and the backup stay on disk either way. The runtime environment and the
catalogue are untouched by the swap.

`--rehearse --app <directory under /var/tmp>` performs the same file operations
with no systemd and no root, and refuses any other target, so the procedure can
be exercised against a copy of the deployed tree without approaching the
installed one. It was rehearsed on Linux ARM64 on 7 December 2026: a nominal
update, a forced validation failure whose rollback restored a byte-identical
tree that then started, seven hostile archives refused (absolute path, `..`,
symlink, hardlink, setuid, `.env`, `web/node_modules`), a wrong hash refused, a
modified lockfile refused, and a rehearsal aimed at `/opt/gaia-explorer/app`
refused.

The rollback removes only the unit and the route whose identity it verified —
any other unit or route is refused rather than deleted — and it keeps the
catalogue:

```bash
systemctl disable --now gaia-explorer.service
rm /etc/systemd/system/gaia-explorer.service
systemctl daemon-reload
# then remove the dedicated 8443 route from the front end
```

### Stopping it safely

The server belongs to the process that started it. Stop it with `Ctrl+C` in
that terminal first: uvicorn closes its listeners and the port is free at once.
Do not start a second instance on the same port; uvicorn fails to bind, and two
instances would append to the same log file.

If the terminal is gone, identify the process that owns the port and stop that
PID only:

```powershell
# Windows
Get-NetTCPConnection -State Listen -LocalPort 8000 | Select-Object OwningProcess
Stop-Process -Id <pid>
```

```bash
# Linux
ss -ltnp 'sport = :8000'
kill <pid>
```

Never stop by process name (`Stop-Process -Name python`, `pkill -f uvicorn`):
the pattern also matches unrelated processes, including the terminal that runs
the command. Stopping is safe for the data — the server only reads the
catalogue, and the only files it writes are the SIMBAD caches and its log.

## Running the tests

```powershell
# Python
python -m pytest -q

# JavaScript
Push-Location web
npm test
Pop-Location
```

Reference results at the current commit: **695 Python tests** and **331
JavaScript tests**, all passing; one POSIX-only test is skipped on Windows. The suites are offline: network calls and
filesystem writes are mocked, and `tests/test_offline.py` fails the run if the
offline path attempts either.

`npm test` also runs a syntax check of every `.js`/`.mjs` file first (the
`pretest` hook).

## Manual verification tools

`tools/` holds scripts that inspect an existing installation without writing,
plus two that build and restore a verified offline snapshot. They are not part
of the automated suite and are never run by the CI. See
[backup.md](backup.md) for the snapshot policy, the manifest format and the
restore procedure.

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

Two modules carried Windows-only assumptions; one is now portable in code, and
the other was never a blocker on a recent Python:

| Module | API | Consequence |
|---|---|---|
| `src/storage/acquisition_lock.py` | `msvcrt.locking` on Windows, `fcntl.flock` on POSIX | none since TF03-B: one primitive is imported per platform, with the same lock file and the same refusal |
| `src/storage/cache.py` | `Path.is_junction()` | none on Python 3.12+: the method exists on every platform and returns `False` outside Windows. Python 3.10 and earlier would raise `AttributeError` |

The storage root is configurable, so no code path contains a machine
directory. Both suites now also run on **Linux aarch64** (7 December 2026), the
POSIX branch of the acquisition lock included, so the portability claim covers
Windows and Linux aarch64. macOS remains untested and the CI still runs on
`windows-latest` only.

## Troubleshooting

| Symptom | Cause | Action |
|---|---|---|
| `Catalogue absent ou invalide` at startup | The expected Parquet file is missing | Run an acquisition, or set `GAIA_DATA_DIR` to the directory holding it |
| `Une autre acquisition GAIA est deja en cours` | Lock held by another process | Wait for it to finish; do not delete the lock file while a process runs |
| Port 8000 already in use | A previous server is still running | Stop the process that owns the port, by PID (see [Stopping it safely](#stopping-it-safely)) |
| `Service SIMBAD indisponible` | Both SIMBAD mirrors failed or are saturated | Retry later; offline name search returns `offline_unavailable` instead |
| `Journal serveur indisponible : ...` at startup | `<root>/logs/` is not writable | The server still starts; fix permissions or point `GAIA_DATA_DIR` at a writable directory |
