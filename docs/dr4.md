# Gaia DR4: validated facts and acquisition

This page records what was established about Gaia DR4 on 7 December 2026, how
the acquisition engine was extended to serve it next to DR3, and how to
download the solar-neighbourhood catalogue. DR3 remains the production
catalogue; nothing here changes it.

## Official sources

| Source | What it gave |
| --- | --- |
| ESA, [`cosmos.esa.int/web/gaia/dr4`](https://www.cosmos.esa.int/web/gaia/dr4) | Release announcement and content: DR4 is available from the Gaia ESA Archive, "pending one final update"; `gaia_source` ≈ 2 000 033 276 sources (586 GB), total volume ≈ 400 TB |
| ESA TAP, `https://gea.esac.esa.int/tap-server/tap` | Schema `gaiadr4`, 120 tables; column metadata read from the VOSI `/tables` document |
| Heidelberg TAP, `https://gaia.ari.uni-heidelberg.de/tap` | Schema `gaiadr4`, 58 tables; same `gaiadr4.gaia_source`, column names in lower case |
| ESA TAP, `gaiadr3` | still served; `gaiadr3.gaia_source` answers |

The engine keeps using the Heidelberg endpoint, as for DR3: it returns the
lower-case column names the pipeline expects, and a single row of
`gaiadr4.gaia_source` there carries `source_id` as `int64`.

## Schema: what is kept, what changed

`gaiadr4.gaia_source` has 123 columns. The ten columns the engine has always
used are present, with the same units as DR3:

| Column | Unit | Meaning |
| --- | --- | --- |
| `source_id` | — | unique within a release (see identifiers below) |
| `ra`, `dec` | deg | ICRS position at the reference epoch |
| `parallax`, `parallax_error` | mas | parallax and its uncertainty |
| `pmra`, `pmdec` | mas yr⁻¹ | proper motion |
| `radial_velocity` | km s⁻¹ | spectroscopic radial velocity (NaN without RVS) |
| `phot_g_mean_mag` | mag | mean G magnitude |
| `bp_rp` | mag | BP−RP colour |

Twenty-seven further columns are retained (37 in total), chosen so that the
full astrometric covariance can be rebuilt and every quality cut can be taken
locally, after the download, without another query:

- astrometric and kinematic uncertainties: `ra_error`, `dec_error`,
  `pmra_error`, `pmdec_error`, `radial_velocity_error`, `parallax_over_error`;
- the **ten** off-diagonal correlations of the 5×5 astrometric covariance
  (ra, dec, parallax, pmra, pmdec): `ra_dec_corr`, `ra_parallax_corr`,
  `ra_pmra_corr`, `ra_pmdec_corr`, `dec_parallax_corr`, `dec_pmra_corr`,
  `dec_pmdec_corr`, `parallax_pmra_corr`, `parallax_pmdec_corr`,
  `pmra_pmdec_corr`;
- quality: `astrometric_excess_noise` (mas), `ruwe`, `visibility_periods_used`,
  `astrometric_n_good_obs_al`, `astrometric_chi2_al`, `ipd_frac_multi_peak`;
- photometry: `phot_bp_mean_mag`, `phot_rp_mean_mag`,
  `phot_bp_mean_flux_error`, `phot_rp_mean_flux_error` (electron s⁻¹);
- epoch: `ref_epoch` (yr).

### The 5×5 covariance is complete in `gaia_source`

Five variances (`ra_error`, `dec_error`, `parallax_error`, `pmra_error`,
`pmdec_error`) and ten correlations are everything a symmetric 5×5 matrix
needs, and DR4 publishes all fifteen in `gaia_source`: no side table, no extra
export and no approximation are required. Covariance entry (i, j) is
`σ_i σ_j ρ_ij`, with `ra_error` in mas being σ of α\* = α cos δ, as in DR3.
Two caveats measured on the archive:

- a correlation can be **NULL**; the official catalogue statistics report
  147 284 714 rows without `ra_parallax_corr`, `ra_pmra_corr`, `ra_pmdec_corr`
  (and the same count for the three dec correlations), and only 53 without
  `ra_dec_corr`. A null means the matrix cannot be completed for that row, and
  must not be read as zero;
- DR4 also publishes six `*_pseudocolour_corr` columns. They belong to a sixth
  fitted parameter, not to the astrometric solution, and are deliberately not
  downloaded.

**No equivalence is assumed between releases.** Three DR3 columns are absent
from the DR4 source table: `astrometric_excess_noise_sig`, `duplicated_source`
and `has_rvs`. A pipeline that reads them from DR4 would fail rather than
silently substitute something else.

### Reference epoch: 2017.5, not 2016.0

`config/settings.py` carries `GAIA_REFERENCE_EPOCH = 2016.0`, the DR3 epoch.
The pilot data show `ref_epoch = 2017.5` for every DR4 row measured. The DR4
release therefore does **not** inherit the DR3 epoch, and the kinematic
pipeline must not reuse 2016.0 for DR4: the epoch is read per row
(`ref_epoch`), and `Release.reference_epoch` is `None` for DR4 precisely so
that a default cannot be picked up by mistake.

### Source identifiers and HEALPix

DR4 keeps the DR3 encoding: `source_id >> 35` is the HEALPix index at
`nside = 4096`, nested ordering, and the lower 35 bits number the source
within that pixel. Verified by computing the pixel from `(ra, dec)` with
`astropy-healpix`:

- 40 of 40 ESA sample rows matched exactly;
- 2 727 of 2 783 sources of pilot region 61 matched exactly, the remaining 56
  (2 %) sitting on pixel edges — expected when identifiers are assigned from
  the nominal epoch and the published position is propagated to 2017.5.

The engine's identifier ranges (`pixel × 2^(59−2·level)`) therefore remain
valid for DR4, and regions tile the sky without overlap.

## Selection

Identical criteria to the DR3 catalogue:

```sql
WHERE source_id >= <lower> AND source_id < <upper>
  AND parallax >= 1000 / radius_pc
  AND parallax_over_error >= 10
```

with `radius_pc = 100` (parallax ≥ 10 mas), the sky divided into 768 HEALPix
level-2 regions, `TOP 10000` per region and adaptive subdivision when a region
overflows or times out.

Scientific limits of this selection, unchanged from DR3 but worth stating:

- 100 pc is a **parallax proxy**, not a measured distance: `1/parallax` with
  10 % relative uncertainty, so the sample is a cone around the Sun whose far
  edge is fuzzy, and a star at 150 pc with a 10 % parallax error can enter.
- The signal-to-noise cut removes the faint, distant and poorly measured tail;
  it biases the sample against low-mass stars beyond ~50 pc and against
  regions of high extinction.
- `parallax ≥ 10 mas` excludes negative and near-zero parallaxes, so no
  Lutz–Kelker-style correction is applied: the catalogue is a *selection*, not
  a volume-complete census.
- DR4 consolidates several processing modules into one source table; a DR4
  row is not numerically interchangeable with the DR3 row of the same
  `source_id`, even when both exist. Comparisons must stay statistical.

## Storage: two releases, no shared path

| | DR3 | DR4 |
| --- | --- | --- |
| Root | `C:\GAIA_Data` | `C:\GAIA_Data\DR4` |
| Raw | `raw/gaia_dr3_*.parquet` | `raw/gaia_dr4_*.parquet` |
| Cache | `cache/gaia_dr3/level_*/…` | `cache/gaia_dr4/level_*/…` |
| Lock | `acquisition.lock` | `DR4\acquisition.lock` |
| Table | `gaiadr3.gaia_source` | `gaiadr4.gaia_source` |

`config/releases.py` defines both. The engine resolves the active release
through a context variable set by `fetch_nearby_stars`, so a subregion can
never be written to another release's cache, and the DR3 code path keeps its
historical constants when no release is given.

## Pilot run (measured)

Three level-2 regions, through the production code path
(`fetch_region` with the DR4 release), on 7 December 2026:

| Region | Sources | Time | Bytes | SHA-256 (first 16) |
| --- | ---: | ---: | ---: | --- |
| 0 | 1 670 | 11.1 s | 282 257 | `4dbcd9c7730ee1d0` |
| 61 | 2 783 | 14.9 s | 423 114 | `44767c84f8e15282` |
| 191 | 1 950 | 11.9 s | 321 207 | `22b3f762db22bc2e` |

Checks on those files: 29 columns in the declared order, `source_id` as
`int64`, no duplicate identifier, every identifier inside the region's range,
`parallax ≥ 10.0`, `parallax_over_error ≥ 10.0`, `ref_epoch = 2017.5`, and
`radial_velocity` / `bp_rp` missing where Gaia has no measurement. DR3 was
untouched by the run: 307 files and 61 199 945 bytes before and after.

Re-downloaded with the final 37-column schema on 8 December 2026: region 0
→ 1 670 sources, 351 009 bytes (210 B per row); region 61 → 2 783 sources,
536 684 bytes (193 B per row). The ten correlations all fall inside
[−1, 1], `ref_epoch` is 2017.5, and `ipd_frac_multi_peak` is fully populated.

### Census of the raw catalogue

Rather than a whole-sky `COUNT(*)`, the total was estimated by stratified
sampling: 24 HEALPix level-3 fields (53.7 deg² each) drawn at random across
five galactic-latitude bands, each counted with the production `WHERE` clause,
then weighted by the exact area of its band. 24 queries, 3.3 to 31.4 s each.

| \|b\| band | Mean count per field | Density (deg⁻²) | Area (deg²) | Sources |
| --- | ---: | ---: | ---: | ---: |
| 0–5° | 590 | 11.0 | 3 595 | 39 505 |
| 5–15° | 2 616 | 48.7 | 7 082 | 344 834 |
| 15–30° | 419 | 7.8 | 9 949 | 77 610 |
| 30–60° | 743 | 13.8 | 15 100 | 208 863 |
| 60–90° | 1 343 | 25.0 | 5 527 | 138 164 |
| **Total** | | | 41 253 | **≈ 809 000** |

The 5–15° and 60–90° bands are inflated by single fields (11 184 sources in
one low-latitude field, 2 096 and 3 060 in two fields around the Magellanic
Clouds), which is the contamination discussed below rather than real density:
the dispersion inside a band is a factor of two to three, so the total is good
to roughly ±30 %.

Volume follows from the measured row size: 37 columns cost 193–210 bytes per
row in Parquet, so **≈ 809 000 sources ≈ 160–200 MB** for the raw catalogue,
plus the partitions it is concatenated from. That is 1 % of the 20 GiB cap.

Timing, measured on the 18-region sample: 918.89 s for 18 initial regions and
52 HTTP attempts, i.e. ≈ 51 s per region once the plane subdivisions are
included. A full-sky run is therefore of the order of **10 to 12 hours**.

## Astrometric quality: measured contamination, and the decision

DR4 contains a population of faint spurious astrometric solutions that pass
`parallax ≥ 10` and `parallax_over_error ≥ 10` because their formal errors are
small. Measured in one 0.5° cone:

| Field | DR3 | DR4 |
| --- | ---: | ---: |
| Anticentre, b ≈ 0 | 9 | 10 |
| High latitude (60°, 60°) | 5 | 13 |
| Galactic centre direction (281.3°, −7.2°) | 22 | **836** |

In the crowded region (level-4 pixel 1888, 25 deg², 7 649 rows): median
`phot_g_mean_mag` 20.8, median `parallax` 18.7 mas, 10 % of rows claiming a
distance under 10 pc, **median `ruwe` 3.3** (90th percentile 14.4), median
`astrometric_excess_noise` 12 mas. Only 7 % of those rows have `ruwe < 1.4`.
In a quiet field the same query gives a median `ruwe` of 1.03 and a median
magnitude of 15.2. The cause is documented by ESA: DR4's `gaia_source`
consolidates several pipelines, so the astrometry of a given row may come from
the crowded-field or source-environment analysis rather than the nominal one.

### Two traps in the quality indicators

1. **Both indicators were redefined in DR4.** The archive documentation states
   that `astrometric_excess_noise` is a *rescaled* excess noise, "not the same
   as the source excess noise in Gaia DR3 and earlier releases", rescaled to be
   consistent with the unit weight error, and that `ruwe` is redefined with it.
   A DR3 threshold such as `ruwe < 1.4` or `excess < 2` therefore has no
   guaranteed meaning in DR4 and must not be carried over as if it did.
2. **The indicators are missing exactly where they are needed.** `ruwe` and
   `astrometric_excess_noise` are NULL for 240 924 025 rows of the 2.0 billion
   (12 %), and the nulls concentrate in our selection: 13 % in a quiet field
   (221 of 1 670), 31 % at b ≈ 15°, 79 % in a Magellanic field, 83 % in a dense
   low-latitude field. A hard `ruwe < 1.4` requirement would silently delete
   most of the plane sample — including rows whose provenance is unknown, not
   rows proven bad.

ESA's own guidance points at a third indicator: `visibility_periods_used`, for
which "a small value (e.g. less than 10) indicates that the calculated
parallax could be more vulnerable to errors ... not reflected in the formal
uncertainties" (Hernandez et al. 2026). It is downloaded with every row.

### Decision taken

**No quality cut is applied at acquisition time.** The raw catalogue keeps
every row that the parallax criteria select, and all the columns needed to
filter it — `ruwe`, rescaled excess noise, `visibility_periods_used`,
`ipd_frac_multi_peak`, the full covariance — are stored, so any cut can be
taken locally, reversibly, and varied without touching the download. The
catalogue produced by the commands below is therefore a **raw** sample that
must be filtered before science use; it is not a clean 100 pc census.

For reference, in the crowded field above the cut `ruwe < 1.4` keeps 565 rows
and `ruwe < 1.4 AND excess < 2` keeps 306 of 7 649. Those numbers are a
measurement made with DR3-style thresholds on redefined indicators: they
indicate the size of the effect, not a recommended filter.

## Commands

Pilot (21 regions, 2.7 % of the sky, writes
`C:\GAIA_Data\DR4\raw\gaia_dr4_sample_100pc.parquet`):

```powershell
python main.py --release DR4 --radius 100 --no-map
```

Full sky (768 regions, writes `gaia_dr4_full_sky_100pc.parquet`):

```powershell
python main.py --release DR4 --radius 100 --full-sky --no-map
```

Resume after an interruption: run the **same command again**. Every completed
region is a Parquet file in `C:\GAIA_Data\DR4\cache`, already validated; the
run reloads it instead of querying again, orphaned `.tmp` files are removed at
startup, `.split` markers keep the subdivision decisions, and the per-release
lock refuses a second concurrent acquisition.

### Cache directories are stamped with the schema

A cache is only valid for the columns it was written with. DR4 declares
`schema_tag`, an 8-hex fingerprint of its column list (`f6f58123` for the
37 columns above), appended to the selection directory:

```
C:\GAIA_Data\DR4\cache\gaia_dr4\level_2\radius_100_snr10_limit_10000_schema_f6f58123\pixel_00000.parquet
```

Changing the column list changes the fingerprint, so an older cache is never
read, extended or mixed with a newer schema: it simply stops being used. DR3
declares no tag and keeps its historical paths byte for byte. The 47 files and
37 MB written by the first 29-column pilot still sit in
`…\radius_100_snr10_limit_10000\` (no suffix); they are now inert and can be
deleted with:

```powershell
Remove-Item -Recurse "C:\GAIA_Data\DR4\cache\gaia_dr4\level_*\radius_100_snr10_limit_10000"
```

### Limits checked before the run

| Limit | Value | Headroom for DR4 |
| --- | --- | --- |
| `MAX_STORAGE_BYTES` | 20 GiB | raw catalogue ≈ 0.2 GB |
| `MIN_FREE_BYTES` | 10 GiB | 609 GiB free on `C:` |
| Disk on `C:` | 952 GiB total | 343 GiB used |
| `MAX_RESPONSE_BYTES` | 32 MiB | largest possible region = 10 000 rows × 210 B ≈ 2 MB |
| `REQUEST_TIMEOUT` | 60 s | dense fields exceed it, by design: they subdivide |
| `MAX_ACQUISITION_REQUESTS` | 20 000 | sample: 52 attempts for 18 regions (2.9 per region); a level-5 subdivision costs 85 |
| Peak memory | — | 809 000 rows × 37 columns concatenated at the end ≈ 0.4 GB |

The request budget was raised from 5 000 to 20 000 for this reason: at 2.9
attempts per level-2 region the sample implies ≈ 2 200 attempts for the sky,
but the deepest subdivisions add 85 each, and the old cap could have aborted a
run near its end.

DR3 is acquired exactly as before: `python main.py --radius 100` (no
`--release`).

## Before DR4 can be shown in the interface

1. The kinematic propagation must use `ref_epoch = 2017.5` per row, not the
   DR3 `GAIA_REFERENCE_EPOCH`.
2. The binary protocol carries five buffers built from the ten core columns;
   the DR4 table has them, but the catalogue selection and the stream builder
   must be run and checked on a complete DR4 catalogue first.
3. DR3 and DR4 sources must never be matched on `source_id` equality alone:
   an identifier is unique *within* a release. Any cross-release comparison
   goes through sky position plus the release recorded in the manifest.
