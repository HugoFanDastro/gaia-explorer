# DR4-02 — Scientific validation of the acquired catalogue

This page records what was measured on the DR4 catalogue selected within 100 pc
(1 864 797 sources, 37 columns), what the measurements prove, and what they do
not prove. Every figure below comes from a file kept under
`<DATA_DIR>/validations/dr4_02` (outside Git); the raw catalogue, the caches and
the DR3 data were never modified.

Reproduce with:

```
python -m tools.validate_dr4 --step plan
python -m tools.validate_dr4 --step completeness
python -m tools.validate_dr4 --step covariance
python -m tools.validate_dr4 --step regions
python -m tools.validate_dr4 --step profiles
python -m tools.validate_dr4 --step references
python -m tools.validate_dr4 --step report
```

## 1. What the mission separates

Three questions that are often mixed:

1. **Computing completeness** — are the 1 864 797 rows the ones the selection
   criterion produces, with no gap and no duplicate?
2. **Astrometric reliability** — are the published uncertainties, correlations
   and quality indicators usable, and for which part of the catalogue?
3. **Astrophysical reality** — are the density excesses real stars, or the
   signature of crowded-field solutions?

The first is answered without doubt. The second is answered with numbers and a
large unknown fraction. The third is answered only partially, and this page says
exactly where the evidence stops.

## 2. Independent completeness

Method: the TAP server counts sources itself, with the same scientific clause as
the acquisition (`parallax >= 10 AND parallax_over_error >= 10`) inside an
identifier interval. The local count for the same interval is computed from the
`source_id` column, not from the manifest, so an agreement is a proof and not a
copy.

Cost was measured before generalising: a `COUNT(*)` on a quiet level-2 region
takes 14 s, on a level-6 file 20 s, and on the dense level-2 region 112 it
exceeded the 240 s ceiling. Dense regions are therefore covered by sampling
their terminal files, and the coverage is stated in stars, never in queries.

| Check | Result |
| --- | --- |
| Planned counts | 49 (44 terminal files, 5 subdivided parents) |
| Identical counts | 48 |
| Differences | 0, largest delta 0 |
| Unavailable | 1 — level-2 region 112, read timeout at 240 s |
| Stars covered by an independent count | 168 123 (9.02 % of the catalogue) |
| Subdivision boundaries | 5 parents counted; every parent equals its terminal files (28 040; 38 335; 34 882; 15 425; and the sampled children of the others) |
| Value samples | 3 terminal files × 25 sources × 8 columns = 600 values, 0 mismatch |
| Query log | 72 records, 1 250 s of server time, kept in `queries/queries.jsonl` |

The value sample compares `ra`, `dec`, `parallax`, `parallax_error`, `pmra`,
`pmdec`, `phot_g_mean_mag` and `ruwe` value by value. Two identical `NaN` count
as equal; a `NaN` on one side only is a failure.

A duplicate check on the ten densest 0.25° cells gave 4 pairs closer than 0.2″
over 1 402 sources: the excess is not a duplicated row artefact.

## 3. Astrometric quality documented in DR4

Read from the official DR4 documentation (datamodel chapter 25 and chapter 4):

- `ruwe` and `astrometric_excess_noise` are **rescaled in DR4**; the
  documentation states that `astrometric_gof_al` is now the recommended general
  goodness-of-fit measure and that the excess noise is a rescaled version.
  DR3 thresholds are therefore **not** transposed.
- `visibility_periods_used` below 10 makes a solution fragile; an official DR4
  flag uses `visibility_periods_used < max(10, min(25, 5 + 40 R))`.
- `ipd_frac_multi_peak` is the percent of successful IPD windows with more than
  one peak: it documents blending, and it is an integer percent in DR4.
- `astrometric_excess_noise_sig` is **not** in the 37 acquired columns; the
  significance of the excess noise is therefore unavailable here.

Indicator availability in this catalogue is a result in itself: `ruwe` and the
excess noise are published for **788 188 sources (42.27 %)**. Faint crowded
fields dominate the missing part.

## 4. Covariance 5 × 5

Rebuilt as `Cov[i, j] = rho[i, j] · sigma[i] · sigma[j]` in the order
`(ra, dec, parallax, pmra, pmdec)`, from the five uncertainties and the ten
published correlations.

