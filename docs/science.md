# Scientific methods

This document states what GAIA Explorer computes, with the formulas, the
variables, the units, and the assumptions behind them. It separates three
things that are easy to confuse:

- **Model hypotheses** — choices about the physics or the statistics.
- **Implementation choices** — how the code realises them (thresholds, split
  strategy, numeric types).
- **Validated results** — what has actually been checked, and how.

Status of this document: derived from the code at the current commit and from
the unit tests. No independent astrometric cross-validation against an external
catalogue has been performed. Every formula below was re-read against the
implementation on 1 December 2026 and the published constants were recomputed
numerically; that is an internal review, not an independent expert assessment.

---

## 1. Catalogue selection

### 1.1 Source table and columns

Table `gaiadr3.gaia_source` from Gaia DR3, queried over TAP. Ten columns are
retained: `source_id`, `ra`, `dec`, `parallax`, `parallax_error`, `pmra`,
`pmdec`, `radial_velocity`, `phot_g_mean_mag`, `bp_rp`.

Units follow the Gaia DR3 data model: degrees for `ra`/`dec`, milliarcseconds
for `parallax` and `parallax_error`, mas/yr for `pmra` (which already includes
the cos δ factor) and `pmdec`, km/s for `radial_velocity`, magnitudes for
`phot_g_mean_mag` and `bp_rp`.

### 1.2 Parallax cut

```text
parallax >= 1000 / radius_pc
```

With `radius_pc = 100`, the cut is ϖ ≥ 10 mas. Because distance is estimated as
d = 1000/ϖ (ϖ in mas), this restriction keeps sources whose **estimated**
distance is at most the requested radius.

Two distinct things must not be conflated:

- It is a cut in **parallax** space, not in true distance space.
- Applied to measurements with errors, a parallax cut preferentially retains
  objects whose parallax is overestimated, and therefore biases the retained
  sample towards underestimated distances and inflated space densities. This
  truncation effect is discussed in Luri et al. (2018), which shows the effect
  of imposing a lower limit on observed parallax.

### 1.3 Signal-to-noise cut

```text
parallax_over_error >= 10
```

i.e. a relative parallax uncertainty of 10 % or better. It is a hard condition
both in the ADQL query and in the region validator
(`minimum S/N = 10`, with a tolerance of 1e-5 for floating-point comparison).

**What is established:** the cut is present in the code, it is enforced twice,
and 100 % of the 372,226 sources in the reference catalogue satisfy it
(measured on 2026-12-01).

**What is not established:** no record exists in the repository of a study
that optimised this threshold. The project does not claim a derivation. It is
a conservative, commonly used significance cut; anyone reusing the catalogue
should treat it as a selection function, not as a quality guarantee.

### 1.4 Row limit

Each ADQL query uses `SELECT TOP 10000` (the `limit` parameter, default 10000).
Reaching that limit is treated as a **failure signal**, not as a valid result:
the region is subdivided instead of being accepted truncated. Note that the
query has no `ORDER BY`, so if the limit were accepted the retained subset
would be arbitrary.

---

## 2. HEALPix partitioning

### 2.1 Why identifiers, not cone searches

The sky is split with HEALPix (Górski et al. 2005). Instead of issuing a cone
search per region, the code exploits the fact that a Gaia `source_id` embeds
the HEALPix index of the source.

For Gaia DR1/DR2/DR3 the identifier is a 64-bit integer built as:

- bits 36–63: HEALPix index (nested scheme) at level 12 (Nside = 4096),
- bits 33–35: data processing centre code,
- bits 8–32: running number within the pixel,
- bits 1–7: component number.

The HEALPix index at any level n ≤ 12 is therefore obtained by integer
division:

```text
pixel(n) = source_id / (2^35 * 4^(12 - n))
```

The implementation uses the algebraically identical factor

```text
factor(n) = 2^(59 - 2n)
```

and selects a region by the half-open identifier range

```text
pixel * factor(n)  <=  source_id  <  (pixel + 1) * factor(n)
```

**Verified:** the identity `2^(59-2n) == 2^35 * 4^(12-n)` holds for every
n in 0…12, and the resulting divisors match the published table
(level 12 → 34,359,738,368; level 8 → 8,796,093,022,208;
level 2 → 36,028,797,018,963,968).

**Consequence and caveat:** a region is an **identifier interval**, which
approximates a sky cell through the nested HEALPix scheme. It is not an exact
geometric cut on right ascension and declination. Sources whose identifier
falls in the interval are, by construction, those whose level-12 pixel descends
from that cell, but the code does not recompute sky coordinates to check
membership; the validator only checks that `ra` and `dec` are finite and within
their nominal ranges.

### 2.2 Level range

| Parameter | Value | Meaning |
|---|---|---|
| `HEALPIX_LEVEL` | 2 | initial level, 192 regions over the full sky |
| `MAX_HEALPIX_LEVEL` | 8 | maximum refinement, 786,432 regions |
| `TEST_PIXELS` | 21 | number of regions used in the non-full-sky sample mode |

Each subdivision replaces one region by its four children (nested scheme),
so level n + 1 has four times as many cells and each cell covers a quarter of
the parent's identifier interval.

### 2.3 ADQL query

```sql
SELECT TOP {limit}
    source_id, ra, dec, parallax, parallax_error,
    pmra, pmdec, radial_velocity, phot_g_mean_mag, bp_rp
FROM gaiadr3.gaia_source
WHERE source_id >= {lower_id}
    AND source_id < {upper_id}
    AND parallax >= {min_parallax}
    AND parallax_over_error >= 10
```

