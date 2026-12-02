# GAIA Explorer

[![CI](https://github.com/HugoFanDastro/gaia-explorer/actions/workflows/ci.yml/badge.svg)](https://github.com/HugoFanDastro/gaia-explorer/actions/workflows/ci.yml)

An interactive, three-dimensional explorer of the stellar neighbourhood built
from the ESA **Gaia DR3** catalogue, with scientific tooling for kinematics,
distances and stellar encounters.

GAIA Explorer acquires a local subset of Gaia DR3 through ADQL/TAP, caches it
per HEALPix region, and serves it to a WebGL client that lets you navigate the
solar neighbourhood, inspect individual stars, plot the colour–magnitude
diagram, propagate positions through time and rank close encounters with the
Sun.

> **Status: research prototype, in development.** It is not a validated
> astrometric product. See [Limitations](#limitations) before drawing any
> scientific conclusion from its output.

## Scientific objectives

- Make a Gaia-derived stellar catalogue explorable in three dimensions without
  downloading the full release.
- Keep the acquisition reproducible and resumable, with an explicit and
  auditable selection function.
- Expose the derived quantities (distances, space velocities, propagated
  positions, encounters) together with the hypotheses behind them, rather than
  presenting them as measurements.
- Provide a maintainable base that can be adapted to future Gaia data releases.

## Features

Everything listed here exists in the code and is exercised by the test suite,
unless stated otherwise.

**Acquisition**

- Adaptive sky partition: HEALPix level 2 to 8, subdividing a region when it
  reaches the row limit or times out.
- Resumable cache with atomic writes, so an interrupted run never leaves a
  partial catalogue file.
- Recovery of a subdivided region from its cached children before any
  re-download.
- Duplicate detection at region and catalogue level, and scientific validation
  of every region before it is cached.
- Network resilience: request timeout, retries, circuit breaker, global request
  budget, bounded response size.
- Single-acquisition lock, so two runs cannot corrupt the cache.
- Offline mode that loads the local catalogue and performs no network access.
- Progress, throughput and remaining-time reporting during acquisition.

**Interface**

- WebGL 3D scene served locally (no CDN), with orbital and free-flight
  navigation.
- Source selection with a per-source panel (identifier, position, distance,
  parallax and its uncertainty, proper motions, radial velocity, magnitudes,
  colour index).
- Search by Gaia identifier or by astronomical name, the latter resolved
  through SIMBAD with a local cache.
- Interactive Hertzsprung–Russell diagram (`M_G` versus `BP − RP`) linked to the
  selection.
- Distance measurement between two points, including the Sun, with travel-time
  estimation at a configurable speed.
- Scientific filters: distance, absolute magnitude, colour index, parallax
  signal-to-noise, availability of proper motion and of radial velocity.
- Time control over ±100,000 years with stellar trajectories.
- Rankings of close encounters and of space velocities.

**API**

- Binary buffers (float32/uint8) for positions, colours, magnitudes,
  kinematics and scientific attributes.
- JSON records for individual sources, search, encounters and velocities.
- Catalogue generation header so a client cannot silently mix two catalogues.
- Security headers, loopback-only binding, allowlisted static assets.
- Centralized search input validation, bounded query length, Gaia identifier
  range checks, and rejection of control characters before cache or SIMBAD access.

## Architecture

```
main.py              acquisition / offline-loading CLI
config/              constants and storage root
src/catalogs/        TAP client, VOTable parsing, network resilience, SIMBAD
src/storage/         Parquet cache, split markers, quotas, locks, name index
src/science/         coordinates, kinematics, encounters, photometry, search
src/api/             FastAPI application and ranking routes
src/visualization/   legacy Plotly 3D map
web/                 Three.js interface (ES modules)
tests/, web/tests/   Python and JavaScript test suites
```

The server loads the catalogue into memory at startup, computes the science
products once, and serves immutable binary buffers to the browser. Details in
[docs/architecture.md](docs/architecture.md).

## Requirements

- Windows (only platform validated so far)
- Python 3.14.7 and pip 26.3
- Node.js 26.13.0 and npm 11.20.0
- About 700 MB of free disk space for the virtual environment, the client
  dependencies and a 100 pc catalogue

Dependencies are pinned in `requirements.txt`, `requirements-lock.txt`,
`web/package.json` and `web/package-lock.json`.

## Installation

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-lock.txt

Push-Location web
npm ci
Pop-Location
```

Full instructions, including troubleshooting and the log-path limitation, are
in [docs/installation.md](docs/installation.md).

## Storage configuration

Catalogues and caches are kept outside the repository. The root is resolved by
`config/settings.py`:

1. `GAIA_DATA_DIR`, if set to a non-blank value;
2. otherwise `C:\GAIA_Data` on Windows (`$HOME/GAIA_Data` elsewhere).

```powershell
$env:GAIA_DATA_DIR = "D:\astronomy\gaia"
```

The layout under the root (`raw/`, `processed/`, `cache/`, and `logs/` for the
server log) is created as needed. The three data sub-directories are created at
import time of the configuration module; the log directory is created when the
server starts. The log file follows the same root, so moving `GAIA_DATA_DIR`
moves the logs too. See [docs/data.md](docs/data.md).

## Acquiring data

```powershell
# full sky, 100 pc, without opening the legacy 3D map
python main.py --full-sky --radius 100 --no-map

# a 21-region sample, useful for a quick test
python main.py --radius 100 --no-map
```

Both commands contact the Gaia TAP service at Heidelberg. The result is written
to `<GAIA_DATA_DIR>/raw/gaia_dr3_full_sky_100pc.parquet`.

## Running the application

```powershell
python -m uvicorn src.api.server:app --host 127.0.0.1 --port 8000
```

Then open <http://127.0.0.1:8000/explorer/>.

The server binds to loopback only and is not designed to be exposed to a
network. Do not start a second instance on the same port.

## Using the interface

Once the scene is loaded, the tool panels provide:

| Tool | What it does |
|---|---|
| Search | Accepts a Gaia identifier (`1234…` or `Gaia DR3 1234…`) or an astronomical name; a name is resolved through the local cache, then SIMBAD |
| Source panel | Shows the physical attributes of the selected star, with `null` for values the catalogue does not provide |
| HR diagram | Plots `M_G` against `BP − RP` for the catalogue and highlights the current selection |
| Distance tool | Measures the distance between two chosen points or from the Sun, and estimates travel time at a given speed |
| Filters | Restrict the displayed set by distance, magnitude, colour, parallax S/N and data availability |
| Time control | Moves the epoch within ±100,000 years and draws trajectories for sources with usable kinematics |
| Rankings | Lists the closest encounters and the fastest stars, with the model assumptions stated |
| Stellar rendering | Adjusts the magnitude limit and the point size of the rendered stars |

Only stars with complete kinematics move in the time simulation by default;
partial kinematics are available on request and assume a zero radial velocity.

### Panel layout

The panels sit in two fixed rails and a bottom band instead of being scattered
over the scene: information and tools on the left, the selected source and the
rendering controls on the right, the time control across the bottom. The HR
diagram is bounded between the two rails and above the time band, so it can no
longer cover another panel and the time slider stays usable while it is open.
No stacking level was raised to obtain this: the panels are laid out in normal
flow inside their rails.

The layout was measured in the browser at **1366×768, 1440×900 and 1920×1080**:
at each size no panel overlaps another and every control answers the pointer.
On a 768-pixel-high window, opening the HR panel and the time band together
leaves the diagram about 150 px high; on taller windows it returns to its
natural size. See [docs/interface.md](docs/interface.md).

### Accessibility

The time slider, the HR canvas and the 3D canvas carry accessible names, the
scene has a text description for assistive technology, and keyboard focus is
visible on every control. The interface has **not** been audited against WCAG
and no conformance level is claimed; a WebGL scene cannot be made equivalent to
a textual description, and only the selected source and the diagram stats are
available in text.

## Tests

```powershell
python -m pytest -q          # Python
Push-Location web; npm test; Pop-Location   # JavaScript
```

At the current commit: **449 Python tests** and **256 JavaScript tests**, all
passing. The suites are offline — network access and filesystem writes are
mocked, and the offline test fails the run if either is attempted.

`tests/test_interface_structure.py` parses `web/index.html` and `web/explorer.js`
without a browser and locks the layout decisions: panels belong to their rail,
the rails neutralise inherited positioning, no z-index above 120 is introduced,
the HR diagram stays bounded, and the accessible names are present.

Read-only inspection scripts live in `tools/` and are not part of the suite:
`audit_cache`, `audit_catalogue_integrity` and `benchmark_kinematics`. See
[tools/README.md](tools/README.md).

## Scientific methods

A summary of what the code actually computes:

- **Selection:** Gaia DR3 `gaiadr3.gaia_source`, `parallax >= 1000/r` and
  `parallax_over_error >= 10`.
- **Partition:** HEALPix level 2–8 on the identifier range derived from the
  source identifier encoding, with adaptive subdivision.
- **Distances:** `d = 1000/ϖ` with ϖ in mas, giving pc.
- **Positions:** heliocentric ICRS Cartesian coordinates.
- **Velocities:** `v = v_r r̂ + (A μ_α*/ϖ) ê_α + (A μ_δ/ϖ) ê_δ`, with
  `A = 4.74047046 km/s`.
- **Propagation:** rectilinear uniform motion from epoch J2016.0.
- **Encounters:** analytic minimum of the distance to the Sun.
- **Photometry:** `M_G = m_G − 5 log10(d/10)`.
- **Precision:** float64 for computation, float32 buffers for the browser.

Formulas, units, constants, hypotheses and biases are documented in
[docs/science.md](docs/science.md). The HTTP interface is described in
[docs/api.md](docs/api.md), data provenance and licensing in
[docs/data.md](docs/data.md).

## Limitations

These are properties of the current implementation, not future work items:

- **No uncertainty propagation.** Distances, velocities, propagated positions
  and encounter parameters are point estimates. The API reports
  `"uncertainties_propagated": false`.
- **Distances are a first-order parallax inversion** (`1000/ϖ`), biased at low
  signal-to-noise. The S/N cut reduces but does not remove the bias.
- **Truncation bias.** Selecting on measured parallax biases the retained
  sample towards overestimated parallaxes.
- **54.4 % of the reference catalogue has no radial velocity**, so their
  propagated positions assume a zero radial velocity.
- **Rectilinear motion only** over ±100,000 years: no Galactic acceleration,
  no gravitational interactions.
- **No extinction or reddening correction**, so the colour–magnitude diagram is
  a raw observational diagram.
- **Illustrative stellar colours**, not a calibrated rendering.
- **Untrusted individual quality.** Gaia quality indicators such as `ruwe` are
  not yet used.
- **Windows only.** Two modules use Windows-specific APIs (`msvcrt`,
  `Path.is_junction`); no cross-platform fallback exists yet.
- **Single-machine, single-user server.** All data is held in RAM; the design
  targets a 100 pc catalogue, not the full release.
- **Interface validation is partial.** It was inspected on 1 December 2026
  against a synthetic 4,200-source catalogue: search by identifier, source
  panel, HR diagram, time control, encounter rankings and the error paths were
  exercised in a real browser, at 1366×768, 1440×900 and 1920×1080. The four
  panel collisions reported by the first audit are fixed and the geometry was
  re-measured at each size. No accessibility audit has been performed, and no
  WCAG conformance is claimed. Intermediate window sizes, other browsers than
  the packaged Chromium and high-DPI scaling were not examined.

## Roadmap

1. Scientific audit of the DR3 pipeline — closed with reservations.
2. Technical audit — closed.
3. Verified offline backup — done.
4. Repository perimeter and first versioned baseline — done.
5. Public documentation (this file and `docs/`) — done.
6. Governance and automation: contribution guide, citation metadata, MIT
   licence, secret scanning and a Windows CI workflow — done. The first CI run
   on GitHub passed on 1 December 2026.
7. Scientific and technical corrections (uncertainty propagation, quality
   indicators, portability).
8. Adaptation to Gaia DR4.
9. Visual design pass. The panel collisions found on 1 December 2026 were
   corrected by a layout change (mission G08-B); the design pass itself is
   still open.
10. Final validation and publication.

**Gaia DR4** is announced by ESA for **2 December 2026, 12:00 CET**. It is not
used by this project: `config/settings.py` refuses any release other than
`DR3`. The identifier encoding, the available columns and the selection
thresholds must be re-verified against the DR4 data model before any migration.

## Data terms of use

The software and the data have **separate** legal regimes. The repository is
MIT-licensed, but that licence covers the software only: it grants no right
over the astronomical data.

- **Gaia data** are distributed by ESA under **CC BY-NC 3.0 IGO**: attribution
  is mandatory and commercial use requires prior authorisation. Catalogue
  files, caches and extracts are therefore **not** distributed with this
  software and must not be committed.
- **SIMBAD**, operated at CDS Strasbourg, is used for name resolution; it
  requests citation of Wenger et al. (2000).

Required acknowledgement when using this software with Gaia data:

> This work has made use of data from the European Space Agency (ESA) mission
> Gaia (<https://www.cosmos.esa.int/gaia>), processed by the Gaia Data
> Processing and Analysis Consortium (DPAC,
> <https://www.cosmos.esa.int/web/gaia/dpac/consortium>). Funding for the DPAC
> has been provided by national institutions, in particular the institutions
> participating in the Gaia Multilateral Agreement.

Details, links and the redistribution rules are in [docs/data.md](docs/data.md).

## Contributing and citation

[CONTRIBUTING.md](CONTRIBUTING.md) describes the development installation, code
conventions, testing, commit policy, confidentiality rules and the current
compatibility limits. [CITATION.cff](CITATION.cff) carries the citation
metadata; it deliberately declares no version, DOI or release date, because
nothing has been published yet.

Secret scanning is configured in `.gitleaks.toml`, and
`.github/workflows/ci.yml` runs a Windows CI covering both suites plus a
full-history and working-tree secret scan. It is executed on GitHub — see the
[CI runs](https://github.com/HugoFanDastro/gaia-explorer/actions/workflows/ci.yml) — and passes on `main`. GitHub's own
secret scanning and push protection require GitHub Secret Protection for a
repository became public on 1 December 2026, so GitHub's own secret
scanning, push protection and Dependabot alerts are enabled as well; the
gitleaks job stays the control that runs on every push.

Because the repository is public, every push is a publication: a commit that
exposes a secret, a personal path or private data cannot be withdrawn by
rewriting history. See [CONTRIBUTING.md](CONTRIBUTING.md).

Dependency updates are proposed monthly by Dependabot
(`.github/dependabot.yml`) for `pip`, `npm` and GitHub Actions, grouped and
with major versions excluded: an exact pin is only moved by hand, after the
suites and the catalogue audit.

## Licence

The original GAIA Explorer code is released under the **MIT licence**
(Copyright (c) 2026 Hugo_fan_dastro); see [LICENSE](LICENSE).

Four distinct regimes apply and must not be confused:

| Element | Terms |
|---|---|
| Original code (`src/`, `web/`, `tests/`, `tools/`, `config/`, documentation) | **MIT** |
| Third-party dependencies | Their own licences, all permissive: BSD-3-Clause (numpy, pandas, astropy, astroquery, scipy, uvicorn, httpx2, pyvo), MIT (plotly, pytest, fastapi), Apache-2.0 (pyarrow, requests), MPL-2.0 (certifi). `pip` and `npm` install them and nothing is vendored. three.js is the exception that matters: the local server sends its files to the browser, so its MIT notice is reproduced in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and served at `/vendor/three/LICENSE` |
| Gaia data | **CC BY-NC 3.0 IGO** (ESA) — not covered by the MIT licence and not distributed here |
| SIMBAD | Free service under **ODbL** (CDS Strasbourg) — queried at run time, not redistributed |

The MIT licence covers only what the copyright holder wrote. It grants no right
over the Gaia catalogue, over SIMBAD content, or over the dependencies the
project declares.

## Author

Hugo_fan_dastro — <https://github.com/HugoFanDastro>