| Check | Result |
| --- | --- |
| Rows | 1 864 797 |
| Fully known covariance | 1 864 775 (99.9988 %) |
| Unknown covariance (missing correlation) | 22 |
| Correlations outside [-1, 1] | 0 |
| Non-positive uncertainties | 0 |
| Maximum asymmetry | 0 |
| Eigenvalue sample | 200 000 matrices |
| Smallest eigenvalue | 7.47 × 10⁻⁷ (positive) |
| Not positive semi-definite | 0 |
| Condition number | median 112, p99 37 166, maximum 1.97 × 10⁸ |
| Degenerate rows | 0 |
| Correlations present while a sigma is missing | 0 |

A missing correlation leaves the covariance **unknown**: the product keeps a
`NaN` and no matrix is filled with zeros. No invalid matrix was corrected. A
sample of 20 000 matrices is kept in `work/covariance_sample.parquet` for future
uncertainty propagation and Monte-Carlo work.

## 5. Quality profiles

Four masks, stored in `profiles/dr4_profiles.parquet`, never applied to the
catalogue.

| Profile | Kept | Share |
| --- | --- | --- |
| Raw | 1 864 797 | 100 % |
| Standard | 538 251 | 28.86 % |
| Strict | 245 316 | 13.16 % |
| Custom | 463 753 | 24.87 % |

- **Standard** uses documented criteria only: `visibility_periods_used >= 10`,
  `parallax_over_error >= 10`, and a fully known covariance. It does not require
  `ruwe`: requiring a published indicator would exclude for unavailability and
  not for quality — 1 076 605 of the exclusions are exactly that.
- **Strict** adds the indicators, with thresholds calibrated on the reference
  field (`|b| >= 25°`, 164 658 sources): `ruwe <= 8.21` (p95),
  excess noise `<= 0.93 mas` (p95), `ipd_frac_multi_peak <= 12 %` (p90),
  `visibility_periods_used >= 15`, `parallax_over_error >= 20`.
- **Custom** is configurable; its defaults require the covariance and bound
  `ruwe` and the excess noise at the p99 of the reference field (30.94;
  25.42 mas).
- **DR3 style** (`ruwe < 1.4` and excess `< 2 mas`) is computed only to show
  what it would do: 250 946 sources (13.46 %). It is marked experimental and is
  not recommended for DR4.

Effect on the remarkable regions, under the standard profile: region 112 keeps
30.7 %, 162 4.8 %, 113 22.9 %, 163 6.4 %, 114 30.2 %, 56 3.8 % — while the rest
of the catalogue keeps 43.0 %. The overdense fields are also the fields where
quality filtering removes the most.

## 6. Density excesses

Coordinates are measured from the data, never deduced from the pixel number.
The ten priority regions hold **1 156 272 sources (62.01 %)** of the catalogue
although they cover 10/192 of the sky at level 2.

| Region | Stars | l | b | median G | median distance | densest 0.25° cell |
| --- | --- | --- | --- | --- | --- | --- |
| 112 | 493 248 | 6.49 | −3.78 | 20.31 | 34 pc | 1 402 |
| 162 | 104 031 | 309.92 | −1.51 | 21.77 | 54 pc | 153 |
| 113 | 90 348 | 12.47 | −4.34 | 20.86 | 48 pc | 277 |
| 114 | 82 638 | 6.80 | +5.42 | 20.79 | 41 pc | 352 |
| 56 | 80 878 | 60.55 | +2.40 | 21.85 | 54 pc | 285 |
| 165 | 68 131 | 349.31 | −1.78 | 21.17 | 53 pc | 251 |

Control regions matched in galactic latitude hold about 2 000 sources with a
densest cell of 5 or 6 sources.

The densest cell of region 112 sits at RA 269.63°, Dec −29.88° and contains
1 402 sources with median G = 19.64, parallax 32.2 ± 1.90 mas, `ruwe` 3.89
(published for 76 % of them), reduced `astrometric_chi2_al` = 9.10, median
`ipd_frac_multi_peak` = 35 %, median `visibility_periods_used` = 9, and a
proper-motion dispersion of 20.7 / 15.6 mas yr⁻¹. The reference field has a
reduced chi-square of 1.36 and a multi-peak fraction of 0.

