# ACQ03 — Astrometric diagnostics and Source Environment relations for DR4

Status: acquisition protocol. Results are filled in the sections marked
"Results" after the pilot and the full runs. The DR4-10-A/B results, the raw
catalogue and ACQ02 are not modified.

## 1. Motivation

DR4-10-A and DR4-10-B left H2, H3, H4, H5, H6, H7 and H9 open. The local DR4
extract has 1 864 797 rows, of which 1 061 587 have
`astrometry_origin = gaia_source_environment` (SE). The compact groups C01,
C02 and C03 contain 2 886, 2 296 and 991 sources; C02 is about 94 % SE; C03
shows strong astrometric effect sizes. The local extract lacks a parallax-bias
column, observation counts, crowding/reliability flags, and the SE
primary/secondary relation.

ACQ03a acquires astrometric diagnostic columns for the 1 864 797 local DR4
identifiers. ACQ03b acquires the SE primary/secondary relation for the
1 061 587 local SE identifiers. No parallax correction is applied to the
production catalogue. No physical interpretation is made here.

## 2. Official sources consulted (2 January 2027)

| Source | Version / date | Used for |
| --- | --- | --- |
| ESA Gaia Archive TAP, <https://gea.esac.esa.int/tap-server/tap> | live on 2 January 2027 | `TAP_SCHEMA.tables`, `TAP_SCHEMA.columns` for `gaiadr4.gaia_source` and `gaiadr4.gaia_source_environment`; pilot and full queries |
| ESA/DPAC, *Gaia DR4 Documentation release 1.0*, `gaia_source` §25.1.1 — <https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html> | release 1.0, consulted 2 January 2027 | column definitions, units, null/zero and flag semantics |
| ESA/DPAC, *Gaia DR4 Documentation release 1.0*, `gaia_source_environment` §25.17.1 — <https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_source_environment/ssec_dm_gaia_source_environment.html> | release 1.0, consulted 2 January 2027 | `matched_to_parent`, `parent_source_id`, `parent_env_flag`, component bits, known issues |
| ESA Cosmos, *Known issues with the Gaia DR4 data* — <https://www.cosmos.esa.int/web/gaia/dr4-known-issues> | published 2 December 2026, updated 21 December 2026 | missing NSS astrometry and `blended`; duplicate sources; SE zero values, spurious sources, underestimated secondary errors, erroneous `matched` flag; tentative bias caveat |
| ESA Cosmos, *Parallax bias correction* — <https://www.cosmos.esa.int/web/gaia/dr4-parallax-bias-correction> | 2 December 2026, via DR4-10-A reference | corrected parallax = `parallax - tentative_parallax_bias`; tentative recipe, not applied here |
| Lindegren et al. 2026, A&A, DOI 10.1051/0004-6361/202661211 | metadata via DR4-10-A and DR4 data model | recipe behind `tentative_parallax_bias` |
| Harrison et al. 2023, A&A 679, A158, DOI 10.1051/0004-6361/202347371 | abstract | SEAPipe detects secondary sources around on-board primaries |
| Gaia@AIP metadata pages `gaiadr4.gaia_source` and `gaiadr4.gaia_source_environment` | consulted 2 January 2027 | independent cross-check of column names and units |

### 2.1 Service availability

On 2 January 2027 the Heidelberg Gaia@AIP TAP used by ACQ02 answered
`/capabilities` and `/tables` but returned HTTP 503 or timed out on every
synchronous query (including a one-row query). The AIP TAP returned
`503 no available server`. The official ESA Gaia Archive TAP answered metadata
and one-row queries; it returned occasional HTTP 503 under load, handled by
retry/backoff. ESA TAP is therefore the acquisition service. Its
`TAP_SCHEMA.columns` and `TAP_SCHEMA.tables` are the authority recorded here.
The Heidelberg `/tables` listing independently confirms the same 123 columns
and types for `gaiadr4.gaia_source`.

## 3. Schemas really available

### 3.1 ACQ03a — `gaiadr4.gaia_source`

