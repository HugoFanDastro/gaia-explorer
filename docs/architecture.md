# Architecture

This document describes how GAIA Explorer is actually built. It reflects the
code at the current commit, not a target design.

## Runtime topology

GAIA Explorer is a single-machine application composed of three pieces:

| Piece | Technology | Role |
|---|---|---|
| Acquisition CLI | Python (`main.py`) | Queries the Gaia TAP service, builds the catalogue, writes the cache |
| API server | FastAPI + uvicorn | Loads the catalogue into RAM, computes science products, serves binary buffers and the web interface |
| Web client | Three.js (ES modules) | Renders the 3D scene, runs the interactive tools in the browser |

The browser never talks to the Gaia archive. All remote astronomy access
happens server-side or in the acquisition CLI.

## Repository layout

```
main.py                        Acquisition / offline-loading CLI
config/settings.py             Global constants and storage root resolution
config/logging_config.py       File log resolution, aligned on the storage root
config/uvicorn_logging.json    Console-only log template (holds no machine path)
src/catalogs/gaia.py           Acquisition orchestration, subdivision, recovery
src/catalogs/tap.py            VOTable parsing and TAP status handling
src/catalogs/network.py        Circuit breaker, request budget, bounded reads
src/catalogs/simbad.py         Name resolution and identifier lookup through astroquery/SIMBAD
src/science/designations.py    Gaia identifier -> labelled designation list, ordered
src/science/name_aliases.py    Curated French and composite name aliases
src/science/name_normalization.py  Folding of case, accents, apostrophes and articles
src/storage/cache.py           Atomic Parquet writes, split markers, quotas
src/storage/cache_keys.py      Canonical radius key
src/storage/acquisition_lock.py  Exclusive acquisition lock (msvcrt on Windows, fcntl on POSIX)
src/storage/name_cache.py      JSON index of resolved names
src/storage/designation_cache.py  JSON cache of designation lists per Gaia identifier
src/science/coordinates.py     RA/Dec/parallax to Cartesian XYZ
src/science/kinematics.py      Velocity vectors, propagation, closest approach
src/science/encounters.py      Encounter and velocity rankings
src/science/photometry.py      Absolute magnitude and stellar colours
src/science/search.py          Search by Gaia identifier
src/science/name_search.py     Name to identifier resolution pipeline
src/science/name_suggestions.py  Local ranked autocompletion over caches and aliases
src/science/search_validation.py  Shared search input validation and identifier bounds
src/science/source_details.py  Serialisable per-source record
src/science/validation.py      Scientific validation of a HEALPix region
src/api/server.py              FastAPI application, binary buffers, security headers
src/api/rankings.py            /api/encounters and /api/velocities
src/visualization/map3d.py     Legacy Plotly 3D map used by main.py
web/                           Three.js interface (ES modules + index.html)
web/index.html                 Atlas shell markup (one inline icon sprite)
web/atlas.css                  Design system: tokens, local fonts, components
web/atlas_shell.js             UI state: rail, panels, chips, timeline, immersive
web/camera_autopilot.js        Camera transitions and auto-rotation (DOM-free)
web/distance_rings.js          Distance references in the catalogue XZ plane
web/picking.js                 Screen index and candidate ranking for star selection (DOM-free)
web/star_annotation.js         Star annotation overlay (one projection per frame)
web/scene_scale.js             Pixels -> world conversion, bounded marker sizes (DOM-free)
web/graphics_preferences.js    Persisted graphics settings, validation and fallback (DOM-free)
web/density_state.js           Persisted density mode and per-mode locked bounds (DOM-free)
web/stellar_profiles.js        The four rendering variants as plain numbers (DOM-free)
web/fonts/                     Self-hosted woff2 subsets and their OFL notices
tests/                         pytest suite
web/tests/                     Node test suite
tools/                         Manual, read-only verification tools
.github/workflows/ci.yml       Windows CI: Python, JavaScript and secret scan
.gitleaks.toml                 Secret scan configuration
CONTRIBUTING.md                Contribution guide
CITATION.cff                   Citation metadata
```

`docs/internal/` exists on some machines but is excluded from version control.

## Data flow

### 1. Acquisition (CLI)

