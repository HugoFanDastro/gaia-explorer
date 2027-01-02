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
- Camera and **absolute epoch** kept across a release or profile change, which
  reloads the page; only an explicit reset moves the camera.
- Rankings of close encounters and of space velocities.
- HDR accumulation (`RGBA16F`) in exploration mode, with a selectable luminance
  curve (linear, Reinhard, Reinhard-white, logarithmic, filmic, shoulder) and an
explicit fallback to the direct path.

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
python -m uvicorn src.api.server:app --host 127.0.0.1 --port 8000 --no-server-header
```

Then open <http://127.0.0.1:8000/explorer/>. `/api/metadata` answers `200` only
once the catalogue is loaded, so it doubles as a readiness probe.

The server binds to loopback only and is not designed to be exposed to a
network. Do not start a second instance on the same port. Stop it with `Ctrl+C`
in the terminal that started it; if that terminal is lost, stop the process
that owns the port, by PID and never by name —
[docs/installation.md](docs/installation.md) gives both commands.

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

The same tools are reachable from the vertical rail, with `E` (star sheet),
`H` (HR diagram), `S` (scientific filters), `M` (measures), `C` (rankings),
`R` (render settings) and `T` (timeline); `/` focuses the search field. `F`
enters **immersive mode**, a full free-flight exploration in which the interface
stays hidden until `Échap` — pointer movement never brings it back. Single-letter
shortcuts are inactive outside orbital navigation, so `WASD`, `Space` and
`Shift` keep their free-flight meaning.

The render settings also hold the two optional aids: an auto-rotation that stops
for good on any selection, measure or manual camera input, and a night-vision
palette that is explicitly a display mode, not a colour mapping. Neither is
applied by default, and both are refused when the system asks for reduced
motion.

Display settings are remembered across reloads and browser restarts: rendering
variant, typographic profile, selection sphere, dynamic luminosity, exposure,
magnitude limit, night vision and distance references. They are validated on
load, so a damaged value falls back to its default instead of breaking the
scene. Scientific filters stay temporary, and auto-rotation is never restored,
because it must not restart a camera movement on its own.

### Names, aliases and designations

The search accepts a Gaia identifier, a common name, a documented alias, or any
identifier SIMBAD has already attached to a source of the local catalogue:
`Proxima du Centaure`, `alpha centauri c`, `GJ 551` and `HIP 70890` all reach
Gaia DR3 5853498713190525696. Names resolved once are cached locally and keep
working offline; anything not cached requires SIMBAD and is never guessed. When
a query matches several sources, the interface offers explicit suggestions
instead of choosing one by itself.

The star sheet uses the usual name as its title and adds a « Désignations et
identifiants » section listing every label SIMBAD returned for that exact Gaia
identifier — names, Hipparcos, Henry Draper, Gliese–Jahreiss, variable star,
2MASS and specialised catalogues — each one copyable. The list is what SIMBAD
indexes, not a claim of universal completeness: the provider, the retrieval date
and the cache state are displayed, and a source without a cached entry is never
presented as having no designation at all.

### Rendering and typography variants

The render settings offer four star-rendering variants — *Référence* (the
previous rendering, kept as is for comparison), *Observatoire* (very fine stars,
tight cores, short halos, deep background), *Espace naturel* (large soft cores,
long halo, no diffraction spikes) and *Cinématographique* (crisp cores, broad
warm veil, discrete spikes, vignetted background) — plus three typographic
profiles. All switch live: same point cloud, same camera, same selection, no
reload. *Référence* stays the default so no new rendering is imposed before the
owner's choice.

The variants differ by more than a few coefficients: the response curve that
turns an apparent magnitude into a displayed brightness, the law that turns that
brightness into a size, the radial profile of the core and of the halo (gaussian
or power law), the treatment of the brightest sources (bloom, diffraction
spikes) and the sky background. The displayed size and brightness are
illustrative, never a physical diameter; BP−RP colours and Gaia magnitudes are
untouched. See [docs/interface.md](docs/interface.md) for the parameter table.

The selection marker is a thin amber cross with a cleared centre: four
straight branches, no circle, no halo, no fill. Its annotation is attached by
a hairline. The wireframe sphere is optional in the render settings, so the
cross alone can be compared with the cross plus a discreet sphere; its radius
is bounded in screen pixels and the sphere sits in the gap of the cross
without covering it.

### Panel layout

The interface follows the validated “Atlas de nuit” art direction
([docs/interface.md](docs/interface.md)): brand and catalogue indicators in the
top corners, the search bar and the active-filter chips in the middle, a
vertical tool rail on the left, the HR diagram docked beside it, the contextual
inspector on the right, and the navigation HUD with the graduated timeline
across the bottom.

The height of the bottom bar is measured at run time, so the two side columns
always stop just above it: opening the timeline never covers a panel and the
slider stays usable while the diagram is open. No stacking level was raised to
obtain this; the highest `z-index` in the page is 120.

Measured in the browser on the full catalogue with the HR diagram, the inspector
and the timeline open: no panel overlaps another at **1366×768** (HR plot
486×334) or **1920×1080** (542×373), and the document does not scroll. See
[docs/interface.md](docs/interface.md) for the numbers, the four behavioural
corrections and the remaining manual checks.

### Accessibility

The time slider, the HR canvas and the 3D canvas carry accessible names, the
scene has a text description for assistive technology, the rail buttons expose
`aria-pressed`, switches are real checkboxes and the search status is an
`aria-live` region. Keyboard focus is visible on every control, `Échap` always
has an effect, and `prefers-reduced-motion` removes the animations instead of
only shortening them.

The interface has **not** been audited against WCAG and no conformance level is
claimed; a WebGL scene cannot be made equivalent to a textual description, and
only the selected source and the diagram stats are available in text.

## Tests

```powershell
python -m pytest -q          # Python
Push-Location web; npm test; Pop-Location   # JavaScript
```

At the current commit: **719 Python tests** and **331 JavaScript tests**. All
pass. On Windows one of them — the POSIX branch of the acquisition lock — is
skipped and reported as such (718 passed, 1 skipped); on Linux aarch64 all 719
run, and the JavaScript suite and the 42-file syntax check pass unchanged
(7 December 2026, `docs/installation.md`). The suites are offline — network access and filesystem writes are
mocked, and the offline test fails the run if either is attempted.

`tests/test_interface_structure.py` parses `web/index.html`, `web/atlas.css`, the
controllers and the server without a browser and locks the interface decisions:
palette and self-hosted fonts, no remote resource, the importmap hash that the
CSP pins, the rail tools and inspector sections, the measured column offsets, a
`z-index` ceiling of 120, no dynamic HTML sink and no expensive CSS effect above
the canvas. `web/tests/camera_autopilot.test.mjs` covers the interruption rules
of the automatic camera (`docs/interface.md`, sections DA-R02 and DA-R03).

Operational scripts live in `tools/` and are not part of the suite. Three inspect
an installation without writing (`audit_cache`, `audit_catalogue_integrity`,
`benchmark_kinematics`); two build and restore a verified offline snapshot
(`backup_snapshot`, `restore_snapshot`). See [tools/README.md](tools/README.md)
and [docs/backup.md](docs/backup.md).

## Measured performance

Measured by the owner on 6 December 2026 on a Lenovo Yoga (Core Ultra 7 258V,
32 GB, Intel Arc 140V), Edge with WebGL2, 1912×948 CSS pixels, device pixel
ratio 1, 60 Hz display, 372 226 Gaia DR3 sources, reference graphics profile.
These are manual observations, reported as transmitted: they were not
reproduced independently here, and the GPU headroom they suggest is unknown.

- **Frame rate:** 60.00 mean FPS in all six scenarios (rest, automatic
  rotation, time simulation, dynamic filtering, filtering with the HR diagram,
  filters and HR together), computed from 10 805 `requestAnimationFrame`
  intervals over 180.10 s. P95 between 16.8 and 16.9 ms, worst interval 19.9 ms,
  none above 50 ms — a callback rate, not GPU time.
- **Load:** last API response at 405 ms with a warm browser cache and 450 ms
  with an empty one, measured from the start of the navigation (five samples
  each). In the separate Edge trace: LCP 140 ms, CLS 0.04, scripting 359 ms.

The API answers with `no-store`, so the two load figures differ only by the
cached HTML, CSS and modules, not by the catalogue; the instant at which the
scene became usable was not timed; only the reference rendering profile was
measured, and no other machine has been. The procedure, the raw samples and the
full list of limits are in [docs/benchmarks.md](docs/benchmarks.md).

## Backup and restoration

Two generic tools cover operational continuity: `backup_snapshot` writes a
timestamped copy of the project and of the data root with a SHA-256 manifest,
and `restore_snapshot` verifies that copy, extracts it into an empty directory
and checks the result. Policy, manifest format and stages are in
[docs/backup.md](docs/backup.md).

The full cycle was run on 7 December 2026: a snapshot of 1 080 files
(82 291 460 bytes) at commit `4a413bc`, verified with no missing, extra or
corrupted entry, then restored into an independent directory. `git fsck` was
clean, the HEAD was identical, the dependencies were rebuilt, and the restored
server answered on a local port with 372 226 sources and source 0
`18510969743939072`.

That is one verified recovery point on one machine. The snapshot covers commit
`4a413bc` only, rebuilding the dependencies needs network access, the restored
interface was checked through the API and its assets rather than in a browser
session, and no restore has been attempted on a second machine — so it is not a
guarantee against every form of data loss.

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
[docs/science.md](docs/science.md). The astrometric origin of the DR4
solutions, the eleven DR3/DR4 pairs and the dense-cell study are in
[docs/dr4_06.md](docs/dr4_06.md); the origin filter, the experimental Source
Environment profile, the faint-star readability work and the density mode are
in [docs/dr4_07.md](docs/dr4_07.md); the DR4-08 consolidation — panel
ergonomics, four distinct counts, exploration and reference rendering, real cell
areas for the density map, prepared-state cache and the browser validation — is
in [docs/dr4_08.md](docs/dr4_08.md). The DR4-10 scientific investigation —
DR4-10-A: provenance audit, data inventory and pre-registered protocol; then
DR4-10-B: synthetic validation, HEALPix maps, detection, 3-D geometry,
controls and astrometry; phases C–E not started — is in
[docs/dr4_10.md](docs/dr4_10.md) and [docs/dr4_10b.md](docs/dr4_10b.md).
The HTTP interface is described in
[docs/api.md](docs/api.md), data provenance and licensing in
[docs/data.md](docs/data.md). Acquisition journals, verified manifests,
statistics, benchmarks and the storage layout are described in
[docs/observability.md](docs/observability.md); the planned missions are listed
in [docs/roadmap.md](docs/roadmap.md).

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
- **Windows and Linux aarch64 validated only.** Windows is the development
  platform and the CI target; both suites also ran on Linux aarch64 on
  7 December 2026 (see [Linux (aarch64)](docs/installation.md#linux-aarch64)).
  The acquisition lock uses `msvcrt` on Windows and `fcntl.flock` on POSIX, and
  `Path.is_junction()` exists on every platform from Python 3.12. macOS is
  untested, and no real acquisition has been performed on Linux.
- **Single-machine, single-user server.** All data is held in RAM; the design
  targets a 100 pc catalogue, not the full release.
- **Interface validation is partial.** The layout was first checked on
  1 December 2026 against a synthetic 4,200-source catalogue at 1366×768,
  1440×900 and 1920×1080, and the interaction was later driven on the real
  372,226-source catalogue: search, source sheet, HR diagram, time control,
  filters, rankings and the selection marker were exercised in a real browser
  during the design passes, and the frame rate was measured on the owner's
  laptop (see [Measured performance](#measured-performance)). No accessibility
  audit has been performed and no WCAG conformance is claimed; browsers other
  than the packaged Chromium and high-DPI scaling were not examined.

## Roadmap

1. Scientific audit of the DR3 pipeline — closed with reservations.
2. Technical audit — closed.
3. Offline backups — done. Snapshot no. 15 (7 December 2026) covers commit
   `4a413bc` with 1 080 files and a verified SHA-256 manifest, and a full
   restore into an independent directory was checked end to end
   ([docs/backup.md](docs/backup.md)).
4. Repository perimeter and first versioned baseline — done.
5. Public documentation (this file and `docs/`) — done.
6. Governance and automation: contribution guide, citation metadata, MIT
   licence, secret scanning and a Windows CI workflow — done, and the workflow
   has run green on `main` since 1 December 2026.
7. Scientific and technical corrections (uncertainty propagation, quality
   indicators, portability). The acquisition lock is portable in code since
   TF03-B, and its POSIX branch runs on Linux since the Linux validation.
8. Hardware measurement (TF02) — closed for the owner's laptop: 60 FPS in the
   six scenarios, within the limits stated in
   [docs/benchmarks.md](docs/benchmarks.md).
9. Visual design pass — closed. The art direction is validated by the owner,
   the panel collisions are fixed and the selection marker was reworked (DA11).
10. Adaptation to Gaia DR4.
11. Autonomous operation and restoration (TF03) — closed for the validated
    Windows perimeter: audit, documentation corrections, portable acquisition
    lock, verified snapshot and a tested restore. The Linux validation is done;
    the deployment procedure there remains open.
12. Final validation and publication — blocked until `requirements-lock.txt`
    closes the cross-platform gap left by the five Linux-only distributions of
    `keyring` (see [Linux (aarch64)](docs/installation.md#linux-aarch64)).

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