`min_parallax = 1000 / radius_pc`. The query is sent as a TAP `doQuery`
synchronous request with `FORMAT=votable`; the response is parsed with
`astropy.io.votable` and its `QUERY_STATUS` is checked (`OK`, `OVERFLOW`,
`ERROR`). An `OVERFLOW` status is handled exactly like a row-count overflow:
the region is subdivided.

### 2.4 Adaptive subdivision

A region is subdivided into four children when:

- the query returns `>= limit` rows, or
- the TAP service reports `OVERFLOW`, or
- the request times out on its second attempt (at most two successive
  timeout-driven splits, `MAX_TIMEOUT_SPLITS = 2`).

If the maximum level is reached, a `RuntimeError` is raised rather than
accepting an incomplete region. A `.split` marker file next to the cache entry
records that the parent was divided, so a later run goes straight to the
children.

### 2.5 Duplicate and loss prevention

Four independent mechanisms:

1. **Exact partition.** The four child identifier intervals tile the parent
   interval without overlap and without gap, so a source can belong to exactly
   one child.
2. **Duplicate check.** After concatenating children, the code raises if any
   `source_id` is repeated; the final catalogue is checked the same way.
3. **Recovery before re-download.** `recover_cached_subtree()` rebuilds a
   parent region from its fully cached children, and validates the result, so a
   partially cached tree is never re-queried blindly.
4. **Region validation.** Each region is validated before being written
   (identifier range, uniqueness, finiteness, parallax cut, S/N cut). An
   invalid region is never cached, and an invalid cache entry is treated as
   absent.

**Validated:** the reference catalogue has zero duplicate `source_id` values
(measured). **Not validated:** completeness against an external source; the
project has no independent count for the same sky volume.

---

## 3. ICRS coordinates to Cartesian space

```text
d  = 1000 / ϖ
x  = d · cos δ · cos α
y  = d · cos δ · sin α
z  = d · sin δ
```

| Symbol | Meaning | Unit |
|---|---|---|
| ϖ | parallax | mas |
| d | estimated distance | pc |
| α, δ | right ascension, declination (ICRS) | rad (converted from deg) |
| x, y, z | heliocentric Cartesian position | pc |

Sources with non-finite values, non-positive parallax, or invalid `ra`/`dec`
are dropped before the computation; the API additionally refuses to start if
the count changes, so a silent loss would be detected.

The frame is ICRS with the Sun at the origin. No correction for the solar
motion relative to the local standard of rest is applied.

---

## 4. Kinematics

### 4.1 Local orthonormal basis

For each source the code builds:

```text
r̂   = ( cos δ cos α,  cos δ sin α,  sin δ )
ê_α = ( −sin α,       cos α,       0     )
ê_δ = ( −sin δ cos α, −sin δ sin α, cos δ )
```

### 4.2 Velocity vector

```text
v = v_r · r̂  +  (A · μ_α* / ϖ) · ê_α  +  (A · μ_δ / ϖ) · ê_δ
```

| Symbol | Meaning | Unit |
|---|---|---|
| μ_α* | proper motion in RA, already multiplied by cos δ (`pmra`) | mas/yr |
| μ_δ | proper motion in Dec (`pmdec`) | mas/yr |
| v_r | radial velocity | km/s |
| A | `AU_KM / YEAR_SECONDS` | km/s |
| v | space velocity | km/s |

`A = 149,597,870.7 / 31,557,600 = 4.74047046 km/s`, the factor that converts
(mas/yr)/mas into km/s.

### 4.3 Constants used

| Quantity | Value | Source in code |
|---|---|---|
| Astronomical unit | 149,597,870.7 km | `AU_KM` |
| Julian year | 365.25 × 86400 = 31,557,600 s | `YEAR_SECONDS` |
| Parsec in km | (648000/π) · AU = 3.0856775815 × 10¹³ km | `PC_KM` |
| km/s to pc/yr | 1.0227121650 × 10⁻⁶ pc/yr per km/s | `KM_S_TO_PC_YEAR` |
| pc to light-year | 3.261563777 | `PC_TO_LY` |
| Reference epoch | J2016.0 | `GAIA_REFERENCE_EPOCH` |

Velocities are stored twice: in km/s and in pc/yr, the latter used for
propagation.

### 4.4 Missing radial velocities

`radial_velocity` is not available for every source. In the reference
catalogue **169,740 sources (45.6 %) have a radial velocity and 202,486
(54.4 %) do not** (measured 2026-12-01).

Three states are distinguished:

| `motion_status` | Meaning | Velocity used for propagation |
|---|---|---|
| 0 | Unavailable: position invalid, or proper motion missing | none (source stays fixed) |
| 1 | Partial: proper motion available, radial velocity missing | tangential only, with v_r := 0 |
| 2 | Complete: proper motion and radial velocity available | full vector |

**Hypothesis made explicit:** for partial kinematics, setting v_r = 0 is a
hypothesis, not a measurement. It produces a trajectory that is correct in the
tangential plane and wrong along the line of sight. The API exposes the counts
so that any ranking built on this data can be qualified.

---

## 5. Time propagation

```text
r(t) = r_0 + v · Δt
```

with Δt in Julian years relative to J2016.0, `v` in pc/yr, and |Δt| ≤ 100,000
years (`MAX_SIMULATION_YEARS`). Epochs outside that window are rejected with a
`ValueError`.

This is rectilinear uniform motion: no Galactic acceleration, no gravitational
binding, no perspective effects from the changing distance. Over 100,000 years
the neglect of Galactic acceleration is the dominant physical limitation.

Sources with `motion_status = 0` are not propagated. Partial sources are
propagated only if explicitly requested (`include_partial`), which the API never
does for the encounter rankings.

---

## 6. Close encounters

