# Audit of the DR4 spatial and kinematic anomalies

This page answers one question: why does the DR4 catalogue show dense,
elongated concentrations that do not move, and why do they disappear in the
strict profile? Every number below was measured on the local artefacts by
`tools/audit_dr4_anomalies.py`; the full machine record stays outside the
repository, in `<DATA_DIR>/audits/dr4_anomalies/report.json`, because an
internal audit is not a publication.

Nothing was changed in the catalogue, the renderer, the selection criteria or
the profile thresholds. The audit reads, measures and reports.

## 1. Answer in one paragraph

The concentrations are not astrophysical. They are the projection of a large
population of faint sources whose astrometric solution is not the nominal
five-parameter one: 1 076 598 sources (57.73 %) have
`visibility_periods_used = 0`, no `ruwe`, no excess noise, no BP−RP colour and
no radial velocity, and their formal parallax error is 17 to 21 times smaller
than that of the nominal population at the same magnitude. They pass
`parallax ≥ 10 mas` and `parallax_over_error ≥ 10` because the error they are
divided by does not describe their real uncertainty, and their spurious
parallaxes of 10 to 45 mas place them at 3 to 60 pc. Because they follow the
source density of the Milky Way, they pile up along the galactic plane and
toward the galactic centre, where each 3.4 deg² cell becomes a radial filament
85 pc long and 0.4 pc wide. The strict profile removes them through
`visibility_periods_used ≥ 15`, `ruwe` and the excess noise; the standard
profile only removes the part with fewer than ten visibility periods, which is
why the main concentration survives it.

## 2. Provenance and status of the catalogue

Gaia DR4 is the **first principal data release** of the mission. ESA published
it on 2 December 2026 and describes the table inventory as still under
development ("The content of Gaia DR4, pending one final update, is described
here"; the content table is marked "under development", last update
14 September 2026). It is not a preliminary or simulated release. The extract
below is an official DR4 product, filtered by this project with the documented
ADQL criteria.

Institutional pages consulted on 9 December 2026:

- release and content: <https://www.cosmos.esa.int/web/gaia/dr4>
- `gaiadr4.gaia_source` data model:
  <https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html>
- Heidelberg TAP table list: <https://gaia.ari.uni-heidelberg.de/tap/tables>
- known issues: <https://www.cosmos.esa.int/web/gaia/dr4-known-issues>
- crowded fields: <https://www.cosmos.esa.int/web/gaia/dr4-crowded-fields>

| Fact | Value |
| --- | --- |
| File | `C:\GAIA_Data\DR4\raw\gaia_dr4_full_sky_100pc.parquet` |
| SHA-256 | `537637d4da6442273adf2b5f2ce2ff848e76e0cb777844955e8c6f2dc16fc768` |
| Size | 276 280 569 bytes |
| Rows | 1 864 797 |
| Columns | 37, declared in `config/releases.py` |
| Table | `gaiadr4.gaia_source`, Heidelberg TAP |
| Reference epoch | 2017.5 for every row (`ref_epoch`) |
| Duplicate identifiers | 0 |
| Duplicate positions (1e-5 deg) | 0 |
| `parallax < 10 mas` | 0 |
| `parallax_over_error < 10` | 0 |

The catalogue is a **selection**, not a volume-complete census: it is the set
of rows whose *measured* parallax is at least 10 mas and at least ten times its
formal error. It is an official Gaia DR4 extract, filtered by this project; it
is not a DPAC product and it is not published as one.

Two official properties of the table matter for everything below. First, ESA
states that "the parameters in this table are consolidated from several
different processing modules such that the best-suited model has been applied
for a given source". Second, the data model explains the value zero of
`visibility_periods_used`: "This field is always zero for sources with
astrometric parameters from Source Environment analysis and from non-single
star solutions, as the corresponding processing pipelines do not compute this
quantity." Zero is therefore a "not computed" marker, not a measurement of zero
periods. The per-row provenance is given by another column, `astrometry_origin`
(`all_source_astrometry`, `gaia_source_environment`, `crowded_field_source`,
non-single-star variants), which this extract does **not** carry. The solution
type is therefore not read here: it is only bounded by the published
indicators, never assumed.

