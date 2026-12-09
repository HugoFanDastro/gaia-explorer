# Multirelease architecture and Gaia DR4 integration (DR4-03)

This page describes what DR4-03 added: the release selector, the quality
profiles, the enriched inspector, the measured costs and the checks that back
them. It is the reference for MR01, which will generalise the same skeleton.

## 1. What is served

| Release | Sources | Columns | Epoch | Profiles | Status |
|---|---|---|---|---|---|
| Gaia DR3 | 372 226 | 10 | J2016.0, uniform | raw | default release, unchanged |
| Gaia DR4 | 1 864 797 | 37 | 2017.5, read per source | raw, standard, strict, custom | selectable |

DR1, DR2 and EDR3 are **not** listed. `INTEGRATED_RELEASES` in
`src/api/release_runtime.py` holds the two names this build can serve, and
`/api/releases` renders only those. Adding a name there is the only way to make
a release visible, so a historical catalogue cannot appear by accident.

The catalogue files are never written by the application. SHA-256, before and
after the mission:

```
DR3 gaia_dr3_full_sky_100pc.parquet 72b12fff920ff7a2b13863110080f0fe06e72905d5ad5ee8e432ef6fa23f4f18
DR4 gaia_dr4_full_sky_100pc.parquet 537637d4da6442273adf2b5f2ce2ff848e76e0cb777844955e8c6f2dc16fc768
```

## 2. Isolation model

One process serves **one** release/profile pair. `ReleaseManager` owns it:

```
POST /api/release
      │
      ├── prepare (no visible change yet)
      │     catalogue load  → profile mask → derived columns
      │     binary buffers  → gzip          → search/index objects
      │     generation = sha256(release, profile, counts, catalogue digest)
      │
      └── commit (single assignment under the switch lock)
            apply_state(app, state) → new generation published, old freed
```

Properties that the tests check:

- **Atomicity.** The new state is complete before it becomes visible. The
  generation hash changes with release, profile, served count and catalogue
  digest; a client that asks with an old generation gets `409`, never a mixed
  answer.
- **One residence.** The previous state is dropped after the swap and its
  catalogue, buffers and indexes become unreachable: `test_switch_releases_the_previous_catalogue`
  holds a `weakref` and sees it collected.
- **No concurrent switch.** A switch that starts while another runs raises
  `ReleaseSwitchInProgress`; the API answers `409` with the active generation.
- **Client side.** The selector reloads the page after a successful switch.
  The navigation itself aborts in-flight fetches, so no array from the old
  release can survive in a closure, and every tool rebuilds from the new
  metadata.
- **Refresh.** `/api/metadata` and the five stream URLs carry the generation;
  `Cache-Control: private, max-age=604800, immutable` stays valid because a
  generation is never reused.

The state object (`ReleaseState`) holds the catalogue, the profile mask, the
streams, the name/designation/search indexes, the metadata and timing record.
`app.state` keeps aliases (`catalogue`, `streams`, `name_search`, …) updated by
`apply_state` so the existing routes and tests keep one source of truth.

## 3. Scientific conventions

- **Epoch per source.** DR4 publishes `ref_epoch`; it is read row by row
  (`epoch_per_source: true`). DR3 keeps its uniform J2016.0. Propagation uses
  the source epoch, so a future extraction with mixed epochs works unchanged.
- **float64.** Positions, proper motions, parallaxes, distances and every
  derived quantity stay in float64. The binary protocol sends float32 for
  rendering positions and colours — that is the existing graphical contract,
  not a scientific value.
- **Identifiers.** `source_id` is `int64` in the frame and a decimal string at
  every API and interface boundary. No float conversion anywhere;
  `test_source_details_keep_identifiers_exact` uses 19-digit identifiers.
- **Missing is not zero.** A missing RUWE, radial velocity or BP magnitude stays
  `null` / NaN, is named in `quality.unavailable`, and is never rendered as
  `0`. Kinematic status keeps the existing complete / partial / unavailable
  distinction.