| Candidate | Available | Official type | Unit | Definition (ESA DR4 release 1.0) | Null / zero semantics |
| --- | --- | --- | --- | --- | --- |
| `source_id` | yes, key | `long` (int64) | — | Unique source identifier, unique within DR4; component bits 1–7 used by SE sources | Never null; kept exact int64 |
| `tentative_parallax_bias` | yes | `double` | mas | Parallax bias correction from Lindegren et al. (2026); subtract from measured parallax | Null when recipe cannot be evaluated; 0 means no correction at that position/magnitude/colour; tentative |
| `astrometric_n_obs_al` | yes | `short` | count | Total AL observations (= CCD transits) used in the astrometric solution, independent of weight | Some observations are strongly downweighted; see `astrometric_n_good_obs_al` (already local) |
| `astrometric_n_obs_ac` | yes | `short` | count | Total AC observations (= CCD transits) used in the astrometric solution, independent of weight | Nearly all G < 13 have AC observations from 2D windows; fainter only about 1 % calibration faint stars; zero means none |
| `astrometric_matched_transits` | yes | `short` | count | FOV transits matched to the source in the AGIS astrometric solution | Always <= `matched_transits`; not computed for non-AGIS modules (pipeline-dependent) |
| `blended` | yes | `short` (byte) | code | Use of blended transits in the astrometric solution: 0 none, 1 only blended, 2 mix of blended and non-blended | 0 is a real "no blended transit" value; null for some NSS solutions per known issue (about 3 million binary sources have `blended` missing) |
| `unreliable_astrometry` | yes | `boolean` (nullable) | flag | Flag raised when the AGIS astrometric solution risks being wrong or much worse than its statistics suggest; must be used with discretion | True, false or null; null when defining quantities are unavailable (including 2-parameter solutions, some 6-parameter and non-AGIS solutions); globally true for 441 million, null for 223 million; differs from `all_source_astrometry` for 92 554 sources; set true for unmatched SEAPipe secondaries |
| `matched_transits` | **no** in `gaia_source` | — | — | Absent from `gaiadr4.gaia_source` (TAP metadata and parse error); exists only in `all_source_astrometry`, `crowded_field_source`, `bright_source_astrometry` | Not acquired; no silent substitution. `astrometric_matched_transits` is a distinct official column |
| `duplicated_source` | **no** in `gaia_source` | — | — | Absent from `gaiadr4.gaia_source` (TAP metadata and parse error); exists in `gaiadr4.all_source_astrometry` only | Not acquired; ACQ03e is out of scope. `unreliable_astrometry` is not a duplicate flag; duplicate sources are discussed in DR4 known issues |
| `astrometric_n_bad_obs_al` | **no** in DR4 | — | — | No column of this name in `gaiadr4` TAP metadata (all tables queried) | Not substituted. A derived descriptive count can be computed as `astrometric_n_obs_al - astrometric_n_good_obs_al` (`astrometric_n_good_obs_al` is already local); it is labelled derived, not an official column |

**Consequences of the three absent fields.** H3/H6 lose the direct
`matched_transits` and `duplicated_source` indicators. `unreliable_astrometry`
and the acquired observation counts remain official diagnostics. The
downweighted-observation count is available only as a declared derivation using
local `astrometric_n_good_obs_al`. A direct duplicate flag would require
ACQ03e (`all_source_astrometry`), which is not authorised.

### 3.2 ACQ03b — `gaiadr4.gaia_source_environment`

| Candidate | Available | Official type | Definition | Values / nulls |
| --- | --- | --- | --- | --- |
| `source_id` (SE table) | yes | `long` | Unique source identifier; contains a SE component number in bits 1–7 | The identifier with component bits cleared is a candidate parent/primary identifier, not necessarily the local `source_id` |
| `parent_source_id` | yes | `long` | `source_id` of the source in `all_source_astrometry` analysed by SEAPipe; same as component `source_id` with component bits not set | May be absent from the local 100 pc catalogue; a parent outside the local catalogue is not an error |
| `matched_to_parent` | yes | `short` (byte) | Whether SCON considers this component to represent the AGIS parent source (primary/secondary status): 0 = no, 1 = yes, 2 = yes one of several, 3 = cannot determine | Official primary status is 1 or 2; 0 and 3 are not interchangeable with "secondary". Known issue: formal errors of secondary sources are effectively underestimated; this relation does not establish a physical binary |
| `parent_env_flag` | yes | `short` (byte) | Nature of the parent source environment: 1 = data consistent with multiple sources; 3 = primary source is extended and additional sources are found around it | Other values not documented; kept raw. Complementary official status field |
| `solution_type` (SEAPipe) | **no** in `gaia_source_environment` | — | Not in TAP_SCHEMA for this table; `solution_type` exists in NSS tables, not in SE | Not acquired; the official primary/secondary and environment status fields are `matched_to_parent` and `parent_env_flag`; no silent substitution |

### 3.3 Exact SE join key and cardinality