Missing values, measured on the 1 864 797 rows: radial velocity 89.86 %,
BP−RP 75.49 %, `ruwe` and excess noise 57.73 %, `phot_bp_mean_mag` 74.01 %,
`phot_rp_mean_mag` 73.60 %, covariance 22 rows (0.0012 %). `ref_epoch`,
`visibility_periods_used`, `ipd_frac_multi_peak` and
`astrometric_n_good_obs_al` are complete.

## 3. Method

`tools/audit_dr4_anomalies.py` reads the local Parquet files only and writes
one JSON record. It uses the nested HEALPix index already encoded in the Gaia
identifier (`source_id >> 35`, then an integer shift), so the density map is
the archive's own cell assignment and not an approximation. The reusable
measurements live in `src/science/audit.py` and are covered by
`tests/test_audit.py`.

Reproduction:

```bash
.venv/Scripts/python.exe -m tools.audit_dr4_anomalies
```

## 4. Angular density

Level 5 of the nested grid: 12 288 cells of 3.36 deg².

| Quantity | DR4 | DR3 |
| --- | ---: | ---: |
| Median sources per cell | 31 | 25 |
| 99th percentile | 2 589 | 138 |
| Densest cell | 34 008 | 1 694 |
| Contrast (max / median) | 1 097 | 68 |

The contrast is stable across levels (679 at level 4, 1 379 at level 6), so it
is a real concentration in the data, not a cell-size artefact. The twelve
densest cells cover 40.3 deg² and hold 275 746 sources, 14.8 % of the
catalogue.

All twelve sit between galactic longitudes 355° and 5° and latitudes −2.4° and
−5.2°, i.e. on the galactic centre line of sight. Their content:

| Property | Value over the twelve cells |
| --- | --- |
| Median G | 19.8 to 20.4 |
| Median distance | 27.6 to 35.9 pc |
| Median `visibility_periods_used` | 8 to 9 |
| Sources with fewer than 10 visibility periods | 59 % to 72 % |
| Median `ruwe` (where published) | 3.0 to 3.7 |
| Median proper motion | 18 to 24 mas/yr |
| Radial extent (5–95 %) | 85 to 87 pc |
| Transverse extent (thinnest axis) | 0.36 to 0.44 pc |
| Radial / transverse ratio | 195 to 237 |
| Alignment of the longest axis with the line of sight | 1.00 |

A cloud 87 pc long and 0.4 pc wide, aligned with the line of sight, is a radial
filament: the signature of a distance error along a dense line of sight, not of
a bound structure. 79.3 % of the catalogue lies within 10° of the galactic
plane, against 32.1 % for DR3.

## 5. The two suspect populations

### 5.1 Sources without a nominal astrometric solution

| Fact | Value |
| --- | --- |
| `visibility_periods_used = 0` | 1 076 598 (57.73 %) |
| Of those, `ruwe` published | 0 |
| Sources with `visibility_periods_used > 0` and no `ruwe` | 11 |
| Median `astrometric_n_good_obs_al` | 161 (minimum 10) |
| Median distance | 61.8 pc (1st percentile 11.4 pc) |

In the dense cells of the galactic plane, where this population dominates, the
median G is 21.2, BP−RP is published for 12.4 % of the sources and the radial
velocity for 1.2 %.

The two indicators are the same population, but the counts differ by eleven and
must be quoted as counts, not as a percentage:

| Quantity | Count | Fraction |
| --- | ---: | ---: |
| Rows without `ruwe` (and without excess noise) | 1 076 609 | 57.7331 % |
| Rows with `visibility_periods_used = 0` | 1 076 598 | 57.7325 % |
| Rows with zero periods that publish `ruwe` | 0 | — |
| Rows with a positive period count and no `ruwe` | 11 | — |

Both fractions round to 57.73 %, which is exactly why the text now gives the
counts: the previous report wrote the rounded percentage twice for two
different populations, which reads like a contradiction. There is none: the
population is the same to within eleven rows.

The sources do have observations (median 161 good AL observations, minimum 10).
The data model explains the zero: the field is not computed by the Source
Environment and non-single-star pipelines. It does **not** say that the
parallax is invalid; it says that the very indicator used to judge it is not
produced.

