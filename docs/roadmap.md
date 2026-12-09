# Roadmap: scientific missions after OBS01

This page fixes the order of work agreed on 8 December 2026. Nothing below is
implemented yet except where OBS01 is named: the point of writing it down is
that a later mission does not have to reinvent its scope, its constraints or
its acceptance criteria.

All missions of the OBS01 brief are present here and none is implemented:

| Mission | Scope | Status |
| --- | --- | --- |
| DR4-02 | scientific validation of the acquired DR4 catalogue | done, see [validation_dr4.md](validation_dr4.md) |
| DR4-03 | scientific and graphic integration of DR4 | done, see [multirelease.md](multirelease.md) |
| DR4-04 | audit of the DR4 spatial and kinematic anomalies | done, see [audit_dr4_anomalies.md](audit_dr4_anomalies.md) |
| DR4-05 | scientific consolidation and distance qualification | done, see [science.md §18](science.md#18-distance-qualification) |
| PERF02 | real DR4 performance benchmarks | documented, not started |
| MR01 | multirelease catalogue selector | documented, not started |
| ACQ02 | predictive acquisition strategies | documented; enrichment plan ready, not started, see [acq02.md](acq02.md) |
| MR02 | DR3 enrichment beyond ten columns | documented, not started |
| MR03 | DR1, DR2 and EDR3 acquisition | documented, not started |
| MR04 | interrelease comparison | documented, not started |
| OS01 | stellar observatory | documented, not started |
| OR04 | multirelease deployment on Oracle | documented, not started |
| EXT01 | exploration radius extension | documented, not started |
| Future modes | deep sky and Solar System | documented, not started |

Standing constraints, valid for every mission: never delete, move or overwrite
an existing catalogue; never delete a DR3 or DR4 cache; never relaunch a massive
acquisition without a decision; never modify a scientific selection criterion
silently; never invent a value that a release does not publish; keep large data
out of Git.

## DR4-02 — Scientific validation

Validate the catalogue that exists before anything consumes it.

- independent completeness of the acquisition (the manifest already proves
  catalogue/cache identity; this mission adds an independent recount);
- identifier and duplicate checks, including across subdivision boundaries;
- astrometric controls: epoch conventions, covariance reconstruction, the
  redefined `ruwe` and `astrometric_excess_noise`, `visibility_periods_used`;
- analysis of the density excesses, starting with initial region 112
  (493 248 sources, 26.45 % of the catalogue);
- four reported profiles — raw, standard, strict, custom — without ever
  overwriting the raw catalogue;
- comparison against independent astronomical references (clusters, catalogues,
  published samples).

Deliverables: a report under `validations/`, reproducible from the manifest and
the raw catalogue.

Status: delivered. The measurements, the limits and the reproduction commands
are in [validation_dr4.md](validation_dr4.md); the results stay under
`<DATA_DIR>/validations/dr4_02` because they are too large for Git.

## DR4-03 — Scientific and graphic integration

- full support of the acquired DR4 catalogue in the interface;
- per-row reference epoch (2017.5), never the DR3 constant;
- binary protocol adaptation to the DR4 column set and source count;
- preserve the current art direction;
- no silent replacement of DR3: the release is a visible choice.

Status: delivered. The selector, the quality profiles, the isolation model, the
enriched inspector, the measured costs and the closed DR4-02 reserves are in
[multirelease.md](multirelease.md). DR4 stays an explicit choice; DR3 remains
the initial catalogue.

## DR4-04 — Audit of the spatial and kinematic anomalies

Characterise, quantify and explain the dense elongated concentrations seen in
the raw DR4 profile, and why they vanish in the strict profile. No correction
is applied: the mission produces measurements and a justified plan.

Status: delivered. The measurements, the two suspect populations, the profile
breakdown and the recommended corrections are in
[audit_dr4_anomalies.md](audit_dr4_anomalies.md). The corrections themselves are
not started and need a human decision.

## DR4-05 — Scientific consolidation and distance qualification

Correct the audit report, document the official provenance of the release,
qualify the distance of every source and prepare the complementary acquisition.
No catalogue, threshold or renderer change.

Status: delivered. The corrections, the four-level distance qualification, the
interface clarifications and the ACQ02 plan are in
[science.md §18](science.md#18-distance-qualification), [acq02.md](acq02.md)
and [interface.md](interface.md). The ACQ02 acquisition is prepared but not
started.

## PERF02 — Performance

Benchmarks on the 1 864 797-source DR4 catalogue, measured before any
optimisation: load, streaming, selection, filters, time simulation, memory.
Comparisons DR3 vs DR4, graphic profiles, machines. Every number goes to the
benchmark store with its protocol (`tools/obs_benchmark`).

## MR01 — Multirelease architecture

A catalogue selector for DR1, DR2, EDR3, DR3, DR4 and future releases,
with strictly separated schemas, conventions, epochs, caches and data. A value
absent from a release stays absent; it is never filled to look uniform.

DR4-03 already delivers the skeleton MR01 will extend: `ReleaseManager`,
`ReleaseState`, the `/api/releases` and `/api/release` routes, the selector and
the generation guard. MR01 adds the historical releases and the release-aware
scientific comparisons, not a second engine.

## ACQ02 — Predictive acquisition

Compare, experimentally and not by intuition:

1. the current adaptive subdivision;
2. a prior `COUNT` and predictive subdivision;
3. a hybrid strategy.

Study COUNT costs, density maps, grouped counts where available, and server
cost. Improve the ETA, the planning, the storage sizing and the completeness
check. No strategy is adopted without evidence.

## MR02 — DR3 enrichment

The DR3 catalogue currently carries ten columns. Study every scientifically
relevant field, keep the original files untouched, and keep existing features
binary-compatible.

## MR03 — Historical releases

Acquire and integrate DR1, DR2 and EDR3 with their own specifics. Initial
perimeter: the 100 pc neighbourhood where the available data allow that
selection.

## MR04 — Interrelease comparison

Source matching, astrometric evolution, uncertainty evolution, HR diagrams,
appearances and disappearances, structure analysis. Identifiers are never
assumed invariant across releases.

## OS01 — Stellar observatory

On-demand retrieval of complementary data: spectra, light curves,
astrophysical parameters, binaries and orbits, observation history, uncertainty
ellipsoids, Monte-Carlo simulations, trajectories and encounters, interrelease
comparison. Availability is verified per release; persistent cache, provenance
and qualification of missing values are mandatory.

## OR04 — Multirelease deployment on Oracle

Integration after local validation, with memory sizing, isolation, security,
backup and rollback.

## EXT01 — Future extension

Progressive extension of the exploration radius. **Not engaged during OBS01.**

### Future modes (kept as explicit projects)

- **Deep sky**: beyond the stellar neighbourhood, with its own selections,
  object types and rendering, and its own data volume problem.
- **Solar System**: solar-system bodies, ephemerides and non-stellar
  kinematics, which the stellar catalogue and its propagation cannot serve.

Neither mode is designed, scheduled or started; they are recorded so that the
multirelease architecture (MR01) does not make them impossible later.

## Order and dependencies

```
OBS01 (done)  →  DR4-02  →  DR4-03  →  PERF02
                     ↘  MR01 → MR03 → MR04 → OS01
                     ↘  ACQ02 (needs DR4-02 completeness)
                     ↘  MR02 (independent of DR4)
OR04 after DR4-03 and MR01; EXT01 after OR04.
```