```
main.py
  -> acquisition_lock()             exclusive lock on <data>/acquisition.lock
  -> cleanup_acquisition_temporary_files()
  -> fetch_nearby_stars()
       -> fetch_region(pixel, level)  for each HEALPix region
            -> cache hit?             return from disk
            -> recover_cached_subtree()  rebuild from fully cached children
            -> ADQL query            TAP /sync, bounded read, VOTable parsing
            -> validate_region()     scientific checks
            -> save_cache()          atomic Parquet write
  -> save_cache()                   <data>/raw/gaia_dr3_full_sky_100pc.parquet
```

### 2. Server startup

```
lifespan()
  -> configure_uvicorn_file_logging()  <root>/logs/uvicorn.log
  -> load_cache(catalogue)          Parquet + schema and duplicate checks
  -> build_catalogue()              coordinates, photometry, kinematics,
                                    then the five contiguous buffers
  -> prepare_streams()              gzip + SHA-256, once per stream, parallel
  -> compute_generation()           id derived from the five content digests
  -> streams in app.state           raw and compressed bytes, per generation
  -> SourceSearch, NameCache, SimbadResolver
```

### 3. Browser

```
index.html
  -> explorer.js                    scene, renderer
  -> fetch /api/metadata            generation, counts, stream table
  -> fetch core streams             positions, colours, magnitudes,
                                    with byte progress and SHA-256 check
  -> geometry, material, render     first image, before any science tool
                                    exists: the camera is already live
  -> fetch deferred streams         kinematics, scientific attributes
  -> modules                        navigation, selection, HR diagram,
                                    distance tool, filters, time control,
                                    trajectories, rankings, search
  -> atlas_shell                    rail, panels, chips, timeline, immersive
  -> camera_autopilot               fly-to transitions, optional auto-rotation
```

Three.js is served from `/vendor/three/` by the API; the client has no CDN
dependency.

### Interface layout

`web/index.html` is the shell of the validated “Atlas de nuit” art direction,
`web/atlas.css` carries the whole design system, and `web/atlas_shell.js` owns
every visual state. The regions are fixed and sized from tokens:

```
#brand  #badge        brand and catalogue indicators, top corners
#search               search field, offline toggle, status, active filter chips
#rail                 seven tool buttons, 52 px wide, from y = 84
#hr-panel             HR diagram, left column below the search card
#insp                 inspector: star sheet, filters, measures, rankings,
                      render settings
#bottom               navigation HUD and graduated timeline, measured at run time
```

Two measured variables keep the columns apart: `--bh` (height of the bottom bar
plus a gutter) and `--search-bottom` (bottom edge of the search card). Both are
published from `getBoundingClientRect()` by `atlas_shell.js` and refreshed with
a `ResizeObserver`, so a taller timeline or a new chip row pushes the panels
instead of covering them. No stacking level was raised for this: the highest
`z-index` in the page is 120, and no blur, `backdrop-filter` or CSS filter sits
above the canvas.

The shell is also the single source of truth for what is open: rail
`aria-pressed` states, panel visibility classes, immersive mode, the escape key
and the single-letter shortcuts. Modules expose `setVisible()` and never toggle
another module's panel. Camera transitions (the centring action and the rail's
“view” buttons) go through `camera_autopilot.js`, which is DOM-free and covered
by `web/tests/camera_autopilot.test.mjs`.

The HR canvas keeps its 640:440 ratio by capping its width against the available
height, not by clamping the height. Below 760 px the rail becomes a bottom bar
and the panels become sheets; no source is dropped for layout reasons.

Details, the component mapping, the four owner corrections, the measured
geometry at 1366×768 and 1920×1080, the accessible names and the remaining
limitations are in [interface.md](interface.md).

### View state across a reload (DR4-09-B)

A release or profile change reloads the page, because the server rebuilds the
catalogue and every buffer. The camera and the epoch live only in memory, so
they were lost. `web/view_state.js` (DOM-free, tested in
`web/tests/view_state.test.mjs`) captures the camera, the pivot, the field of
view, the render mode and the flight speed, serialises them as a versioned
record, and writes it to `sessionStorage` (`gaia.view-state`, version 2) on
`pagehide`. `explorer.js` reads it before the first frame and applies it, so
the first presented image is already at the previous pose.

The timeline stores the **absolute Julian year**, never the slider offset: the
reference epoch belongs to the catalogue (J2016.0 for DR3, J2017.5 for DR4), and
`epochDeltaFor` recomputes the offset after the reload. An epoch outside the
horizon of the new catalogue is clamped and reported in `#time-adaptation`.

### HDR path (DR4-09-B)