`gaiadr4.gaia_source.winning_source_id_astro` is the official identifier of
the source that provided the astrometry; for SE rows it is the SE table
`source_id`. A probe on 1 000 sorted local SE identifiers showed that 251 have
`source_id != winning_source_id_astro`, and a direct `gaia_source_environment`
query on local `source_id` returned only 749 of 1 000 rows. With the official
left join `se.source_id = gs.winning_source_id_astro`, the same 1 000 IDs
returned 1 000 rows (and 50/50 on an earlier probe), one row per local
identifier.

ACQ03b therefore uses one ADQL query per batch with a LEFT JOIN on
`gaiadr4.gaia_source` restricted by the local SE `source_id` list:

```sql
SELECT gs.source_id, gs.winning_source_id_astro,
       se.source_id AS se_source_id, se.parent_source_id,
       se.matched_to_parent, se.parent_env_flag
FROM gaiadr4.gaia_source AS gs
LEFT JOIN gaiadr4.gaia_source_environment AS se
  ON se.source_id = gs.winning_source_id_astro
WHERE gs.source_id IN (...)
```

The local `source_id` stays the exact join key of the output. A row with no
SE match is kept with null SE fields and counted separately; it is never
filled. Duplicate local IDs, duplicate SE matches, or an SE identifier that
differs from `winning_source_id_astro` fail the batch.

## 4. Populations and pilot protocol

Populations use local files only:

- origin from ACQ02 `astrometry_origin`;
- C01, C02, C03 and R01–R12 from
  `<DATA_DIR>/audits/dr4_10b/concentration_sources/DR4-L5-*.parquet`
  (source_id membership, measured cells from DR4-10-B);
- G magnitude, parallax and SNR from the raw DR4 catalogue;
- Standard and Strict profiles from `config/profiles.py`.

Both pilots use 5 000 identifiers, drawn with NumPy `default_rng(20270102)`:
the seed, quotas, stratum counts, selected identifiers and method are written
under `<DATA_DIR>/DR4/enrichment/acq03a/pilot/` and `.../acq03b/pilot/`.

### 4.1 ACQ03a pilot strata

- all `crowded_field_source` (11), all `nss_vim_fl` (1);
- 250 `nss_multiple_orbits` and 400 `nss_two_body_orbit`;
- 200 each from C01, C02, C03;
- 100 from each of R01–R12;
- remaining slots filled by proportional allocation over strata
  origin (AGIS/SE) × G magnitude quintile × parallax SNR class
  (10–20, 20–50, >= 50), sampled without replacement.

### 4.2 ACQ03b pilot strata

- 250 each from C01, C02, C03 (local SE members);
- 150 from each of R01–R12;
- remaining slots filled by proportional allocation over G magnitude quintile
  in the SE control population (not in C01–C03 or R01–R12), sampled without
  replacement. Compact groups, ridge cells and field controls cover distinct
  angular density levels.

### 4.3 Pilot checks

Exact columns and types; source_id exact int64; requested/returned/missing/
unexpected/duplicate counts; null and zero rates; flag domains; parent/child
counts; parent presence in the local catalogue; timing, bytes, retries and
HTTP errors; all-null columns investigated; cost estimate for the full run.

## 5. Full acquisition

- Endpoint: ESA TAP `https://gea.esac.esa.int/tap-server/tap/sync`.
- JSON response checked: every requested ID returned exactly once; partial
  batches refused, never filled; TAP error VOTABLE/HTML/JSON bodies refused;
  503/429/network errors retried with exponential backoff; `Retry-After`
  honoured and capped; one request at a time.
- Batch size chosen from the pilot (probe showed 5 000 IDs accepted by ESA for
  both parts; final value recorded in the acquisition manifest).
- One Parquet file per batch, named `batch_<first id>.parquet`, fixed Arrow
  schema, written atomically; existing valid batch reused, never rewritten.
  Resume is by missing batch only.
- Final consolidated files, sorted by exact `source_id`, written atomically
  only when coverage is complete:

```
<DATA_DIR>/DR4/enrichment/acq03a/
    pilot/…                              selection, pilot batches, report
    batch_<id>.parquet                   validated raw batches
    gaia_dr4_astrometric_diagnostics.parquet
    acquisition.json                     endpoint, schema, counts, hashes, reprise
    validation.json                      coverage, distributions, checks
    failures.jsonl                       failed attempts, if any
<DATA_DIR>/DR4/enrichment/acq03b/
    pilot/…
    batch_<id>.parquet
    gaia_dr4_source_environment_relations.parquet
    acquisition.json
    validation.json
    failures.jsonl
```

The raw catalogue, ACQ02, profiles, displayed distances and DR4-10-B results
are untouched. Large files and individual identifiers stay outside Git.

## 6. Results

Filled after each validated step (pilot, ACQ03a, ACQ03b, descriptive
inventory).