Among sources with published indicators and `visibility_periods_used >= 10`:
priority regions show median `ruwe` 3.64, 84.0 % above 1.4, median excess noise
12.75 mas and median parallax-over-error 12.7; the rest of the catalogue shows
3.64 → 1.04, 23.4 %, 0.03 mas and 421.

**What this establishes.** The excess is concentrated in the galactic plane
(79.3 % of the catalogue lies at `|b| < 10°`, against 82.6 % of the sky by
area), it is made of faint sources, and the densest cells are dominated by
solutions with poor fits, low visibility period counts and high multi-peak
fractions, without kinematic coherence. That is the signature of crowded-field
astrometry, not the proof of it.

**What cannot be concluded here.** Whether a given cell contains a real cluster,
a spurious overdensity, or a mixture. That needs radial velocities, a membership
analysis with an external cluster catalogue and a proper-motion likelihood; the
VizieR service was unreachable from this machine, and no cluster catalogue was
invented to replace it. The mission therefore reports an indicator of origin,
not an origin.

## 7. Independent reference: Hipparcos

`public.hipparcos` (ESA 1997, 118 218 rows) is served by the ESA Gaia archive
TAP. It is not derived from Gaia. The copy announced by the Heidelberg TAP
answers "Unknown table" and was not used. The synchronous service caps a
response at 50 000 rows, so the table was read in four identifier ranges;
263 rows without finite astrometry were dropped.

Matching is positional, after propagating the J1991.25 positions with the
Hipparcos proper motions to the DR4 reference epoch. No identifier is assumed
stable between releases, and no Gaia-derived crossmatch table is used.

| Check | Result |
| --- | --- |
| Positional counterparts within 2″ | 20 185 |
| Median separation | 0.192″ |
| Usable for parallax (both signal-to-noise ≥ 5 and ≥ 10) | 19 119 |
| Δparallax, DR4 − Hipparcos | median −0.134 mas, MAD 1.194 mas |
| Normalised Δparallax | median −0.124, MAD 1.084 |
| Outliers beyond 3σ | 42 (0.2 %) |
| Δpmra / Δpmdec | −0.092 ± 1.42 / +0.073 ± 1.20 mas yr⁻¹ |

The population agrees at the level of the quoted uncertainties, with a small
tail. Inside the ten priority regions only 1 139 counterparts exist: Hipparcos
is a bright-star catalogue, so it can constrain the bright end of those fields,
not their faint excess.

## 8. What was not measured, and why it does not block DR4-03

- Completeness covers **9.02 % of the rows** by independent counts, and 48 of
  49 planned counts. The uncounted part is not assumed complete: the manifest
  and cache identity checks remain the only evidence there.
- The dense-cell origin is an indicator, not a conclusion.
- `astrometric_excess_noise_sig`, `astrometric_gof_al` and the IPD goodness-of-
  fit amplitude are not in the acquired 37 columns. Adding them would need a
  targeted acquisition, which the mission forbids without authorisation.
- No cluster catalogue, no VLBI parallax and no spectroscopic membership could
  be consulted from this machine.
- Uncertainty propagation and Monte-Carlo work are prepared (20 000 matrices)
  but not run: they belong to a later mission.

Each of these limits is stated in the report and in the machine-readable
results, so DR4-03 can consume the catalogue with the limits visible instead of
hidden.

## 9. Resources and kept evidence

| Item | Value |
| --- | --- |
| Server time | 1 250 s over 72 logged records (49 counts) |
| Covariance step | 17.8 s |
| Regions step | 9.6 s |
| Profiles step | 5.1 s |
| References step | 46.2 s |
| Report step | 2 s |
| Artifacts under `validations/dr4_02` | 183 MB, outside Git |

Kept: `results/*.json` (completeness, covariance, regions, profiles,
references), `queries/queries.jsonl` (every ADQL text, duration, byte count,
row count and SHA-256 of row responses), `profiles/dr4_profiles.parquet`
(the three masks), `work/covariance_sample.parquet` (20 000 matrices),
`work/hipparcos_match.parquet`, `work/density_maps.npz`,
`reports/dr4_02_report.html` and 19 SVG figures.

Recommendations for DR4-03 are listed in the mission report; this page is the
scientific record, not the plan.