`web/hdr_pipeline.js` draws the scene into an `RGBA16F` render target and
applies one full-screen pass through `web/tone_mapping.js`, in exploration
mode only. In photometric reference mode, or when the float target is not
drawable (WebGL 1, no `EXT_color_buffer_float`), the pipeline reports
`path: "direct"` with its reason and the scene is drawn straight to the
canvas. The operator is a preference (`gaia.tone-mapping`, default `filmic`).

## Binary protocol

All large arrays travel as raw little-endian bytes with sizes and dtypes
announced in `/api/metadata` (`binary_protocol_version: 1`).

| Endpoint | Layout | dtype | Elements per source |
|---|---|---|---|
| `/api/positions` | x, y, z | float32 LE | 3 |
| `/api/colors` | r, g, b | uint8 | 3 |
| `/api/magnitudes` | absolute G magnitude | float32 LE | 1 |
| `/api/kinematics` | vx, vy, vz (pc/yr), motion_status | float32 LE | 4 |
| `/api/scientific` | distance_pc, bp_rp, parallax_snr, proper_motion_available, radial_velocity_available | float32 LE | 5 |

`motion_status` is encoded as a float in the kinematic buffer and carries the
integer values 0 (unavailable), 1 (partial) and 2 (complete).

### Catalogue delivery: compression, generation and cache

On the 372 226-source catalogue the five buffers weigh 20.47 MB together
(19.52 MiB). They are prepared once per process, at startup, and never again:

- **Compression.** Each buffer is gzip-encoded once with `zlib` level 6
  (15.10 MB for the whole catalogue in 0.42 s; level 9 reaches 14.94 MB and
  costs 0.90 s, which is not worth half a second of startup). The compressed and
  raw forms are both kept, so a client that does not accept gzip still gets the
  bytes. Compression is lossless: the decompressed payload is byte-identical to
  the buffer, which the per-stream SHA-256 proves.
- **Generation.** `catalogue_generation` is no longer a random id: it is a
  SHA-256 of the five content digests, salted with the protocol version, a
  derivation version, the release and the radius. It is stable across restarts
  for an identical catalogue (so a browser cache survives a server restart) and
  different as soon as one served byte changes (new catalogue, new science
  derivation, new protocol).
- **Cache.** The five streams are served from
  `/api/catalogue/{generation}/{stream}` with
  `Cache-Control: private, max-age=604800, immutable`. A warm reload therefore
  transfers the metadata (2.3 KB) and nothing else. A rebuilt catalogue changes
  the generation, hence the URL, and is never mixed with cached bytes from the
  previous one: the client also refuses a response whose generation header does
  not match the metadata it read.
- **Priority.** The first image needs positions, colours and magnitudes only
  (5.97 MB compressed, 5.69 MiB). Kinematics and scientific attributes (9.13 MB)
  are requested after that image is drawn, so the star field no longer waits for
  the science products; the tools that read them are built when they arrive.

A byte-plane shuffle (4-byte transpose) before gzip was measured and rejected:
13.98 MB instead of 15.10 MB (7.4 % better) for an extra decoding pass on the
client, which did not justify a new transport layout.

Every API response carries `X-GAIA-Catalogue-Generation`. A client that sends
an outdated generation in the request header receives HTTP 409 so it can
reload instead of mixing buffers from two catalogues.

## Security model

- The server binds to `127.0.0.1` only. It is not designed to be exposed.
- OpenAPI, Swagger UI and ReDoc are disabled (`docs_url=None`, `openapi_url=None`).
- Responses carry `Content-Security-Policy` (with a SHA-256 hash for the single
  inline import map), `X-Frame-Options: DENY`, `X-Content-Type-Options:
  nosniff`, `Referrer-Policy: no-referrer`, `Permissions-Policy` denying
  camera, microphone and geolocation, and `Cache-Control: no-store` on API
  routes.
- Static files are served through an explicit allowlist (`EXPLORER_FILES`,
  `THREE_FILES`, which also exposes the three.js licence text) with a
  resolved-path containment check; there is no generic directory server.
- SIMBAD queries are the only outbound network calls made by the server, and
  they are bounded in time and concurrency.

### Search input validation

Search validation is centralized in `src/science/search_validation.py`.
The module defines the shared maximum query length and the upper numerical
bound for Gaia source identifiers.

The validation sequence is:

1. Check the input type.
2. Enforce the 120-code-point limit before trimming.
3. Reject Unicode categories `Cc`, `Cs`, `Zl` and `Zp`.
4. Strip surrounding whitespace.
5. Reject empty queries.