For a source with position r and velocity v relative to the Sun, both constant,
the squared distance is minimised analytically:

```text
t* = − (r · v) / (v · v)
d_min = | r + t* · v |
```

| Symbol | Meaning | Unit |
|---|---|---|
| t* | time of closest approach relative to J2016.0 | yr |
| d_min | minimum distance | pc |
| epoch | J2016.0 + t* | yr |

Degenerate cases are handled explicitly: `v·v = 0` produces no result, and
non-finite values are filtered out. Results are then restricted to
|t*| ≤ `max_years` (≤ 100,000 yr) and optionally to past or future
encounters, sorted by increasing `d_min`, and truncated to `limit`
(default 50, maximum 1000).

Only sources with `motion_status = 2` participate. The API response states
`"model": "linear_uniform_motion"`, `"uncertainties_propagated": false` and
`"quality_validated": false`, and these fields are not cosmetic: the ranking is
a list of **candidates** computed under the stated model, not a set of
predictions.

---

## 7. Photometry and the Hertzsprung–Russell diagram

Absolute magnitude in the Gaia G band:

```text
M_G = m_G − 5 · log10(d / 10)
```

with `m_G = phot_g_mean_mag` (mag) and `d` in pc; the 10 pc reference distance
is the standard definition. Sources with non-finite magnitude or distance, or
with d ≤ 0, get no absolute magnitude (NaN) instead of an invented value.

The HR diagram plots `M_G` against the colour index `BP − RP` (`bp_rp`), both
taken from the catalogue. No extinction correction is applied and no
bolometric correction is computed, so the diagram is a raw observational
colour–magnitude diagram, not a theoretical HR diagram.

---

## 8. Stellar colours

Display colours are produced by linear interpolation of `BP − RP` over seven
reference anchors:

| BP − RP | RGB |
|---|---|
| −0.5 | 145, 181, 255 |
| 0.0 | 190, 211, 255 |
| 0.5 | 240, 244, 255 |
| 0.82 | 255, 244, 218 |
| 1.5 | 255, 210, 143 |
| 2.5 | 255, 163, 107 |
| 4.0 | 230, 109, 72 |

Sources without a colour index get a neutral grey (150, 150, 150).
**These colours are illustrative**: they are a visual aid, not a physical
colour temperature or a calibrated rendering. No atmosphere, no photometric
calibration and no gamma correction are modelled.

---

## 9. Numerical precision

| Stage | Type |
|---|---|
| Catalogue on disk | float64 (Parquet), `source_id` int64 |
| Scientific computations | float64 (positions, velocities, statistics) |
| Buffers sent to the browser | float32 little-endian |
| Colours | uint8 |

Practically: interactive measurements derived from the float32 buffers (for
example the distance tool) carry roughly seven significant digits, while the
server-side catalogue keeps double precision. Any figure quoted to more than
about seven digits from the interface would overstate the available precision.

---

## 10. What is validated, and what is not

**Verified by automated tests (440 Python tests at this commit):** the
coordinate and velocity formulas on synthetic inputs, the analytic closest
approach, the propagation limits and rejections, the region validator, the
subdivision and recovery logic, the duplicate detection, the API contracts and
the security headers.

**Verified by measurement on the reference catalogue:** 372,226 sources, zero
duplicate identifiers, 100 % satisfying the parallax and S/N cuts, 45.6 % with a
radial velocity, maximum estimated distance 100.00 pc.

**Not validated:** agreement with an independent astrometric catalogue,
completeness of the extraction, correctness of individual distances beyond the
parallax inversion, and the physical realism of propagated positions over
100,000 years. No such validation is claimed anywhere in the project.

---

## 11. Limitations and biases

1. **Distance from parallax inversion.** `d = 1000/ϖ` is a first-order
   estimator with no prior and no error model. It is biased for low
   signal-to-noise parallaxes and produces undefined distances for ϖ ≤ 0. The
   S/N cut limits but does not remove the problem; Luri et al. (2018) recommend
   treating this as an inference problem, preferably Bayesian.
2. **Truncation bias.** A parallax cut selects preferentially on the measured
   value, which biases the retained sample (see §1.2).
3. **No uncertainty propagation.** See §12.
4. **Rectilinear propagation.** Galactic acceleration and stellar
   interactions are ignored over 100,000 years.
5. **Partial kinematics.** 54.4 % of the reference catalogue has no radial
   velocity; their propagated positions assume v_r = 0.
6. **Untrusted individual quality.** Gaia publishes quality indicators
   (`ruwe`, excess noise, etc.) that this project does not yet read or filter
   on.
7. **No extinction correction.** Reddening affects `BP − RP` and `M_G` for
   distant or low-latitude sources.
8. **Illustrative colours.** §8.

---

## 12. Uncertainty propagation

There is currently **no** propagation of the astrometric uncertainties,
covariances, or radial velocity uncertainties into any derived product:
distances, velocities, propagated positions, encounter times and distances are
all point estimates. The API states this explicitly
(`"uncertainties_propagated": false`).

Consequently, the encounter rankings cannot be read as statistically
significant detections. A source at 50 pc with a 10 % distance uncertainty has
a distance uncertainty of 5 pc, which is larger than the closest-approach
distances typically reported.

---

## 13. References

Consulted for this document:

1. **Gaia Collaboration, Vallenari A. et al. (2023)**, *Gaia Data Release 3.
   Summary of the content and survey properties*, A&A 674, A1.
   <https://doi.org/10.1051/0004-6361/202243940> — consulted.
2. **Luri X. et al. (2018)**, *Gaia Data Release 2. Using Gaia parallaxes*,
   A&A 616, A9. <https://doi.org/10.1051/0004-6361/201832964> — consulted.
