# ACQ02 — Enrichment of the local DR4 catalogue by identifier

This page prepares one acquisition: add four columns to the 1 864 797 local DR4
rows, without re-downloading the catalogue and without touching the existing
files. Nothing has been downloaded: this is a plan, with the checks already
made, for a human decision.

## 1. Why

The DR4-04 audit found that 57.73 % of the extraction has
`visibility_periods_used = 0` and no `ruwe`, and that this population produces
the radial filaments seen in the raw profile. The extract does not carry the
column that names the pipeline which produced the astrometry, so the cause was
bounded, not read.

The probe below removes the doubt on one field and shows what the missing
column adds.

## 2. Columns to acquire

Verified on the Heidelberg TAP schema on 9 December 2026
(`TAP_SCHEMA.columns`, `gaiadr4.gaia_source`):

| Column | Type | Why it matters |
| --- | --- | --- |
| `astrometry_origin` | VARCHAR | Names the module that produced the astrometry: `all_source_astrometry`, `gaia_source_environment`, `crowded_field_source`, or a non-single-star variant. This is the decisive column. |
| `astrometric_params` | SMALLINT | Bitmask of the estimated parameters. DR4 name; the DR3 name `astrometric_params_solved` **does not exist** in DR4 and must not be requested. |
| `astrometric_sigma5d_max` | REAL (mas) | Longest axis of the 5-d error ellipsoid. Published for AGIS 2p/6p, SIFCF 2p/6p and acceleration&jerk; gives a scale-free quality measure where `ruwe` is null. |
| `astrometric_gof_al` | REAL | Goodness of fit of the astrometric solution; the significance attached to the excess noise. |

Optional, cheap to add in the same query and documented on the same table:
`astrometric_primary_flag`, `astrometric_matched_transits`,
`ipd_gof_harmonic_amplitude`, `ipd_frac_odd_win`, `phot_variable_flag`.
They are not needed for the distance qualification and can wait.

Absent from DR4 `gaia_source`, and therefore not requested: `has_rvs`,
`duplicated_source`, `astrometric_params_solved`.

## 3. What the probe already proves

One level-6 HEALPix pixel in the galactic centre direction (pixel 28864,
0.23 deg², same parallax criteria as the catalogue):

| `astrometry_origin` | Sources | Of which zero visibility periods |
| --- | ---: | ---: |
| `all_source_astrometry` | 7 002 | 0 |
| `gaia_source_environment` | 3 695 | 3 695 |
| `crowded_field_source` | 3 | 0 |
| **Total** | **10 700** | **3 695** |

Every row with zero visibility periods is a Source Environment row, and every
Source Environment row has zero visibility periods. The inference of the audit
is therefore confirmed on this field, with the official column, before any
acquisition. The same check must be repeated on the whole catalogue once the
column is local.

One row of the catalogue, queried directly:
`8114090870908672 → all_source_astrometry, astrometric_params = 95
(6-parameter), astrometric_sigma5d_max = 0.0486 mas`.

## 4. Strategy

Join by identifier, in batches, ordered and resumable. No sky cone, no
re-selection: the local catalogue stays the reference.

```sql
SELECT source_id, astrometry_origin, astrometric_params,
       astrometric_sigma5d_max, astrometric_gof_al
FROM gaiadr4.gaia_source
WHERE source_id IN (…1 000 identifiers…)
```

Measured on 9 December 2026: one batch of 1 000 identifiers returns 1 000 rows
in **1.26 s**; a single-identifier query takes 4.09 s (fixed overhead). An
`IN` list of 1 000 identifiers is about 20 KB of ADQL, which the service
accepts; 5 000 would be 100 KB and is not tested.

A range query is rejected: the identifiers of a 100 pc selection are spread
over the whole 64-bit space, so `BETWEEN` would return the entire sky.

## 5. Volume, duration, risks

| Quantity | Estimate | Basis |
| --- | --- | --- |
| Batches | 1 865 | 1 864 797 / 1 000 |
| Duration | 40 min to 2 h | 1.26 s per batch, plus retries and the 4 s fixed cost per request observed |
| Downloaded bytes | 100 to 150 MB of CSV | 5 columns, one of them a string |
| Stored bytes | 20 to 40 MB of Parquet | dictionary-encoded string column, 4 numeric columns |
| Storage | under `<DATA_DIR>/DR4/enrichment/acq02/` | outside Git, beside the catalogue |
| Requests | 1 865 | far below `MAX_ACQUISITION_REQUESTS = 20 000` |

Risks, and what each one costs:

- **Timeout on a batch.** 60 s per request, 3 attempts, then the batch is
  recorded as failed and the run continues. No batch is lost silently.
- **Rate limiting.** The loop sleeps between batches and honours a 429 with a
  growing delay. A pass can always be resumed.
- **Resume after interruption.** One Parquet file per batch, named by the first
  identifier of the batch. An existing file is skipped, so a rerun costs only
  the missing batches. This is the same rule as the catalogue acquisition.
- **Column drift.** The schema was read on 9 December 2026. If a column
  disappears, the batch fails loudly; nothing is filled with a default.
- **Wrong join.** Every returned row is kept only if its `source_id` is in the
  requested batch, and the final table is checked for duplicates and for a
  row count equal to the local catalogue. A partial join is refused.
- **No overwrite.** The new columns live in a separate Parquet file, joined at
  load time or by a later merge. `gaia_dr4_full_sky_100pc.parquet` is never
  rewritten.

## 6. What the enrichment unlocks

1. The audit's population A becomes a named origin instead of an inference.
2. The distance qualification gains a decisive input: a Source Environment row
   can be labelled "astrometry not from the nominal AGIS module" instead of
   "quality undetermined".
3. A DR3-comparable sample becomes possible without new data: ESA's own
   guidance is to restrict to `all_source_astrometry` when a comparison with
   earlier releases is wanted.
4. `astrometric_sigma5d_max` gives a quality scale for the rows without `ruwe`.

## 7. Decision required

The plan is ready and the probe is done. The acquisition is **not started**: it
touches the network for about an hour and adds a file to the data directory.
It needs an explicit validation, as the standing rule requires for any
acquisition.