Local identifier searches additionally validate the decimal representation
and the positive signed 64-bit numerical range before performing an index
lookup.

Astronomical name searches validate their input before consulting the
name cache. On an online cache miss, the SIMBAD resolver independently
validates the query before acquiring a bounded concurrency slot.

This design keeps validation rules consistent across the local catalogue,
the name-resolution pipeline and the external resolver. It also avoids
unnecessary cache access and remote work for invalid inputs.

The implementation uses only the Python standard library and introduces
no additional dependency.

Automated tests cover boundary lengths, Unicode compatibility, malformed
identifiers, control characters, cache isolation and rejection before
SIMBAD concurrency-slot acquisition.

#### Limitations

Input validation is not a substitute for context-appropriate output
escaping, safe remote query construction or HTTP request-size limits.
Unicode format characters (category `Cf`) are not universally rejected.
HTML-like text is not prohibited by the shared validator and must be
handled safely by downstream consumers.

### Ranking parameter validation

Ranking endpoints combine FastAPI type and range validation with explicit
duplicate-parameter rejection.

The `reject_duplicate_parameters` helper in `src/api/rankings.py`
checks all occurrences of recognized query parameters before catalogue
access and scientific computation.

This prevents ambiguous interpretation of repeated parameters while
preserving existing numerical conversions and compatibility with unknown
query parameters.

Automated tests cover duplicate parameters, percent-encoded parameter
names, non-finite values, numerical overflow, extremely small positive
horizons and rejection before catalogue access.

### Frontend input validation and DOM safety

The source selection controller validates indices before
starting a request or modifying the current selection.

Only safe integer indices within the loaded catalogue
are accepted. Invalid indices return false without
issuing HTTP requests, cancelling pending requests,
or changing the selected source.

Search parameters are URL-encoded before transmission.
Catalogue identifiers and error messages are rendered
as text rather than interpreted as HTML.

Automated controller tests cover invalid indices,
catalogue boundaries, selection preservation,
concurrent requests, URL encoding, and textual
rendering of untrusted data.

These tests use a simulated DOM and do not constitute
a comprehensive browser security assessment.

Further network resilience and security hardening
are deferred until after the initial functional release.

## Concurrency and failure handling

- A single acquisition at a time is enforced by an OS file lock on
  `<data>/acquisition.lock`; a second attempt fails fast instead of corrupting
  the cache.
- Cache writes are atomic: content goes to a `.tmp` name, is checked against
  storage quotas, then `replace()`-d into position.
- Network resilience is layered: request timeout, retries with linear backoff,
  a circuit breaker (5 consecutive failures, then a 120 s pause), a global
  request budget of 5000 attempts, and a 32 MiB response cap read in 64 KiB
  chunks.
- A region that returns the query limit or times out is subdivided into four
  child regions rather than truncated.

## Logging

Two layers, with a single owner for the file:

- `config/uvicorn_logging.json` is a console-only template, usable with
  `uvicorn --log-config`. It deliberately contains no machine path.
- `config/logging_config.py` resolves the file handler from the storage root
  and `src/api/server.py` applies it at startup. A handler pointing to another
  directory is removed, so the log always follows `GAIA_DATA_DIR`.

The file handler is attached to the `uvicorn` logger and to the root logger.
`uvicorn.error` and `uvicorn.access` inherit from `uvicorn` by propagation;
attaching to them as well would write every line twice. A failure to create the
log directory is reported and does not prevent the server from starting.

## Storage

See [data.md](data.md) for the on-disk layout, quotas and provenance rules.

## Portability status

The project is developed and validated on Windows, and Linux is the intended
deployment target. The acquisition lock is portable in code:
`src/storage/acquisition_lock.py` imports `msvcrt` and locks one byte on
Windows, or imports `fcntl` and takes an exclusive `flock` on POSIX, with the
same lock file, the same `AcquisitionAlreadyRunningError` and the same release
path. `src/storage/cache.py` calls `Path.is_junction()`, which exists on every
platform from Python 3.12 and returns `False` outside Windows.

No suite has been executed on Linux, and the POSIX branch has not run anywhere:
portable in code is not validated. The storage root is configurable through
`GAIA_DATA_DIR` (see [installation.md](installation.md)), which removes the
hard-coded path. Node.js is also needed at run time, because the server serves
three.js from `web/node_modules/three`.

## Notable design trade-offs