- **Derived values.** Distance is `1000 / parallax` in parsecs, announced as
  such; absolute magnitude uses the same distance. No Lutz-Kelker correction,
  no extinction correction.

## 4. Quality profiles

Thresholds live in `config/profiles.py`; the evaluator is
`src/science/profiles.py`. The mask is aligned with the loaded frame by
construction, carries the catalogue digest in the report, and never modifies
the catalogue.

| Profile | Criteria |
|---|---|
| raw | none: every acquired source is drawn |
| standard | `visibility_periods_used ≥ 10`, `parallax_over_error ≥ 10`, covariance known |
| strict | `visibility_periods_used ≥ 15`, `parallax_over_error ≥ 20`, `ruwe ≤ 8.211439180374134`, `astrometric_excess_noise ≤ 0.9306409895420095`, `ipd_frac_multi_peak ≤ 12`, covariance known |
| custom | the same six criteria, each threshold configurable |

Origin of the numbers: the four `standard`/`strict` limits are the empirical
quantiles measured in DR4-02 on this extraction. They are **experimental**, not
a Gaia collaboration recommendation, and every evaluation returns that warning.

Measured on the local artefacts (reproduced exactly by the code):

| Profile | Kept | Excluded | Quality | Missing |
|---|---|---|---|---|
| raw | 1 864 797 | 0 | 0 | 0 |
| standard | 538 251 | 1 326 546 | 1 326 546 | 0 |
| strict | 245 316 | 1 619 481 | — | — |
| custom (DR4-02 configuration) | 463 753 | 1 401 044 | — | — |

