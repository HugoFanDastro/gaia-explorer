# Contributing to GAIA Explorer

Thanks for considering a contribution. This document describes how the project
is built, tested and reviewed, and what a change is expected to include.

> **Status.** The project is a research prototype under active development. The
> original code is released under the MIT licence (see [LICENSE](LICENSE)),
> which covers no astronomical data: please open an issue before starting
> substantial work.

## Development installation

Requirements, validated on Windows 10/11 only:

- Python 3.14.x (3.14.7 is the reference interpreter)
- Node.js 26.x (26.13.0 is the reference) with npm 11.x
- About 700 MB of free disk space

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1

python -m pip install -r requirements-lock.txt

Push-Location web
npm ci
Pop-Location
```

`requirements-lock.txt` pins every dependency, including transitive ones. If
you change `requirements.txt`, regenerate the lock with
`python -m pip freeze` in a clean environment and say so in the pull request;
never upgrade a dependency as a side effect of an unrelated change.

Store catalogues outside the repository with `GAIA_DATA_DIR` (see
[docs/data.md](docs/data.md)). Never commit a catalogue, a cache file or a log.

## Code conventions

- Python: 4 spaces, no formatter is enforced; keep the existing layout and
  naming style of the module you are editing.
- JavaScript: ES modules, 2 spaces, no build step, no framework.
- Comments and user-facing messages are in French; public documentation is in
  English. Keep the two consistent with the surrounding file.
- No new runtime dependency without a justification in the pull request and a
  regenerated lock file.
- Prefer editing an existing module over adding a new one.

## Tests

```powershell
python -m pytest -q                        # Python
Push-Location web; npm test; Pop-Location  # JavaScript
```

Both suites must pass before a change is proposed. They are offline by design:
network access and filesystem writes outside `tmp_path` make
`tests/test_offline.py` fail. Keep it that way — mock the network, never call
it.

Manual inspection tools live in `tools/` and are not part of the suite; see
[tools/README.md](tools/README.md). Offline tests for their logic are in
`tests/test_tools.py`.

## Scientific documentation

Any change that affects a computed quantity must update
[docs/science.md](docs/science.md) in the same change:

- the formula, with its variables and units;
- the constants used and their values;
- the hypotheses, and what would invalidate them;
- the difference between a model hypothesis, an implementation choice and a
  validated result.

Do not add a threshold without documenting where it comes from. If the
justification is not known, say so explicitly instead of inventing one. Do not
state a performance figure you have not measured, and do not claim a
compatibility you have not tested.

## Commit policy

- Conventional Commits, in English: `feat:`, `fix:`, `docs:`, `test:`,
  `chore:`, `refactor:`.
- One commit per coherent change. Stage files explicitly — `git add .` is not
  accepted.
- Never commit generated reports, environment directories, catalogues,
  caches, logs or secrets.
- Do not rewrite published history, and never force-push.
- The project is synchronised with the public repository
  <https://github.com/HugoFanDastro/gaia-explorer>. Push only validated commits to `main` and
  check the CI run of the pushed commit. The repository is public since
  1 December 2026: every push is a public, effectively irreversible
  publication, and a commit that exposes a secret or private data cannot
  be withdrawn by rewriting history.

## Confidentiality

Before every commit, scan for secrets:

```powershell
gitleaks git --staged --redact --config .gitleaks.toml .
gitleaks git --redact --config .gitleaks.toml .     # full history
```

Gitleaks is configured in `.gitleaks.toml`; installed virtual environments and
`node_modules` are excluded because their test fixtures trigger generic rules.
A finding in project code blocks the commit until it is resolved.

Never commit: credentials, tokens, personal paths, machine identifiers, private
configuration, internal planning documents or audit reports. If you spot a
secret that was already committed, report it privately instead of opening an
issue that quotes it.

## Astronomical data

The software and the data have separate legal regimes.

- Gaia data are distributed by ESA under **CC BY-NC 3.0 IGO**: attribution is
  mandatory and commercial use requires authorisation. Catalogue files and
  derived extracts are therefore **never** committed and never redistributed
  with the code.
- SIMBAD, used for name resolution, requests citation of Wenger et al. (2000).
- Keep the acknowledgement block of [docs/data.md](docs/data.md) when you
  publish a figure produced with Gaia data.

## Scientific and technical contributions

Both are welcome, with different expectations.

**Scientific** (selection function, formulas, bias analysis, validation
against an independent catalogue): describe the method, the data used and the
expected effect; state what is verified and what is not. A result that
contradicts the current documentation is valuable — say so plainly.

**Technical** (performance, portability, interface, robustness): include the
measurement behind any performance claim, and keep the change reversible. Do
not restructure the science layer for style reasons.

## Current compatibility limits

- **Windows and Linux aarch64 validated.** Windows is the development platform
  and the CI target; both suites also ran on Linux aarch64 on 7 December 2026
  (see [docs/installation.md](docs/installation.md#linux-aarch64)). The
  acquisition lock uses `msvcrt` on Windows and `fcntl.flock` on POSIX
  (`src/storage/acquisition_lock.py`); `Path.is_junction()` in
  `src/storage/cache.py` exists on every platform from Python 3.12. macOS is
  untested; a report of both suites there is welcome, with its output.
- **Python 3.14 only** is validated.
- **Gaia DR3 only.** `config/settings.py` refuses any other release.
- **No uncertainty propagation**, no extinction correction, rectilinear motion
  only. See the limitations section of the README.
- The interface has not been validated for accessibility.

## Reporting a problem

Describe the command, the expected behaviour and the actual behaviour. Include
the Python and Node versions. Do not attach a catalogue file or a log
containing personal paths — reduce the case to a synthetic example if you can.