| Decision | Trade-off |
|---|---|
| Region selection by `source_id` range instead of a cone search | No extra ADQL geometry work and cacheable per pixel, but the region is an identifier range approximating a sky cell, not an exact RA/Dec cut |
| `SELECT TOP n` without `ORDER BY` | Cheap, but a truncated result is an arbitrary subset; the code therefore treats reaching the limit as a failure signal and subdivides |
| float32 buffers for the browser | Halves memory and transfer cost, at the price of precision in interactive measurements |
| Whole catalogue in RAM | Very fast per-request responses for ~372k sources, but the approach will not scale to the full Gaia catalogue |
| Content-addressed streams, cached for a week | A warm reload costs one 2.3 KB metadata request, but a changed catalogue changes the URL and the client re-downloads the payload |

## Astronomical identity (DA05/DA09)

Three layers answer three different questions, and none of them guesses:

1. **Name → Gaia identifier** (`name_search.py`). The query is folded (NFKC,
   case, accents, apostrophes, leading article) but identifiers keep their
   exact characters. Lookup order: resolved names, cached designations,
   curated aliases, then SIMBAD. `GET /api/search/name` returns `found`,
   `ambiguous` (with explicit candidates), `not_found`, `offline_unavailable`
   or `service_unavailable` — an unreachable service is never reported as a
   missing name. `name_suggestions.py` sits beside it and answers a
   different question, « what do I probably mean while I type? »: it ranks
   local candidates (exact, exact alias, prefix, partial, approximate) and
   resolves nothing — `GET /api/search/suggest` returns candidates, and a
   source is selected only when the reader clicks one.
2. **Gaia identifier → designation list** (`designations.py`). The server asks
   SIMBAD for the identifiers of `Gaia DR3 <id>` and only accepts the answer if
   that exact string is part of it; a different identifier is discarded
   (`unverified`). This is the guard against attributing the identifiers of a
   neighbouring object, a companion or a multiple system to the wrong star.
3. **Caching** (`designation_cache.py`, `name_cache.py`). One JSON file per
   concern under `CACHE_DIR/simbad/`, written atomically, validated on read,
   and never fetched for the whole catalogue: the sheet requests one source at
   a time, in the background.

Both resolvers share one semaphore, so a burst of clicks cannot exceed the
service's concurrency budget. The client cancels by token: a response carrying
another source index is dropped before touching the DOM.

The identifiers are stored as strings. They are read column-wise from the
catalogue (`catalogue["source_id"]`, int64): reading a row with
`catalogue.iloc[i]` upcasts the column to float64 and would turn
5853498713190525696 into 5853498713190525952, which the SIMBAD guard would
then — correctly — refuse.

## Rendering pipeline (DA07)

The star field is one `THREE.Points` over 372 226 vertices, drawn with a single
`ShaderMaterial`. Per point, the vertex shader applies the simulated position,
computes the illustrative apparent magnitude, derives the point size and opacity
from the active variant's parameters, and rejects nothing except what the
scientific filters already marked or what the graphic magnitude limit hides. The
fragment shader composes the core, the halo, the bloom and the diffraction
spikes, then writes one additive fragment. There is no per-star object, no
per-star light and no CPU loop over the catalogue per frame.

Per frame, the CPU work is bounded: one `getPosition` for the selected source,
one projection for its annotation, a handful of matrix writes for the overlays
and one uniform update when the epoch changes. The planetarium background is a
static CSS gradient painted once by the compositor; the WebGL canvas stays
transparent, so no full-screen shader runs per frame.

Two conversion helpers keep the overlays honest: `worldUnitsPerCssPixel()` and
`screenedRadius()` in `web/scene_scale.js`. All markers (selection sphere,
trajectory markers, measurement markers, velocity head) are sized through them,
which is why they keep the same apparent size at any zoom.

Costs that were considered and rejected: a bloom post-process (a second
full-screen pass on every frame), one sprite per bright star (thousands of
draw calls), and CPU-built spike geometry. The current spikes live inside the
point sprite, cost nothing when their weight is zero, and therefore add no
draw call and no texture.

The figures published for the Intel Arc 140V are the owner's manual
measurements, not a capture taken here: 60 FPS at 1912×948 in the six TF02
scenarios, with their caveats (a `requestAnimationFrame` callback rate, no GPU
headroom figure, one graphics profile) listed in
[benchmarks.md](benchmarks.md). The development machine itself reports software
WebGL, so its own numbers describe the procedure, not the GPU.