The standard profile is **538 247 `all_source_astrometry` sources plus 4
`crowded_field_source` sources**. The four crowded-field rows publish the
visibility periods and the two fit indicators but no `ruwe`, so they pass the
standard criteria and fail the strict one. The strict and custom profiles hold
AGIS sources only. See
[`audit_dr4_anomalies.md` §5.2](audit_dr4_anomalies.md#52-the-68-statistic-resolved).

`excluded_quality` counts a published indicator that fails a threshold;
`excluded_missing` counts a criterion that cannot be decided because the
indicator is not published; `excluded_both` counts sources excluded by the two
causes at once. For `standard` on this extraction the missing count is zero:
the 22 sources with an incomplete covariance also fail `visibility_periods_used`,
so no exclusion is attributable to a missing indicator. RUWE and the excess
noise are absent for 1 076 609 sources (57.73 %), which is why `standard`
deliberately ignores them.

Profile availability follows the release: `/api/profiles` marks
`available_for_release: false` for DR3, the selector disables the option and
states the reason. A request for a DR4-only profile on DR3 is refused with
`400`, not silently downgraded.

## 5. API

| Route | Method | Notes |
|---|---|---|
| `/api/releases` | GET | integrated releases, availability, profiles, active pair |
| `/api/profiles` | GET | definitions, thresholds, availability, active report |
| `/api/release` | POST | `{release, profile, custom?}`; prepares then publishes |
| `/api/overdensities` | GET | measured DR4-02 regions, with caveats |

Rules kept from the rest of the service: JSON body only, unknown fields
ignored, `custom` refused when the profile is fixed, thresholds validated
(unknown key, negative count, non-boolean flag → `400`), and the switch lock
shared with the catalogue routes. The routes never touch the network.

Errors: `400` invalid release/profile/custom block, `409` switch already
running or obsolete generation, `503` catalogue not ready.

## 6. Interface

- **Release panel** (`#release-panel`): release selector, profile selector,
  status line and the report (total, kept, excluded, quality, missing). It is
  the only place that changes the catalogue.
- **Header**: `Gaia DR4 · 1 864 797 sources · J2017.5`, so the active pair is
  visible without opening a panel.
- **Inspector**: `quality` (RUWE, excess noise, visibility periods,
  covariance), `photometry` (G, BP, RP, BP−RP), `uncertainties` and
  `reference_epoch_year`; a value a release does not publish is listed as
  unavailable.
- **Overdensities**: a collapsed disclosure, only meaningful for DR4, with the
  measurement table, the caveat about origin and the caveat about
  parallax-derived distances. Nothing is drawn on the map.
- **Timeline**: the source epoch replaces J2016.0 for DR4, and the animable /
  fixed counts follow the active profile.

## 7. Measured costs

Recorded by the manager in the OBS01 store,
`<DATA_DIR>/benchmarks/release_switch.jsonl` (`kind: release_switch`), one
record per switch, every value with its unit and its method. Local machine,
single run, no warmup:

| Switch | Sources | Total | Load | Profile | Buffers | gzip | Search index | Streams (raw / gzip) | Arrays |
|---|---|---|---|---|---|---|---|---|---|
| DR3 → DR4 raw | 1 864 797 | 5.12 s | 0.71 s | 0.07 s | 2.33 s | 2.38 s | 1.19 s | 102.6 MB / 69.1 MB | 512.8 MB |
| DR4 raw → standard | 538 251 | 3.94 s | 0.64 s | 0.15 s | 0.68 s | 0.71 s | 0.27 s | 29.6 MB / 21.2 MB | 148.0 MB |
| standard → strict | 245 316 | 3.53 s | 0.62 s | 0.23 s | 0.27 s | 0.31 s | 0.11 s | 13.5 MB / 10.0 MB | 67.5 MB |
| strict → custom | 463 753 | 4.62 s | 0.59 s | 0.18 s | 0.49 s | 0.62 s | 0.22 s | 25.5 MB / 18.4 MB | 127.5 MB |
| DR4 → DR3 raw | 372 226 | 2.49 s | 0.15 s | 0.00 s | 0.34 s | 0.55 s | 0.19 s | 20.5 MB / 15.1 MB | 62.9 MB |

"Arrays" is the size of the served frame's NumPy buffers, not the resident set
of the process. gzip ratios: 0.67 for DR4 raw, 0.75 for the profiles, 0.74 for
DR3.

A page load of the raw DR4 catalogue transfers 102.6 MB of buffers (69.1 MB on
the wire) and validates them in 33 ms in the browser. The full DR3 → DR4 switch
costs about 5–9 s depending on disk warmth; switching profile inside DR4 costs
3–5 s because the catalogue is re-read and the profile re-evaluated.

**Not measured here:** frame rate on real hardware. The browser used for the
functional check renders on SwiftShader (CPU), and its frame rate says nothing
about the Intel Arc 140V. GPU figures belong to PERF02, with the owner's
machine, the documented protocol of [benchmarks.md](benchmarks.md).

## 8. Tests

| Suite | Result |
|---|---|
| `pytest -q` | 822 passed, 1 skipped (793 + 29 new tests) |
| `node --test` (web) | 347 passed |
| `node web/check_syntax.mjs` | 0 syntax errors |
| browser, local demo | DR3 default, DR4 raw + standard, inspector, HR panel, search, overdensity disclosure |

`tests/test_multirelease.py` covers: profile counts and the quality/missing
split, unavailability of DR4 profiles on DR3, custom validation and real
configurability, manager switching, generation change, resource release,
refusal of a concurrent switch, per-source epochs, DR3 uniform epoch, API
listing, switch errors, obsolete generation, stream URLs and sizes, exact
identifiers, missing indicators, DR3 as initial release.

## 9. Reserves from DR4-02, closed here

- **801 against 793 tests.** Reproduced from the repository: commit `d2de6a0`
  collects 800 tests, `56b4e4b` (DR4-02) collects 794 = 793 passed + 1 skipped,
  after the validation commit rewrote `tests/test_validation.py` and removed six
  whole-catalogue tests. The figure 801 matches no commit: the DR4-02 report
  counted one test too many. The reference is 793 + 1 skipped at `56b4e4b`.
- **Real duration of DR4-02.** Not reconstructible: OBS01 logs were never
  written and no archive exists. The only evidence left is the commit history,
  whose DR4-02 commits are timestamped between 21:54 and 22:50 local time. The
  duration stated in that report is therefore unverified and is not repeated.
- **Galactic coordinates of the priority regions.** Checked for the ten regions
  by transforming their ICRS medians to galactic with Astropy: the stored
  `l_median`/`b_median` are medians of per-source longitudes, and they differ
  from the transform of the median RA/Dec by up to 5.70° in l and 1.15° in b.
  A median does not commute with a rotation, and regions 112 and 165 straddle
  l = 0/360 (`l_span` 0–360 is a wrap artefact, not a physical span).
  `/api/overdensities` now returns `l_span`, `b_span` and states the limit in
  the caveat; no number was changed.
- **Exact thresholds.** Written above and in `config/profiles.py`, with their
  origin: measured quantiles, not a published recommendation.
- **Missing indicators.** Measured: RUWE and excess noise absent for 57.73 %,
  radial velocity 89.86 %, BP/RP magnitudes 74.01 %; `ipd_frac_multi_peak`,
  `visibility_periods_used` and `ref_epoch` complete; covariance incomplete for
  22 sources. Not acquired, and not faked: astrometric weights per CCD, epoch
  photometry, variability classification.
- **Targeted enrichment strategy.** Without new massive acquisition: (1) join
  the DR3 slice on `source_id` to recover ten-column values for the 1.86 M
  sources; (2) read the existing DR4 TAP validation extracts already on disk for
  the ten regions; (3) derive local columns (spectral proxy from BP−RP,
  quality flags) that need no download. Anything else needs an acquisition
  decision, which is ACQ02's scope.
- **Hipparcos cross-match limits.** The designation cache links names, not
  epochs: a Hipparcos position is at J1991.25 while DR4 is at J2017.5, so a
  positional match uses a wide radius and prefers the brightest candidate; an
  ambiguity is reported, not resolved. Proper-motion differences of a few
  mas/yr move a star by tens of arcsec over 26 years, which is why the match
  radius cannot be tightened without losing entries.
- **Completeness coverage.** Kept at 9.02 %: nothing in this mission produces
  new independent evidence.

## 10. Limits and risks

- The switch re-reads the catalogue: a profile change inside DR4 costs as much
  as a release change. Caching the raw frame between profiles would halve it
  but would keep two catalogues alive, which the brief forbids.
- The generation guard covers the five catalogue streams, metadata, search and
  source routes; a long-running name query started before a switch can still
  answer with the new state, because it carries no generation.
- The profile mask is kept in memory beside the frame (about 1.9 MB for DR4);
  it is dropped with the state.
- No release is preloaded: the first DR4 switch pays the full disk read.
- The interface does not survive a refresh with an unknown query string; it
  always asks the server for the active pair.

## 11. Manual validation

```bash
cd "C:/Users/hugom/OneDrive/Desktop/GAIA explorer"
.venv/Scripts/python.exe -m uvicorn src.api.server:app \
    --host 127.0.0.1 --port 8077 --no-server-header
```

Open <http://127.0.0.1:8077/explorer/>. The existing service on port 8000 is
not touched. Stop with `Ctrl+C`, or:

```bash
PID=$(netstat -ano | grep LISTENING | grep ":8077" | awk '{print $5}' | head -1)
taskkill //PID $PID //F
```

1. The page opens on Gaia DR3, 372 226 sources, "Profil Brut actif".
2. Choose Gaia DR4 in the release selector: about 5–10 s, then the page
   reloads on `?release=DR4&profile=raw`, 1 864 797 sources, J2017.5.
3. Choose Standard: 538 251 kept, 1 326 546 excluded, all by quality.
4. Choose Strict: 245 316. Choose Personnalisé: 463 753; change a threshold and
   the count follows.
5. Search `8114090870908672`: the inspector shows RUWE, excess noise,
   visibility periods, covariance, epoch J2017.5, uncertainties and the
   designation list.
6. Open the HR diagram: the title says Gaia DR4; a region selection filters the
   map.
7. Open "Surdensités mesurées (DR4)": ten regions, two caveats.
8. Choose Gaia DR3 again: 372 226 sources, the three DR4 profiles are disabled
   with a reason.
