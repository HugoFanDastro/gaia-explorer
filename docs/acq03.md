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
| ESA/DPAC, *Gaia DR4 Documentation release 1.0*, catalogue statistics §22.1.1 — <https://gea.esac.esa.int/archive/documentation/GDR4/Catalogue_consolidation/chap_cu9gat/sec_cu9gat_intro/ssec_cu9gat_gs_stats.html> | release 1.0, consulted 2 January 2027 | global null counts, ranges and zero ranges for `gaia_source` fields; confirms `astrometric_n_obs_ac` is globally 0 (min = max = mean = std = 0) |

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
| `astrometric_n_obs_ac` | yes | `short` | count | Total AC observations (= CCD transits) used in the astrometric solution, independent of weight | **For DR4 the value is always zero**: the data model states that AC observations are not used by AGIS even for 2D windows. ESA Table 22.1 gives minimum, maximum, mean and standard deviation all 0, with 81 332 459 null values. Retained as official column, not usable as a count diagnostic |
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

The exact reference SQL (left join) is:

```sql
SELECT gs.source_id, gs.winning_source_id_astro,
       se.source_id AS se_source_id, se.parent_source_id,
       se.matched_to_parent, se.parent_env_flag
FROM gaiadr4.gaia_source AS gs
LEFT JOIN gaiadr4.gaia_source_environment AS se
  ON se.source_id = gs.winning_source_id_astro
WHERE gs.source_id IN (...)
```

The pilot used this LEFT JOIN on 5 000 IDs: 5 000 rows returned, one per local
ID, in 59.7 s (two attempts, one HTTP 503, 436 046 response bytes). A repeated
two-step probe was much faster and is retained for the full run: first query
the official bridge, then query SE by exact winning identifiers, then rebuild
the left relation locally:

```sql
SELECT source_id, winning_source_id_astro
FROM gaiadr4.gaia_source
WHERE source_id IN (...);

SELECT source_id, parent_source_id, matched_to_parent, parent_env_flag
FROM gaiadr4.gaia_source_environment
WHERE source_id IN (...);
```

Probes of the two-step method on sorted pilot IDs: 200 IDs 13.9 s (one
retry), 1 000 IDs 6.6 s (one retry), 2 000 IDs 15.4 s (two retries); a
5 000-ID SE request failed after six HTTP 503. The two-step method reproduces
the LEFT JOIN semantics: every local ID must have exactly one winning
identifier (missing, duplicate or null fails the batch); SE identifiers not
requested or duplicated fail the batch. A winning identifier with no SE row
keeps null SE fields and is counted as `se_unmatched`; it is never filled.
Duplicate local IDs, or an SE identifier that differs from
`winning_source_id_astro`, also fail the batch.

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
- Batch size chosen from the pilot and availability probes: 5 000 IDs for
  ACQ03a (accepted, 1 attempt in the pilot); 1 000 IDs for ACQ03b two-step
  (5 000-ID SE requests returned repeated HTTP 503 on 2 January 2027; final
  values are recorded in the acquisition manifests).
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

### 6.1 Pilots (2 January 2027)

Both pilots selected 5 000 unique exact int64 identifiers with seed
20270102 and returned 5 000 rows, 0 missing, 0 duplicate and 0 unexpected.
Selections, queries, batches, schema and reports remain under
`C:\GAIA_Data\DR4\enrichment\acq03a\pilot\` and `...\acq03b\pilot\`
(outside Git).

**ACQ03a pilot.** 1 attempt, 10.4 s, 272 236 bytes, 1 batch. Origins:
all_source_astrometry 2 089, gaia_source_environment 2 248,
nss_two_body_orbit 401, nss_multiple_orbits 250, crowded_field_source 11,
nss_vim_fl 1. Populations: C01 202, C02 204, C03 204, R01–R12 123–150,
control 2 815. All null counts below are **published null values** on returned
rows, not missing responses:

- `tentative_parallax_bias`: 2 259 null (all 2 248 SE rows and all 11
  crowded-field rows); 2 741 non-null, range −0.072155 to −0.016306 mas,
  median −0.029660 mas, no zero in the pilot. Non-null for AGIS and NSS.
- `astrometric_n_obs_al`: 2 248 null (exactly the SE rows); non-null range
  10–2 423, median 201.5.
- `astrometric_n_obs_ac`: 2 248 null (exactly the SE rows); all 2 752
  non-null values are 0, including all 413 G < 13 returned rows. This matches
  ESA DR4 Table 22.1 (global min = max = mean = std = 0, 81 332 459 nulls) and
  the DR4 data model note that AC observations are not used by AGIS. The
  column is retained as officially published, but it carries no variance and
  is not scientifically exploitable as an AC count in DR4. It is not an
  acquisition failure; no substitute is invented.
- `astrometric_matched_transits`: 0 null; 2 900 zeros; range 0–192. Non-zero
  and variable for AGIS (8–192) and crowded-field (10–41); exactly 0 for all
  SE and NSS rows.
- `blended`: 0 null; counts 0: 3 973, 1: 210, 2: 817. Non-zero only in AGIS and
  crowded-field rows; 0 for all SE and NSS pilot rows. Known DR4 issues may
  produce null `blended` for specific NSS solutions; none were drawn in the
  pilot; full-run nulls will be reported if they occur.
- `unreliable_astrometry`: 709 null = 46 SE + all 11 crowded-field + all
  652 NSS rows (401 + 250 + 1); AGIS has 0 null. Non-null: 3 911 true
  (1 709 AGIS + 2 202 SE), 380 false (all AGIS). This is a published nullable
  flag, not a missing response.

Pilot size suggests about 373 batches of 5 000 for 1 864 797 rows; the pilot
timing is an indicative 3 879 s and 101.5 MB. The actual full run records its
own totals.

**ACQ03b pilot.** LEFT JOIN query, 2 attempts (one HTTP 503), 59.7 s,
436 046 bytes, 5 000 local SE rows, one row per local ID, 0 unmatched
(`se_unmatched = 0`). Origins: all 5 000 `gaia_source_environment`.
Populations: C01/C02/C03 250 each, R01–R12 150 each, control 2 450.
`winning_source_id_astro` differs from local `source_id` for 113 rows;
`matched_to_parent`: 0 for 4 887 rows, 1 for 93, 2 for 20, 3 for 0;
`parent_env_flag`: 1 for 5 000, 3 for 0; no null in these two fields or in
`parent_source_id`. The crosstab is exact: `matched_to_parent` is 1 or 2 (113 rows) exactly when
`parent_source_id == local source_id` and `winning_source_id_astro != local
source_id`; `matched_to_parent` is 0 (4 887 rows) exactly when
`winning_source_id_astro == local source_id` and `parent_source_id != local
source_id`. In the pilot selection, `parent_source_id` is present for those
113 rows (it equals the local ID) and absent for the other 4 887; presence in
the full local catalogue is measured after the full run and is not an error
either way. No duplicate or conflicting relation was observed; these
relations are not interpreted as physical binaries.

The pilot meets the passage conditions: official schemas verified, exact IDs
preserved, one-to-one local row cardinality established, null semantics
separated from missing responses, timing and volume bounded, no scope change.
The all-zero `astrometric_n_obs_ac` is a documented DR4 property, not an
error; ACQ03a and ACQ03b are independent and both proceed.