3. **Gaia DR3 data model, `gaia_source` table**, ESA.
   <https://gea.esac.esa.int/archive/documentation/GDR3/Gaia_archive/chap_datamodel/sec_dm_main_tables/ssec_dm_gaia_source.html>
   — the live page was unavailable on 2026-12-01 (archive closed for the DR4
   deployment); the `source_id` bit layout and the level-12 HEALPix statement
   were read from the search index of the same GDR3 page and from the
   identical wording in the GDR1/GDR2 data model pages.
4. **GAVO, table note for `gaia.dr3lite`**,
   <https://dc.g-vo.org/tableinfo/gaia.dr3lite> — consulted for the published
   integer divisors per HEALPix level.
5. **ESA, Gaia data licence**, <https://www.cosmos.esa.int/web/gaia-users/license>
   and ESDC terms <https://www.cosmos.esa.int/web/esdc/terms-and-conditions> —
   consulted.

Cited but **not consulted in full** (reference only, no claim is based on their
contents beyond the general method they define):

6. **Górski K. M. et al. (2005)**, *HEALPix: A Framework for High-Resolution
   Discretization and Fast Analysis of Data Distributed on the Sphere*,
   ApJ 622, 759. <https://doi.org/10.1086/427976>
7. **Wenger M. et al. (2000)**, *The SIMBAD astronomical database*,
   A&AS 143, 9. <https://simbad.cds.unistra.fr/simbad/> — the citation is the
   one requested by SIMBAD itself.

No other scientific reference is used. In particular, the project does not
claim that its S/N threshold, its 100 pc radius, or its propagation horizon
derive from any published recommendation.

## 14. Noms, alias et désignations

A Gaia identifier is the only identity the catalogue carries. Common names are
a service, not a measurement, and they are handled as such.

