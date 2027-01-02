# ACQ02 — Enrichment of the local DR4 catalogue by identifier

> **Erratum (2 January 2027, DR4-10-A inventory).** Section 2 and section 3
> below state that `astrometric_sigma5d_max` and `astrometric_gof_al` are
> published only for AGIS and crowded-field rows and null for the other
> origins. The measured inventory of the 1 864 797 rows corrects the second
> part: `astrometric_gof_al` is also published for the 11 796
> `nss_two_body_orbit` rows and the single `nss_vim_fl` row (799 996 published
> rows in total); it is missing only for `gaia_source_environment`
> (1 061 587) and `nss_multiple_orbits` (3 214), 1 064 801 rows.
> `astrometric_sigma5d_max` remains restricted to AGIS and crowded field
> (1 076 598 missing). The historical text below is preserved unchanged for
> traceability. See the corrected measurement in
> [dr4_10.md](dr4_10.md) §5.

One acquisition: add four columns to the 1 864 797 local DR4 rows, without
re-downloading the catalogue and without touching the existing files. The tool
is written and tested; the run itself waits for the backup and for a human
decision.

## 1. Why

The DR4-04 audit found that 57.73 % of the extraction has
`visibility_periods_used = 0` and no `ruwe`, and that this population produces
the radial filaments seen in the raw profile. The extract does not carry the
column that names the pipeline which produced the astrometry, so the cause was
bounded, not read.

## 2. Columns acquired

Verified on the Heidelberg TAP schema on 9 December 2026
(`TAP_SCHEMA.columns`, `gaiadr4.gaia_source`) and in the DR4 data model:

| Column | Type | Unit | Why it matters |
| --- | --- | --- | --- |
| `source_id` | `long` (int64) | — | Join key. Kept as an exact 64-bit integer, never as a float |
| `astrometry_origin` | `string` | — | Names the module that produced the astrometry. The decisive column |
| `astrometric_params` | `short` (int16) | — | Bitmask of the estimated parameters: 3 = 2-parameter, 31 = 5-parameter, 95 = 6-parameter, 63 = 6-parameter with radial proper motion, 479 = 8-parameter, 2015 = 10-parameter, 2079 = orbital |
| `astrometric_sigma5d_max` | `float` (float32) | mas | Longest axis of the 5-d error ellipsoid. Null except for AGIS 2p/6p, SIFCF 2p/6p and acceleration&jerk solutions |
| `astrometric_gof_al` | `float` (float32) | — | Goodness of fit, rescaled to a normal distribution. DR4 states it is "probably more useful than ruwe as a general goodness-of-fit measure" |

Possible values of `astrometry_origin`, from the data model: `all_source_astrometry`
(AGIS), `gaia_source_environment` (SEAPipe), `crowded_field_source`, and the
non-single-star tables. The full list is read from the data, not assumed.

Not requested, because they do not exist in DR4 `gaia_source`:
`astrometric_params_solved` (the DR3 name), `has_rvs`, `duplicated_source`.

## 3. Official context

- DR4 `gaia_source` consolidates "the best results obtained across DPAC"; the
  per-row `astrometry_origin` says which module won.
- ESA's own guidance for a DR3-comparable sample is to restrict to
  `all_source_astrometry`.
- Known issues, published 2 December 2026, on the Source Environment analysis:
  - 21 584 sources with a parallax or a proper motion set to zero;
  - 942 spurious sources less than 75 mas from another source of the same table;
  - formal errors of the secondary sources are "effectively underestimated" and
    "cannot be trusted";
  - the `matched` flag is wrong for 7 965 000 sources.
- `ruwe` is null "for sources that only have a two-parameter solution (N = 2)".

These are the reasons the enrichment matters: the population is not "bad", it
is produced by another module, with its own documented defects.

## 4. What the probe already proves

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
is confirmed on this field, with the official column, before any acquisition.

One row of the catalogue, queried directly:
`8114090870908672 → all_source_astrometry, astrometric_params = 95
(6-parameter), astrometric_sigma5d_max = 0.0486 mas`.

## 5. How the acquisition works

`src/catalogs/enrichment.py` holds the logic, `tools/enrich_dr4.py` runs it.

```powershell
# inventory: no request, no file written
python -m tools.enrich_dr4 --dry-run

# the acquisition, resumable
python -m tools.enrich_dr4

# re-read and re-validate everything already on disk
python -m tools.enrich_dr4 --verify
```

One ADQL query per batch of 1 000 identifiers:

```sql
SELECT source_id, astrometry_origin, astrometric_params,
       astrometric_sigma5d_max, astrometric_gof_al
FROM gaiadr4.gaia_source
WHERE source_id IN (…1 000 identifiers…)
```