**Named, not inferred (ACQ02, 9 December 2026).** The `astrometry_origin`
column is now local. The 1 076 609 rows without `ruwe` are exactly
1 061 587 `gaia_source_environment` + 11 796 `nss_two_body_orbit` + 3 214
`nss_multiple_orbits` + 11 `crowded_field_source` + 1 `nss_vim_fl`. `ruwe` is
published for every `all_source_astrometry` row (788 188) and for no other
origin. The population is a named processing origin, not a statistical
inference. See [science.md §19](science.md#19-astrometric-origin-of-the-dr4-extraction-acq02).

The decisive measurement is the formal error at fixed magnitude:

| G | Median parallax error, `visibility_periods_used = 0` | Median parallax error, `visibility_periods_used ≥ 10` | Ratio |
| --- | ---: | ---: | ---: |
| 19–20 | 0.121 mas | 2.049 mas | 17 |
| 20–21 | 0.162 mas | 3.350 mas | 21 |
| 21–22 | 0.322 mas | 5.520 mas | 17 |

At G ≈ 21 the two populations differ by a factor of 17 to 21 in formal
precision. A spurious parallax of 15 mas divided by 0.3 mas gives a
signal-to-noise of 50: the `parallax_over_error ≥ 10` cut, which is supposed to
guarantee a 10 % distance, cannot reject that population.

**Formal against real uncertainty.** The 0.322 mas and 5.520 mas above are
*formal* errors: the diagonal of the published covariance. They measure the
precision of the fit, not its accuracy, and they say nothing about a systematic
error common to all the transits of a source. The audit never converts a formal
error into a real one: it shows that the two populations are not on the same
scale, and that the indicator which would reveal the difference (`ruwe`, a
normalised residual) is not published for one of them. No real uncertainty is
estimated anywhere in this project, and the distance qualification in
[`science.md`](science.md#18-distance-qualification) does not pretend to give
one.

### 5.2 The 68 % statistic, resolved

The DR4-04 report wrote that 68 % of the sources with at least ten visibility
periods have a `ruwe`. That sentence contradicts the same report, which says
that every source with a positive period count has one. The denominators were
recomputed on the catalogue (9 December 2026):

| Quantity | Count | Share |
| --- | ---: | ---: |
| Rows with `visibility_periods_used ≥ 10` | 538 251 | — |
| Of those, with a published `ruwe` | 538 247 | **99.9993 %** |
| Of those, without a `ruwe` | 4 | 0.0007 % |
| Rows with a published `ruwe` | 788 188 | 42.27 % of the catalogue |
| Rows with a positive period count | 788 199 | — |
| Rows with a positive period count **and** ≥ 10 periods | 538 251 | 68.29 % of 788 199 |

The 68 % is real, but it is not the share of sources with a `ruwe`. It is the
share of the sources **that have a `ruwe`** which also have at least ten
periods. The exact ratio is **538 247 / 788 188 = 68.29 %**: 538 247 AGIS
sources have a `ruwe` and at least ten periods, out of 788 188 AGIS sources.
The denominator 788 199 used earlier is the count of rows with a positive
period count, which includes eleven non-AGIS rows; it is not the AGIS
population, and it must not be used for this ratio. The DR4-04 sentence
inverted the ratio. There is no contradiction: `ruwe` is published for 538 247
of the 538 251 sources with ten periods or more, and the four exceptions are
part of the eleven sources with a positive period count and no `ruwe`.

The official rule, quoted in full from the DR4 data model: "The ruwe is set to
null for sources that only have a two-parameter solution (N = 2)." The DR4
extract is consistent with it and with the Source Environment rows having no
AGIS solution: no row with zero periods publishes a `ruwe`, and no row with a
`ruwe` has zero periods.

**The four exceptions are named (DR4-06, 9 December 2026).** They are the four
`crowded_field_source` rows that the standard profile keeps. The standard
profile therefore holds **538 247 AGIS sources and 4 crowded-field sources**,
not 538 251 AGIS sources. The crowded-field module publishes
`visibility_periods_used` and the two fit indicators, but not `ruwe`, so these
four rows pass the standard criteria (ten periods, signal-to-noise, known
covariance) and fail the strict one, which asks for a `ruwe`. The two numbers
must not be used as if they described one population:

| Population | Sources | `ruwe` |
| --- | ---: | --- |
| `all_source_astrometry` with ≥ 10 periods | 538 247 | published |
| `crowded_field_source` with ≥ 10 periods | 4 | not published |
| **Standard profile** | **538 251** | 538 247 published |

### 5.3 Sources with few visibility periods

| `visibility_periods_used` | Sources | Median distance |
| --- | ---: | ---: |
| 0 | 1 076 598 | 61.8 pc |
| 5–9 | 249 948 | 15.6 pc |
| 10–14 | 216 070 | — |
| 15–19 | 33 060 | — |
| 20–29 | 76 381 | — |
| 30–60 | 212 740 | — |

The 5–9 group is a second, distinct anomaly: its median distance is 15.6 pc and
its 5th percentile 3.9 pc, so it creates the near-field pile-up. Within 5 pc
the catalogue holds 33 038 sources at a mean density of 63 pc⁻³, against about
0.1 pc⁻³ for the real solar neighbourhood; 336 sources are closer than
Proxima (1.30 pc). Of those 33 038, 22 095 have 5–9 visibility periods, 9 563
have at least 10, and 15 629 have `ruwe > 8.21`.

## 6. Distances

| Quantity | Value |
| --- | --- |
| Formula | `d = 1000 / parallax`, no correction, no prior |
| Median | 55.43 pc |
| 1st / 5th percentile | 3.99 / 7.97 pc |
| 95th / 99th percentile | 96.02 / 99.22 pc |
| Minimum | 0.32 pc |
| Maximum | 99.9999 pc |
| Sources below 5 pc | 33 038 |
| Sources below 10 pc | 137 397 |
| Sources above 90 pc | 229 426 |
| Density 0–5 pc | 63.1 pc⁻³ |
| Density 95–100 pc | 0.195 pc⁻³ |
| `abs(norm(x, y, z) − 1000/parallax)` | 2.8 × 10⁻¹⁴ pc |

The distance chain is internally exact: the Cartesian norm reproduces the
inverted parallax to floating-point precision, no source exceeds 100 pc, and no
parallax is zero, negative or non-finite (the cut forbids them). The problem is
not the arithmetic, it is the estimator: `1/ϖ` is unbiased in parallax and
strongly biased in distance, and a cut on measured parallax preferentially
keeps overestimated parallaxes (Luri et al. 2018). The near-field density
excess of a factor of about 600 is the quantitative size of that effect on this
extraction.

## 7. Kinematics

| Status | All sources | Dense cells | Rest |
| --- | ---: | ---: | ---: |
| Complete (proper motion and radial velocity) | 189 002 (10.14 %) | 17 536 (1.20 %) | 171 466 (42.48 %) |
| Partial (proper motion, no radial velocity) | 1 675 795 (89.86 %) | 1 443 648 (98.80 %) | 232 147 (57.52 %) |
| Unavailable | 0 | 0 | 0 |

No source lacks a proper motion and no position is invalid, so the "fixed"
count of the interface is never a missing-data count: it is the number of
partial sources, which the engine keeps still unless "Extrapolations
partielles" is enabled. In the standard profile that is 366 642 of 538 251
sources; in the concentrations it is 98.8 %.

Checks performed on the velocity chain:

- **`pmra` convention.** 276 112 identifiers are common to DR3 and DR4. The
  ratio `pmra(DR4) / pmra(DR3)` has a median of 0.99999 and a correlation of
  −0.008 with `cos δ`: DR4 publishes `pmra` already multiplied by `cos δ`, as
  DR3 does, and the engine's `A · pmra / ϖ` is correct.
- **Units and constants.** `A = 149 597 870.7 / 31 557 600 = 4.74047046`
  km s⁻¹ per (mas yr⁻¹)/mas; the resulting speeds have a median of 3.55 km s⁻¹,
  a 99th percentile of 85.3 km s⁻¹ and a maximum of 649 km s⁻¹, which is the
  expected range for a magnitude-limited nearby sample.
- **Epoch.** 2017.5 is read per row and used for propagation; the DR3 constant
  is never applied to DR4.
- **Partial propagation.** `v_r = 0` is an explicit hypothesis for the 89.86 %
  without radial velocity; the option exists in the interface and is off by
  default.
- **Transmission.** The kinematics stream carries `vx, vy, vz, status` as four
  float32 per source; the client validates the length, the finiteness and the
  status, and refuses a non-zero velocity for an unavailable source.

Why the concentrations do not move: 98.8 % of their sources are partial, so
they stay fixed while the 1.2 % with a radial velocity move. Their median
proper motion of 14 mas/yr at 30 pc is 2.0362 × 10⁻⁶ pc/yr, that is
**0.002036 pc per thousand years** (2.04 pc per million years). The previous
report wrote "2 pc per thousand years": that figure is wrong by a factor of
1 000 and it was editorial only — the code divides by the parallax in mas and
multiplies by 4.74047046 km s⁻¹, so the served velocity is correct. The error is
now locked by `tests/test_propagation_analytic.py` (Python, up to the served
buffer) and by `web/tests/time_science.test.mjs` (client engine). Enabling
partial extrapolation moves such a source by 0.2 pc over the 100 000-year
horizon: visible at close range, and enough to break a filament that is a
projection artefact.

## 8. Quality profiles

Counts recomputed from the catalogue; they match the interface exactly.

| Profile | Kept | Excluded | Quality | Missing | Both |
| --- | ---: | ---: | ---: | ---: | ---: |
| raw | 1 864 797 | 0 | 0 | 0 | 0 |
| standard | 538 251 | 1 326 546 | 1 326 546 | 0 | 22 |
| strict | 245 316 | 1 619 481 | 1 619 481 | 0 | 1 076 609 |
| custom | 463 753 | 1 401 044 | 1 401 040 | 4 | 1 076 605 |

Cumulative effect, in the order the profile applies its criteria:

| Criterion | Excluded | Kept after |
| --- | ---: | ---: |
| `visibility_periods_used ≥ 10` | 1 326 546 | 538 251 |
| `parallax_over_error ≥ 10` | 0 | 538 251 |
| covariance known | 22 | 538 251 |
| `visibility_periods_used ≥ 15` | 216 070 | 322 181 |
| `parallax_over_error ≥ 20` | 38 554 | 283 627 |
| `ruwe ≤ 8.211` | 10 636 | 272 991 |
| excess noise ≤ 0.931 mas | 13 044 | 259 947 |
| `ipd_frac_multi_peak ≤ 12` | 14 631 | 245 316 |

The overlaps matter: `visibility_periods_used ≥ 10` and the excess-noise cut
exclude 1 315 089 sources in common, and `visibility_periods_used ≥ 15` and the
excess-noise cut 1 526 525. The first criterion alone removes 71.1 % of the
catalogue, which is why the standard profile is a different catalogue and not a
cleaned version of the raw one.

Effect on the concentrations, measured as the density contrast of each
profile's own map:

| Profile | Contrast | Densest cell | Dense sources kept | Share of the profile |
| --- | ---: | ---: | ---: | ---: |
| raw | 1 097 | 34 008 | 1 461 184 | 78.4 % |
| standard | 421 | 10 102 | 272 934 | 50.7 % |
| strict | 2.5 | 50 | 22 828 | 9.3 % |
| custom | 310 | 7 444 | 203 773 | 43.9 % |

This reproduces the visual observation exactly: strong in raw, still visible in
standard, gone in strict, attenuated in custom. The custom profile keeps the
concentration because its thresholds (`ruwe ≤ 30.94`, excess ≤ 25.42 mas) are
loose and because 1 076 609 sources are excluded at least partly for a
*missing* indicator rather than for a bad one (1 076 605 of them also fail
another threshold).

The strict map is not empty, and its densest cells point at the Hyades — but the
identification needed a closer look. Cell 5/5884 (l = 180.59°, b = −21.75°)
holds 50 sources at a median distance of 48.7 pc, median `ruwe` 1.024, median
18 visibility periods. The published cluster centre is l = 180.1°, b = −22.3° at
about 47 pc (Gaia Collaboration 2018 gives 47.50 ± 0.15 pc; van Leeuwen 2009
gives 21.39 mas, 46.8 pc), so the position and the distance agree.

The dispersion does not: inside that cell the proper motion scatters by
59.6 mas/yr in right ascension and 55.2 mas/yr in declination, and the distance
by 16.5 pc. A cluster has an internal dispersion of a few mas/yr, not sixty. The
cell is a 3.4 deg² line of sight, not a member list. With a tight box (distance
46.8 ± 5 pc, proper motion within 4 mas/yr of the cluster mean of van Leeuwen
2009), 8 of its 50 sources match, 9 of the 44 sources of cell 5/5886 match, and
30 sources match in the whole strict map. That box is deliberately narrow: the
cluster is about 10 pc deep, so 30 is a lower bound, not a membership count.

What is demonstrated is therefore: the densest strict cells lie in the
direction and at the distance of the Hyades and contain a handful of sources
whose distance and proper motion match the cluster. What is **not** demonstrated
is that the cells are the cluster: most of their sources are field stars, and a
real membership selection (proper motion, parallax, photometry, radial velocity)
would be needed to claim a cluster detection.

## 9. DR3 comparison

Same selection, same volume, same estimator, same renderer.

| Quantity | DR3 | DR4 |
| --- | ---: | ---: |
| Sources | 372 226 | 1 864 797 |
| Median G | 15.67 | 20.96 |
| Median distance | 78.07 pc | 55.43 pc |
| Radial velocity published | 45.60 % | 10.14 % |
| BP−RP published | 93.65 % | 24.51 % |
| Within 10° of the plane | 32.07 % | 79.29 % |
| Density contrast (level 5) | 68 | 1 097 |
| Densest cell | 1 694 | 34 008 |

DR3 shows the same radial filament toward the galactic centre, at 76 to 77 pc,
with a radial/transverse ratio of 81 to 97 and an alignment of 1.00, but
twenty times weaker. The phenomenon is therefore not new; DR4 amplifies it
because its new population has formal errors small enough to pass the
signal-to-noise cut at faint magnitudes.

For the 276 112 identifiers present in both releases the astrometry agrees:
median parallax ratio 0.9978, median distance ratio 1.0022, median G difference
+0.025 mag.

**Identifier compatibility.** A shared `source_id` is not by itself an
astrophysical correspondence: the identifier is unique *within* a release. Two
checks were run before reading the matched and unmatched sets.

- *Positions of the matched identifiers.* The median angular separation is
  0.139 arcsec (95th percentile 0.47 arcsec, 99th 0.85 arcsec). 1 811 of the
  276 112 pairs (0.66 %) are more than 1 arcsec apart, with a maximum of
  12.97 arcsec; those need individual checking before any comparison. A
  separation of a few tenths of an arcsec is what a 1.5-year epoch difference
  produces for a star with a proper motion of a few tens of mas/yr, plus the
  astrometric re-solution between releases.
- *Unmatched DR4 rows.* Of the 1 588 685 DR4-only sources, 16 370 (1.03 %)
sit within 1 arcsec of a DR3 source and 3 468 (0.22 %) within 0.1 arcsec. A
renumbering would put almost all of them on top of a DR3 position; 98.97 %
have no DR3 counterpart within 1 arcsec. The DR4-only population is therefore
genuinely additional, not a renumbering artefact.

The 1 588 685 DR4-only sources are the anomaly: median G 21.31, 82.41 % with
fewer than ten visibility periods, 33.3 % with a published `ruwe`, 11.6 % with a
colour, 0.87 % with a radial velocity, median distance 50.05 pc.

DR3 cannot be compared on quality indicators: its extract carries ten columns
and no `ruwe`, excess noise or visibility periods. Any DR3/DR4 quality
comparison needs the DR3 columns to be acquired first (MR02).

## 10. Rendering chain

The concentration exists in the catalogue before any rendering:

- the served positions are float32, finite, with a maximum radius of
  99.9999 pc, and the density contrast after conversion is still 1 097;
- the median absolute magnitude is 17.52 (17.88 in the dense cells, 12.08
  elsewhere), so the suspect population is about six magnitudes fainter than
  the rest and is drawn as small points;
- at 50 pc its median apparent magnitude is 21.0, below the default graphic
  magnitude limit of 18, which is why it is hard to see star by star in
  immersive navigation while remaining visible as a mass.

No renderer change was made and none is needed to explain the observation.

## 11. What is demonstrated, what is not

**Demonstrated.** The concentrations are radial filaments aligned with the line
of sight; they coincide with the galactic plane and the galactic centre; they
are made of faint sources with few or zero visibility periods, no colour, no
radial velocity and, where published, a high `ruwe` and a high excess noise;
their formal parallax errors are 17 to 21 times smaller than those of the
nominal population at the same magnitude; the strict profile removes them; the
densest strict cells lie in the direction and at the distance of the Hyades;
the distance and velocity arithmetic is exact and the `pmra` convention is
correct.

**Bounded, not proven.** The audit shows that the dominant component of the
concentrations is a projection artefact of a poorly characterised population.
It does not show that every source of those cells is spurious: a real overdensity
behind the filament would be invisible in this test, and the residual structure
that survives the strict profile is not analysed beyond its position, distance
and proper-motion dispersion. "Not astrophysical" must be read as "the excess
is produced by the distances", not as "no star there is real".

**Not demonstrated.** The exact pipeline that produced the `visibility_periods_used = 0`
rows: the extract does not carry `astrometric_params_solved`, so the solution
type is inferred from the missing indicators, not read. The fraction of the
near-field pile-up that is truly spurious is not measured source by source: no
independent distance is available for those rows. The physical reality of the
residual structure that survives the strict profile is not assessed beyond the
Hyades identification.

**Unavailable.** `astrometric_params_solved`, `astrometric_sigma5d_max`,
per-CCD weights, epoch photometry, variability classification: not acquired,
and not invented.

## 12. Recommended corrections, by priority

1. **Do not present the raw DR4 catalogue as a 100 pc census.** It is a
   parallax selection dominated, at faint magnitudes, by sources whose formal
   errors do not describe their real uncertainty. The interface and the
   documentation must say so where the counts are shown.
2. **Make `visibility_periods_used ≥ 10` the minimum for any scientific use**,
   and state that it removes 71.1 % of the extraction. This is already the
   standard profile; the point is to stop treating raw as a science product.
3. **Acquire `astrometry_origin`, `astrometric_params` and
   `astrometric_sigma5d_max`** in the next extraction. The first names the
   pipeline that produced the astrometry, which is the column that decides the
   question; the second is the DR4 name of the solution-type bitmask (DR3
   called it `astrometric_params_solved`, which does **not** exist in DR4); the
   third gives a scale-free quality measure for the rows without `ruwe`. This
   is an acquisition decision (ACQ02), not a code change. See
   [acq02.md](acq02.md).
4. **Add a distance-quality flag to the interface**: a source with
   `visibility_periods_used < 10` or `ruwe > 8.21` should be marked as a
   poorly constrained distance, not only filtered out by a profile.
5. **Do not add a Lutz–Kelker correction** before the selection function is
   understood: with 57.7 % of the rows in an uncharacterised population, a
   Bayesian distance would give a false sense of rigour.
6. **Keep the strict profile as the reference for visual comparisons** and
   document that its top cells are the Hyades, so a user can check the
   behaviour against a known cluster.

None of these is implemented here: the brief asks for an audit and a justified
plan, and the corrections need a human decision.

## 13. Limits of this audit

- One catalogue, one extraction date; no independent astrometric reference was
  queried.
- The density map uses the identifier's HEALPix cell, not a recomputed sky
  position; a source whose identifier and position disagree by one pixel would
  be counted in the identifier's cell. The DR4-02 check measured 2 % of such
  edge cases in one pilot region.
- The "dense cell" threshold (5 × median) is a descriptive choice, not a
  statistical detection; the contrast and the top-cell tables do not depend on
  it.
- No frame rate was measured: the audit did not touch the renderer, and the
  available browser renders on SwiftShader, which says nothing about the
  Intel Arc 140V. GPU figures belong to PERF02.
- The audit results are stored under `<DATA_DIR>/audits/dr4_anomalies` and are
  not committed.