**Normalisation.** A query is folded with NFKC, case folding, accent removal,
apostrophe and whitespace unification, and the removal of a leading French
article (*l'*, *la*, *le*). The folded form is used for lookup only: the value
returned to the user is always the original, unmodified string. Identifiers
(Gaia, HIP, HD, GJ, 2MASS, …) are matched on their exact characters, because
`GJ 551` and `GJ 551.1` are different objects.

**Documented aliases.** French and composite forms that no catalogue stores as
such (`Proxima du Centaure`, `Étoile de Barnard`, `Alpha Centauri C`) come from
a small curated table, `src/science/name_aliases.py`, where each entry states
the canonical name and why the alias is legitimate. The table is not a
translation engine: an alias exists only where a documented correspondence
exists.

**Verification.** SIMBAD is asked for the identifiers of `Gaia DR3 <id>`. The
answer is accepted only if it contains that exact string. This rejects the traps
of the domain: a multiple system, one of its components, a nearby object with a
similar position, or a name SIMBAD resolves to a different star. No association
is ever made from positional proximity or textual resemblance.

**Suggestions.** A separate, purely local index (`name_suggestions.py`) ranks
what the caches already contain, so that a partial or mistyped query still
leads to the right star: exact name, exact alias, then prefix, partial and
approximate matches (bounded Levenshtein distance, same initial letter). The
index is rebuilt from the caches and the alias table whenever they change;
nothing is guessed into it. This is why `Barnard` now proposes
`Barnard's Star` while the resolver still refuses to settle the bare surname
on its own — a suggestion is offered, never applied.

**Completeness.** The list is exhaustive for what SIMBAD indexes — a few hundred
catalogues, not all of astronomy. Cross-identifications that only exist in
catalogues SIMBAD does not ingest are therefore absent, and the interface says
so rather than claiming universality. Provenance (SIMBAD, server) and the
retrieval date are stored with the data and displayed.

**Cache.** `CACHE_DIR/simbad/designations.json` holds validated answers with
their timestamp. Only `ok` answers are stored; a network failure is never
recorded as an absence, so the next attempt can succeed. The file lives outside
the repository (data policy: heavy data under `C:\GAIA_Data`).

**Limits.** SIMBAD designations are bibliographic labels: they identify an
object, not a component. For a resolved multiple system the identifiers may
describe the system rather than the individual Gaia source, which is why the
provenance and the exact queried identifier are shown alongside the list.

## 15. Illustrative apparent magnitude and point size (DA-R16)

The client gives a star a displayed brightness and a displayed size. Neither is
a measurement, and neither modifies a Gaia value.

**Model.** The apparent magnitude is estimated from the Gaia absolute magnitude
along the line of sight, using the distance from the camera to the star's
simulated position:

    m_app = M_G + 5 · log10(d_cam / 10)

This is the distance modulus of Pogson's law. It assumes no extinction and no
photometric band correction beyond the G band the catalogue already carries; it
is a display convenience, not an observed apparent magnitude.

**Compression.** A raw flux ratio would saturate the screen. Each variant
compresses the magnitude into a bounded brightness:

    b = 10 ^ clamp(pente · (référence − (m_app − exposition)), min, max)
    taille  = clamp(gainTaille · b ^ gammaTaille, tailleMin, tailleMax) pixels
    opacité = clamp(gainOpacité · b ^ gammaOpacité, alphaMin, alphaMax)

The clamp bounds prevent any divergence when a star passes very close to the
camera (`d_cam` is floored at 0.001 pc). The exposure slider shifts `m_app`
before compression and is a purely visual control.

**Missing data.** Sources without a finite absolute magnitude are drawn as a
fixed 1 px point at low opacity; they are never removed from the catalogue, from
the counts, from the HR diagram or from the rankings. The photometric mode can be
disabled entirely, which draws every visible source as a 1 px point at 0.35
opacity.

**Visibility threshold.** The magnitude limit (`uMagnitudeLimit`, default 18) is
a *graphic* threshold computed from the same illustrative apparent magnitude. It
is independent of the scientific filters, which act on the catalogue data
(distance, M_G, BP−RP, signal-to-noise, availability) and are applied to the
`visible` attribute; disabling the photometric mode restores every source.

**Colour.** The point colour is the BP−RP colour of the star, converted to linear
RGB once at load. It is never altered by distance. Only the diffuse part (halo,
bloom, spikes) may drift towards amber by a per-variant amount; the core keeps
the scientific colour, and the night-vision mode replaces all colours with a
single red ramp, which the interface labels as a visual mode.

**Sizes.** `tailleMin`–`tailleMax` (1–32 px) bound the illustrative diameter. No
relation with a stellar radius is claimed: the catalogue does not carry one.

## 16. Gaia DR4 conventions (DR4-03)

The catalogue served by default is still DR3. DR4 is a visible, explicit choice
in the release selector, and the two are never mixed: one release and one
quality profile are active at a time, identified by a generation hash that every
catalogue request carries.

**Epoch.** DR4 publishes `ref_epoch` per source. The application reads it row by
row and propagates from it; this extraction happens to carry a single value,
2017.5, but no code assumes that. DR3 keeps its J2016.0 constant.

**Missing values.** RUWE and the astrometric excess noise are absent for 57.73 %
of the DR4 sources, the radial velocity for 89.86 %, the BP/RP magnitudes for
74.01 %; `ipd_frac_multi_peak`, `visibility_periods_used` and `ref_epoch` are
complete, and the covariance is incomplete for 22 sources. An absent value stays
`null` and is named as unavailable; it is never replaced by zero and never
counted as a bad measurement.

**Quality profiles.** Four profiles select sources without altering the
catalogue: raw (everything), standard, strict, custom (configurable thresholds).
Their definitions, thresholds and measured counts are in
[multirelease.md](multirelease.md); the split between "excluded for quality" and
"excluded for a missing indicator" is part of every report, because the two mean
different things.

**Overdensities.** The ten regions measured in DR4-02 remain measurements, not
explanations: the caveat, the parallax-derived distance and the non-commutation
of galactic medians are shown with the table.

## 17. The DR4 concentrations: measured cause

The dense, elongated concentrations visible in the raw DR4 profile are not
astrophysical. They are radial filaments aligned with the line of sight, made
of faint sources whose astrometric solution is not the nominal five-parameter
one. The full measurement, with its tables and its limits, is in
[audit_dr4_anomalies.md](audit_dr4_anomalies.md); the reusable measurements are
in `src/science/audit.py` and the reproduction script is
`tools/audit_dr4_anomalies.py`.

Four numbers carry the result:

- 1 076 598 sources (57.73 %) have `visibility_periods_used = 0` and no `ruwe`;
- at G = 21–22 their median formal parallax error is 0.322 mas, against
  5.520 mas for the sources with at least ten visibility periods, a factor of
  17;
- the twelve densest 3.4 deg² cells, all within 5° of the galactic centre, hold
  275 746 sources in a cloud 87 pc long and 0.4 pc wide, aligned with the line
  of sight;
- the density contrast falls from 1 097 (raw) to 421 (standard), 2.5 (strict)
  and 310 (custom), which reproduces the visual behaviour of the four profiles.

The `parallax_over_error ≥ 10` cut is not wrong in itself: it is applied to an
error that does not describe the real uncertainty of that population, and the
indicators that would reveal it are exactly the ones not published for those
rows. No threshold was changed and no correction was applied; the recommended
corrections are listed in the audit page and need a human decision.

## 18. Distance qualification (DR4-05)

The distance stays `1000 / parallax`, with no correction and no prior. A
qualification is added per source, so the interface can say what that number is
worth instead of showing it bare. It is computed once per catalogue generation
(`src/science/distance_quality.py`), stored as a column (`distance_quality`),
published in `/api/metadata` and shown in the inspector.

| Level | Condition | Justification |
| --- | --- | --- |
| qualified | `visibility_periods_used ≥ 10`, `ruwe ≤ 8.211`, excess noise ≤ 0.931 mas, `ipd_frac_multi_peak ≤ 12`, covariance known | Every published indicator passes the percentiles measured on the reference field (DR4-02) |
| caution | `visibility_periods_used ≥ 10`, but one indicator is missing or above its percentile | The solution is nominal but one check cannot be passed |
| insufficient | `1 ≤ visibility_periods_used ≤ 9` | The DR4 data model states that a value below ten means the parallax "could be more vulnerable to errors … not reflected in the formal uncertainties" |
| undetermined | `visibility_periods_used = 0` | The field is not computed by the Source Environment and non-single-star pipelines; the column that would decide (`astrometry_origin`) is not acquired yet |

Measured on the 1 864 797 rows: 247 526 qualified (13.27 %), 290 725 with
caution (15.59 %), 249 948 insufficient (13.40 %), 1 076 598 undetermined
(57.73 %).

The thresholds are the ones already declared in `config/profiles.py`; no new
number is introduced. The level is **not** a calibrated probability, and the
API says so (`calibrated: false`, plus a caveat). It is a reading of published
indicators with measured thresholds, and it does not replace a Bayesian
distance inference or an external validation.

## 19. Astrometric origin of the DR4 extraction (ACQ02)

Five columns were acquired for the 1 864 797 existing identifiers, one batch of
1 000 at a time: `astrometry_origin`, `astrometric_params`,
`astrometric_sigma5d_max`, `astrometric_gof_al`, and the join key `source_id`.
The acquisition took 1 h 17 min, 1 865 batches, no failed batch, 337.5 MB
received, and produced a 21.1 MB Parquet file joined by `source_id` with no
missing identifier. The catalogue itself was not modified: its SHA-256 is still
`537637d4…fc768`.

### 19.1 Inventory

| `astrometry_origin` | Sources | Share | G p50 | `ruwe` | `vpu = 0` | BP−RP | RV |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `all_source_astrometry` | 788 188 | 42.27 % | 19.80 | 100 % | 0 | 53.6 % | 21.8 % |
| `gaia_source_environment` | 1 061 587 | 56.93 % | 21.67 | 0 % | 1 061 587 | 1.9 % | 0.5 % |
| `nss_two_body_orbit` | 11 796 | 0.63 % | 13.73 | 0 % | 11 796 | 99.9 % | 75.5 % |
| `nss_multiple_orbits` | 3 214 | 0.17 % | 12.07 | 0 % | 3 214 | 99.3 % | 82.3 % |
| `crowded_field_source` | 11 | 0.0006 % | 20.36 | 0 % | 0 | 0 % | 0 % |
| `nss_vim_fl` | 1 | 0.00005 % | 14.95 | 0 % | 1 | 100 % | 0 % |

Solution types: `astrometric_params = 95` (6-parameter) for every AGIS and
crowded-field row, `31` (5-parameter) for every Source Environment row, and
`2079`, `2463`, `3999` or `4127` for the non-single-star rows.
`astrometric_sigma5d_max` and `astrometric_gof_al` are published for AGIS and
crowded-field rows and null for the others, as the data model states.

### 19.2 The RUWE contradiction, resolved

The DR4-04 report wrote that 68 % of the sources with ten visibility periods or
more have a `ruwe`, which contradicted its own statement that every source with
a positive period count has one. The enrichment answers it exactly:

| Population | Sources |
| --- | ---: |
| Rows without `ruwe` | 1 076 609 |
| `gaia_source_environment` | 1 061 587 |
| `nss_two_body_orbit` | 11 796 |
| `nss_multiple_orbits` | 3 214 |
| `crowded_field_source` | 11 |
| `nss_vim_fl` | 1 |
| **Sum of the non-AGIS origins** | **1 076 609** |

`ruwe` is published for every AGIS row and for no other origin. The two counts
are equal to the unit. Among the 538 251 sources with ten periods or more,
538 247 publish a `ruwe` (99.9993 %). The 68 % of the previous report was the
share of the sources **with** a `ruwe` that have ten periods or more, not the
reverse. The exact ratio is **538 247 / 788 188 = 68.29 %**: 538 247 AGIS
sources with a `ruwe` and at least ten periods, out of 788 188 AGIS sources.
The denominator 788 199 counts every row with a positive period count, eleven
non-AGIS rows included, and it is not the AGIS population. There was never a
contradiction, only an inverted ratio and a denominator that mixed two
populations.

### 19.3 Effect on the four profiles

| Profile | Kept | From AGIS | From any other origin |
| --- | ---: | ---: | ---: |
| raw | 1 864 797 | 788 188 | 1 076 609 |
| standard | 538 251 | 538 247 | 4 (crowded field) |
| strict | 245 316 | 245 316 | 0 |
| custom | 463 753 | 463 753 | 0 |

The three filtered profiles keep only AGIS rows, because the visibility-period
criterion removes every Source Environment and non-single-star row. This is a
measured consequence of the existing thresholds, not a new rule.

### 19.4 The radial filaments

The densest level-5 cell holds 34 008 sources, of which 12 578 are Source
Environment rows (37 %). With those rows removed, the cell still holds 21 430
AGIS sources, which is 824 times the median of the AGIS-only map (26 sources).
The Source Environment population adds to the concentration; it does not create
it. The filaments are present in the nominal astrometry alone.

### 19.5 DR3 comparison, restricted to AGIS

| Quantity | Value |
| --- | ---: |
| AGIS rows in DR4 | 788 188 |
| DR3 rows | 372 226 |
| Common identifiers | 258 860 |
| DR4 only | 529 328 |
| DR3 identifiers absent from DR4 | 113 366 |
| Separation, median | 0.139″ |
| Separation, 95th percentile | 0.470″ |
| Pairs above 1″ | 1 716 |
| Explained by the epoch difference | 1 705 |
| Still open | 11 |

DR3 refers its parameters to J2016.0 and DR4 to J2017.5. Moving both positions
to the DR4 epoch with their proper motions reduces the median separation to
0.18 mas, and 1 705 of the 1 716 pairs above one arcsecond fall below it. The
largest published separations belong to stars with proper motions of 1 000 to
1 744 mas/yr. Eleven pairs remain above one arcsecond at a common epoch and
need an individual check.

### 19.6 Limits

- The distance is still `1000 / parallax`; the origin says which module
  produced the astrometry, not how accurate it is.
- The Source Environment **formal uncertainties are published** (parallax,
  proper motion, position errors). What that module does **not** publish is the
  diagnostic set: `ruwe`, `astrometric_excess_noise`,
  `astrometric_sigma5d_max`, `astrometric_gof_al`, and a usable visibility
  period count. The two must not be confused: a formal error exists, a
  diagnostic does not. ESA documents the formal errors as underestimated for
  secondary sources, and they are not corrected here.
- The epoch propagation is a small-angle move in the tangent plane, without
  perspective or radial velocity. It is enough to explain a one-arcsecond pair,
  not to re-reduce the astrometry.
- The DR3 extract does not carry `ref_epoch`; J2016.0 is used as documented.
- The 100 pc selection is the same for both releases, so "DR4 only" means "not
  in the DR3 extract", not "newly discovered".

## 20. Dense cells against control fields (DR4-06)

The DR4-04 audit could only say that the densest cells are crowded and that
their solutions are poor. The origin enrichment and the control fields now say
which population carries the concentration, and how much of it survives the
selection criteria. The full method, the eleven pairs and the proposal are in
[`dr4_06.md`](dr4_06.md); this section keeps the measured tables.

### 20.1 The densest cell and its control

Level 5 of the identifier grid: 12 288 cells of 3.3572 deg², median 31 sources,
maximum 34 008, contrast 1 097. The control is a cell of the same grid, matched
on galactic latitude (|Δb| ≤ 0.54°) and median magnitude (|ΔG| ≤ 0.30 mag).

| Quantity | Cell 7216 | Control 5907 |
| --- | ---: | ---: |
| Sources | 34 008 | 66 |
| AGIS / Source Environment | 21 425 / 12 578 | 32 / 34 |
| Median G | 19.83 | 19.84 |
| Median distance | 35.6 pc | 68.5 pc |
| Median parallax over error | 17.9 | 119.0 |
| Median `ruwe` | 3.52 | 1.78 |
| AGIS median `astrometric_sigma5d_max` | 9.62 | 0.095 |
| AGIS median `astrometric_gof_al` | 31.7 | 18.0 |
| AGIS share with fewer than 10 periods | 56.0 % | 9.4 % |
| Volume density, 20–50 pc | 259.2 pc⁻³ | 0.376 pc⁻³ |
| Kept by the standard profile | 9 427 | 40 |
| Kept by the strict profile | 10 | 8 |

The angular density is 515 times the control and the volume density in the
20–50 pc shell is 689 times it. The concentration is not only angular. The
volume density uses the uncorrected inverse parallax, so only the ratio is
quoted.

The elongation measure does not separate the two clouds: the radial over
transverse ratio is 212 against 145, and the alignment with the line of sight is
0.99999997 against 0.999987. A 3.4 deg² cell at 20 to 70 pc is thin across the
sky whatever it contains, so **the elongation is not evidence of a filament**.

### 20.2 The two populations

| Population | Sources | Median G | Median distance | Parallax over error | `ruwe` | Periods |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| AGIS, catalogue | 788 188 | 19.80 | 38.7 pc | 17.7 | 1.89 | 12 |
| Source Environment, catalogue | 1 061 587 | 21.67 | 61.5 pc | 57.4 | — | 0 |
| AGIS, cell 7216 | 21 425 | 19.61 | 21.2 pc | 13.2 | 3.52 | 8 |
| Source Environment, cell 7216 | 12 578 | 20.32 | 59.9 pc | 118.1 | — | 0 |

The Source Environment adds 37 % of the sources of the cell and none of its
concentration: without those rows the cell still holds 21 430 AGIS sources,
824 times the median of the AGIS-only map.

### 20.3 Sensitivity to the selection

| Selection | Kept | Median cell | Densest cell | Its count | Top-30 Jaccard |
| --- | ---: | ---: | ---: | ---: | ---: |
| all | 1 864 797 | 31 | 7216 | 34 008 | 1.000 |
| AGIS only | 788 188 | 24 | 7216 | 21 425 | 0.714 |
| Source Environment only | 1 061 587 | 4 | 7216 | 12 578 | 0.500 |
| standard | 538 251 | 24 | 7183 | 10 102 | 0.714 |
| strict | 245 316 | 20 | 5884 | 50 | 0.000 |

The structures survive the origin split and the standard profile. They do not
survive the strict profile, which keeps 10 sources out of 34 008 in the densest
cell and shares no cell with the top 30 of the complete catalogue.

### 20.4 Conclusion

**Established.** The concentration is real in the catalogue, it is not created
by the Source Environment population, it survives the standard profile, and it
is a concentration in three dimensions under the inverse-parallax estimator. The
sources that carry it are faint (G ≈ 19.6 to 20.3), close (21 pc for AGIS), and
their solutions are poor: `ruwe` 3.52, `astrometric_sigma5d_max` 9.6 against
0.095 in the control, `astrometric_gof_al` 31.7 against 18.0, and 56 % of the
AGIS sources have fewer than ten visibility periods.

**Not established.** That the structure is a physical cluster, a stream or a
filament. The strict profile removes it, so the distance of these sources is not
reliable enough to place them in space. A dense field of poor solutions at 20 pc
and a real young cluster at 20 pc are indistinguishable in this extract. The
distinction needs radial velocities (published for 21.8 % of the AGIS rows), a
membership analysis and an external reference.

### 20.5 The eleven pairs

Of 258 860 common AGIS identifiers, 1 716 are more than one arcsecond apart in
the published positions; moving both positions to a common epoch closes 1 705 of
them. Eleven remain, and the official cross-match table
`gaiadr4.dr3_neighbourhood` separates them in two groups:

- **four** pairs where the DR3 counterpart is a *different* identifier, at 0.1
  to 1.6 mas, with `probable_match = 1`: the identifier was reassigned between
  the releases;
- **seven** pairs where the counterpart is the *same* identifier, at 1.08 to
  1.59″, with `probable_match = 0`: the archive itself says the two are not the
  same object.

In all eleven the DR4 source is fainter than the DR3 source, by 0.18 to
1.92 mag, and the separation is between 1.06″ and 1.60″. A close pair that DR4
resolved and DR3 did not is the most probable cause, and it stays a hypothesis:
five of the eleven carry a DR4 `ruwe` above 3.5, which is the published
signature of an unresolved companion, but no image is used here.

**No physical identification is established.** The eleven pairs are identifier
anomalies, not confirmed binaries, not confirmed blends and not confirmed
reassignments of a physical object. The archive states the correspondence; it
does not state the nature of the two objects.

The epoch propagation is checked against the archive: on the six pairs where the
official table names the same identifier, the two separations agree to
0.0002″–0.0095″ on values near 1.1″, better than 1 %.

## 21. Density measures and display gain (DR4-08)

**Angular density.** Sources are counted in cells of `Δ` degrees of right
ascension and declination. A cell is not one square degree: it covers the band
between two declinations, so its area is

```
A(δ₁, δ₂) = (180/π) · Δ · (sin δ₂ − sin δ₁)   [deg²]
```

with δ the declination in radians inside the sine. The density served is
`count / A`. At the equator a 1° cell covers 0.99999 deg²; at 60° about 0.5 deg²;
between 89° and 90° it covers 0.0087 deg². The map therefore treats a polar cell
as what it is: a small piece of sky, whose count is noisy. Classes are
logarithmic over 0..255 from the maximum density of the served population. The
reference population is the active profile before the interface filters, and the
legend publishes its count.

**Volumetric density.** Sources are counted in cubic voxels of 5 pc on a 40³ grid
centred on the Sun and bounded at ±100 pc. The distance comes from the inverted
parallax without correction, so the estimate inherits the Lutz-Kelker bias; a
voxel that crosses the 100 pc boundary is under-counted; and no selection
correction is applied. It is an estimate, never a measured local density.

**Exploration gain.** The sky is drawn with additive blending, so the brightness
of a region is the sum of the sprites that cover it. With the same exposure, a
profile that keeps `N` sources carries about `N` times less light than the raw
catalogue. The exploration mode multiplies the **opacity** by

```
gain = clamp(sqrt(N_reference / N), 1, 2),   N_reference = 1 864 797
```

and nothing else: no magnitude, no position, no size, no colour. The reference
mode sets the gain to 1 and keeps the Pogson law of the variant. The value is
printed in the panel, so no reader can mistake it for a photometric result.

**Fragment cost.** The covered area of a point grows as the square of its size.
The faint visibility floor is capped at 1.6 px, which bounds the covered area at
2.56 times a one-pixel point instead of 5.8 times at 2.4 px. The frame rate of
the point cloud is bound by these fragments, not by the vertex count.

## 22. DR4-10-A and DR4-10-B: inventory, protocol, geometry and astrometry

DR4-10-A is the provenance inventory and pre-registered protocol in
[dr4_10.md](dr4_10.md). DR4-10-B executed phases B and C (synthetic
calibration, HEALPix maps L4–L7, detection, three-dimensional geometry,
controls and astrometry) with the mandatory amendments of §9A; its report is
[dr4_10b.md](dr4_10b.md). Phases C–E of the protocol (DR4-10-C to DR4-10-E)
were not started. No causal conclusion is drawn.

`tools/dr4_10a_inventory.py` is read-only, makes no network request and writes
its JSON report outside the repository, under `<DATA_DIR>/audits/dr4_10a/`.
It verifies the three input fingerprints, inventories every column (type,
unit, definition, availability, missing rate, missing rate by astrometric
origin), splits the populations by `astrometry_origin`, reproduces the four
profiles and checks the selection.

Measured on 2 January 2027: DR4 1 864 797 rows and 37 columns, SHA-256
`537637d4…fc768`; ACQ02 1 864 797 rows, SHA-256 `049c3f43…63290`, complete
int64 join; DR3 372 226 rows, SHA-256 `72b12fff…4f18`. Every row satisfies
`parallax ≥ 10 mas`, `parallax_over_error ≥ 10`, `ref_epoch = J2017.5`, with
no duplicate identifier. Profiles: raw 1 864 797, standard 538 251, strict
245 316, custom 463 753. Origins: AGIS 788 188, Source Environment 1 061 587,
NSS two-body 11 796, NSS multiple orbits 3 214, crowded field 11, NSS VIM 1.
Missing values are kept apart from zeros: `ruwe` and excess noise are missing
for 1 076 609 rows (57.7333 %), both only absent outside AGIS; the zero of
`visibility_periods_used` for Source Environment and NSS rows is a
not-computed marker, not a measurement.

One earlier statement is corrected by measurement: `astrometric_gof_al` is not
restricted to AGIS and crowded field. It is published for 799 996 rows (AGIS,
crowded field, `nss_two_body_orbit` and `nss_vim_fl`) and missing for 1 064 801
rows (Source Environment and `nss_multiple_orbits`).

DR4-10-B measures: measured-coordinate NESTED HEALPix maps agree with the
`source_id`-encoded cells for 99.987 % of rows at L5; the calibrated local
negative-binomial rule (q = 0.05, n_min = 10, contrast 5×) detects 14 cells
in DR4 raw, grouped into 3 compact concentrations of at least 500 sources,
while the densest galactic-centre cells fail the local test and are kept as
an exploratory ridge tier; all geometries give a line-of-sight axis
(`A ≈ 1`) also for matched real and synthetic controls, so alignment is
mechanical; the compact groups show strong astrometric-quality differences
(RUWE, excess noise, sigma5d, gof_al) while colour and radial velocity are
mostly unpublished. `tools/dr4_10b_synthetic.py` and
`tools/dr4_10b_analysis.py` write under `<DATA_DIR>/audits/dr4_10b/`.

Definitions, official references consulted on 2 January 2027 (ESA DR4
documentation, known issues, DR4 papers), hypotheses H1–H9, the pre-registered
protocol of Phases B–F, the missing data and a proposed targeted acquisition
are in [dr4_10.md](dr4_10.md).