Measured on 9 December 2026: one batch of 1 000 identifiers returns 1 000 rows
in **1.26 s**; a single-identifier query takes 4.09 s (fixed overhead). An `IN`
list of 1 000 identifiers is about 20 KB of ADQL, which the service accepts.

A range query is rejected: the identifiers of a 100 pc selection are spread over
the whole 64-bit space, so `BETWEEN` would return the entire sky.

### Robustness

| Requirement | How |
| --- | --- |
| Batching | 1 865 batches of 1 000, sorted by identifier |
| Resume | One Parquet file per batch, named `batch_<first id>.parquet`. An existing file is re-read and re-validated, never rewritten |
| Cache | The batch files are the cache: a rerun costs only the missing batches |
| Integrity of a batch | Schema compared to the declared Arrow schema, duplicates refused, unrequested identifiers refused, missing identifiers counted and the batch refused |
| Timeouts | 60 s per request, 3 attempts, then the batch is recorded in `failures.jsonl` and the run continues |
| Backoff | 5 s, 10 s, 20 s; a 429 honours `Retry-After`, capped at 120 s |
| Incomplete response | A batch with any missing identifier is refused, never completed |
| Schema validation | Every batch is written with a fixed Arrow schema: int64, string, int16, float32, float32 |
| Progress | One line per batch: batches done, percent, rows validated, MB, elapsed, rows/s, ETA, failures, resumed |
| Concurrency | One request at a time, no parallelism, as the TAP guidance asks |
| Identifiers | `int64` from the Parquet column to the written batch; a float is refused at read time |

### Storage

```
<DATA_DIR>/DR4/enrichment/acq02/
    batch_0000000000000000013.parquet   … one per batch
    gaia_dr4_astrometry_origin.parquet  … the merged table
    acquisition.json                    … manifest: hashes, counts, timings
    failures.jsonl                      … one line per failed batch
```

`gaia_dr4_full_sky_100pc.parquet` is never rewritten. The join is explicit, by
`source_id`, at load time.

### Checks before the merge is accepted

- every batch has the declared schema;
- no duplicate identifier in a batch, none after the merge;
- no identifier outside the requested batch;
- the merged table covers the catalogue exactly, and the missing count is
  printed (a partial join is refused, not filled);
- SHA-256 of every batch and of the merged file, recorded in `acquisition.json`
  with the catalogue hash, the endpoint, the query template and the timings.

## 6. Volume, duration, risks

| Quantity | Estimate | Basis |
| --- | --- | --- |
| Batches | 1 865 | 1 864 797 / 1 000 |
| Duration | 40 min to 2 h | 1.26 s per batch, plus retries and the 4 s fixed cost per request |
| Downloaded bytes | 100 to 150 MB of JSON | 5 columns, one of them a string |
| Stored bytes | 20 to 40 MB of Parquet | dictionary-encoded string, 4 numeric columns |
| Requests | 1 865 | far below `MAX_ACQUISITION_REQUESTS = 20 000` |

Risks: a batch timeout (recorded, resumed), rate limiting (backoff, resume),
column drift (the batch fails loudly), a wrong join (refused by the checks), a
partial run (the merged file is only written when the coverage is complete).

## 7. Analysis after the acquisition

`tools/audit_dr4_origin.py` reads the catalogue and the enrichment and writes
`<DATA_DIR>/audits/dr4_origin/report.json`:

- count, share, magnitude, parallax, formal error, distance, solution types and
  indicator availability for each `astrometry_origin`;
- kept and excluded counts per origin for the four profiles;
- origin breakdown of the 30 densest level-5 cells, and the density of each cell
  with the Source Environment rows removed;
- DR3/DR4 comparison restricted to `all_source_astrometry`, with the pairs above
  one arcsecond re-measured after moving both positions to the DR4 epoch.

## 8. Status: done (9 December 2026)

| Quantity | Measured |
| --- | ---: |
| Batches | 1 865 of 1 865 |
| Failed batches | 0 |
| Rows validated | 1 864 797 |
| Duration | 4 632.2 s (1 h 17 min 12 s) |
| Rate | 402.6 rows/s |
| Bytes received | 337.5 MB |
| Merged file | 21 055 764 bytes |
| Merged SHA-256 | `049c3f431ba869703241814bb3db18ada364051491b1408305145eaa7ed63290` |
| Coverage | 1 864 797 / 1 864 797, 0 missing |
| Catalogue SHA-256 after | `537637d4…fc768`, unchanged |

Origins found: `all_source_astrometry` 788 188, `gaia_source_environment`
1 061 587, `nss_two_body_orbit` 11 796, `nss_multiple_orbits` 3 214,
`crowded_field_source` 11, `nss_vim_fl` 1.

The analysis is in [science.md §19](science.md#19-astrometric-origin-of-the-dr4-extraction-acq02).
The bytes received are above the 100–150 MB estimate of section 6: the JSON
answer carries the column names on every batch and about 181 bytes per row.
