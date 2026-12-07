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

Nineteen further columns are retained for DR4, chosen for the uncertainties,
correlations and quality indicators that DR3 exposed separately or not at all:

- astrometric and kinematic uncertainties: `ra_error`, `dec_error`,
  `pmra_error`, `pmdec_error`, `radial_velocity_error`, `parallax_over_error`;
- correlations: `parallax_pmra_corr`, `parallax_pmdec_corr`, `pmra_pmdec_corr`;
- quality: `astrometric_excess_noise` (mas), `ruwe`, `visibility_periods_used`,
  `astrometric_n_good_obs_al`, `astrometric_chi2_al`;
- photometry: `phot_bp_mean_mag`, `phot_rp_mean_mag`,
  `phot_bp_mean_flux_error`, `phot_rp_mean_flux_error` (electron s⁻¹);
- epoch: `ref_epoch` (yr).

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

A wider sample run (21 regions, stopped at 18) produced 119 818 sources in
38 files and 15 MB of cache before reaching the dense Galactic plane, where
regions subdivide down to level 5. At 160 bytes per source, a complete DR4
catalogue is therefore expected in the **hundreds of megabytes**, not the
tens: the size cannot be fixed until the blockage below is resolved.

Timing: about 12–20 s for a quiet level-2 region, but plane regions subdivide
and cost 80–300 s each. A full-sky run is therefore measured in **many hours**
and must not be started on the strength of the quiet-region figure.

## Blockage before a full download

The criteria above are the DR3 criteria, applied unchanged. They are **not
valid as-is on DR4**: the release contains a population of faint spurious
astrometric solutions that pass `parallax ≥ 10` and `parallax_over_error ≥ 10`
because their formal errors are small. Measured in one 0.5° cone:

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
magnitude of 15.2, so the criteria behave correctly away from the plane.

Consequence: a whole-sky DR4 acquisition with the DR3 criteria would ingest
hundreds of thousands of spurious nearby stars, concentrated exactly where the
catalogue is most useful. The full download is therefore **on hold**. It needs
a quality decision first, expressed as a predicate such as
`AND ruwe < 1.4 AND astrometric_excess_noise < 2` (which keeps 306 of the
7 649 rows in that field, against 565 with `ruwe` alone). The threshold belongs
to a scientific decision, so it was not silently applied here: the engine still
runs the DR3 criteria, and the DR4 columns needed to support such a cut are
already downloaded with every row.

## Commands

**Do not launch the full-sky command before the quality predicate above is
decided**: it would ingest the spurious solutions described above. The commands
below are the ones the engine accepts today.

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
