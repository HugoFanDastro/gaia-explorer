# Data: provenance, storage and terms of use

## What the software reads

GAIA Explorer works on a locally acquired subset of **Gaia DR3**
(`gaiadr3.gaia_source`), obtained through an ADQL query on the TAP service of
the Astronomisches Rechen-Institut in Heidelberg
(`https://gaia.ari.uni-heidelberg.de/tap`).

The catalogue used during development contains **372,226 sources** within
100 pc. That figure describes this particular extraction; it is not a property
of Gaia DR3, which contains about 1.8 billion sources.

## Storage layout

Nothing astronomical is stored inside the repository. Everything lives under
the configurable root (`GAIA_DATA_DIR`, default `C:\GAIA_Data`):

```
<root>/raw/gaia_dr3_full_sky_100pc.parquet   main catalogue (10 columns)
<root>/raw/gaia_dr3_nearby.parquet           secondary extraction
<root>/cache/gaia_dr3/level_<n>/radius_<r>_snr10_limit_<l>/pixel_<iiiii>.parquet
<root>/cache/gaia_dr3/.../pixel_<iiiii>.split     subdivision marker
<root>/cache/simbad/name_index.json          resolved name index
<root>/processed/                            reserved for derived products
<root>/audits/                               integrity reports (internal)
<root>/logs/uvicorn.log                      server log (follows this root)
<root>/logs/uvicorn_logging.json             optional generated log config
<root>/logs/acquisition/<release>/*.jsonl    structured acquisition journals
<root>/manifests/<release>/                  verified inventories (SHA-256)
<root>/stats/<release>/                      statistics and HEALPix maps
<root>/validations/                          scientific validation reports
<root>/derived/                              reproducible derived products
<root>/benchmarks/                           measurements with their protocol
<root>/acquisition.lock                      acquisition lock file
<root>/DR4/                                  DR4: raw/, processed/, cache/, lock
```

The observability spaces were added by OBS01. They are reported by
`python -m tools.obs_storage` and documented in
[observability.md](observability.md): what is measured, how, what remains
unavailable, and which figures can be trusted.

Cache directories encode the three parameters that define a selection:
HEALPix level, radius and row limit. Changing any of them produces a different
cache path, so old and new selections never collide.

## Catalogue columns

| Column | Unit | Meaning |
|---|---|---|
| `source_id` | — | Gaia DR3 source identifier (int64) |
| `ra` | deg | Right ascension, ICRS |
| `dec` | deg | Declination, ICRS |
| `parallax` | mas | Parallax |
| `parallax_error` | mas | Parallax uncertainty |
| `pmra` | mas/yr | Proper motion, RA × cos(dec) |
| `pmdec` | mas/yr | Proper motion, Dec |
| `radial_velocity` | km/s | Radial velocity (not available for every source) |
| `phot_g_mean_mag` | mag | Mean G magnitude |
| `bp_rp` | mag | BP − RP colour index |

The selection is `parallax >= 1000/radius_pc` and `parallax_over_error >= 10`.
See [science.md](science.md) for what those cuts mean and do not mean.

## Licensing of the data

The software licence of this repository (MIT) covers the original code only.
Nothing in this file is relicensed by it.

### Gaia

Gaia data are distributed by ESA under the **Creative Commons
Attribution-NonCommercial 3.0 IGO (CC BY-NC 3.0 IGO)** licence. Attribution is
mandatory; commercial use requires prior authorisation from ESA.

- Licence page: <https://www.cosmos.esa.int/web/gaia-users/license>
- ESA Space Science Archives terms: <https://www.cosmos.esa.int/web/esdc/terms-and-conditions>
- DR3 dataset DOI: <https://doi.org/10.5270/esa-qa4lep3>

Required acknowledgement:

> This work has made use of data from the European Space Agency (ESA) mission
> Gaia (<https://www.cosmos.esa.int/gaia>), processed by the Gaia Data
> Processing and Analysis Consortium (DPAC,
> <https://www.cosmos.esa.int/web/gaia/dpac/consortium>). Funding for the DPAC
> has been provided by national institutions, in particular the institutions
> participating in the Gaia Multilateral Agreement.

Because of the NonCommercial clause, **the catalogue is not part of the
software distribution** and must not be committed to the repository. Any
redistribution of a derived catalogue is a separate legal question that the
project has not resolved.

### SIMBAD

Name resolution uses SIMBAD, operated at CDS, Strasbourg. The SIMBAD service
describes itself as free of charge under the **ODbL** licence and asks for
citation of the original paper.

- SIMBAD: <https://simbad.cds.unistra.fr/simbad/>
- CDS legal terms: <https://cds.unistra.fr/legals>
- Reference: Wenger et al. 2000, A&AS 143, 9

Suggested acknowledgement:

> This research has made use of the SIMBAD database, operated at CDS,
> Strasbourg, France.

**Open point:** whether the local `name_index.json` cache (a name-to-identifier
mapping derived from SIMBAD) constitutes a derived database under ODbL has not
been legally assessed. The cache is therefore deliberately excluded from
version control.

## Rules followed by this repository

- No catalogue, cache, FITS, VOTable or Parquet file is committed.
- No audit report is committed.
- Data licences are documented separately from the software licence: the MIT
  licence of this repository covers the original code only, and grants no right
  over the data, the caches or the SIMBAD content.
- Any figure quoted from the data (source counts, completeness fractions) is
  measured on the local extraction and labelled as such.

## Reproducing the catalogue

```powershell
python main.py --full-sky --radius 100 --no-map
```

The result depends on the state of the upstream archive at query time. Gaia
DR3 is a fixed release, but the query uses `SELECT TOP 10000` without an
`ORDER BY`, so a region that hits the limit returns an arbitrary subset; the
code detects this and subdivides rather than accepting a truncated region. A
byte-identical reproduction of an older extraction is therefore not guaranteed.

## Integrity

The acquisition pipeline validates every region before caching it: identifier
uniqueness, identifier range consistency, finite and physically plausible
values, parallax cut and signal-to-noise cut. A region failing validation is
never written to the cache. Cache files are written atomically, so an
interrupted acquisition leaves temporary files, not partial Parquet files.

## Gaia DR4

Gaia DR4 was released on **2 December 2026** and is served by the Gaia ESA
Archive. Availability was checked on 7 December 2026 with single-row ADQL
queries only, no bulk download:

| Service | Schema | Verification |
| --- | --- | --- |
| ESA TAP (`gea.esac.esa.int/tap-server/tap`) | `gaiadr4` | 120 tables; `SELECT TOP 1 source_id, ra, dec, parallax, phot_g_mean_mag FROM gaiadr4.gaia_source` returns a row |
| ESA TAP, DR3 | `gaiadr3` | still served; `SELECT TOP 1 source_id FROM gaiadr3.gaia_source` returns a row |
| Heidelberg TAP (`gaia.ari.uni-heidelberg.de/tap`) | `gaiadr4` | 58 tables; `SELECT TOP 1 source_id FROM gaiadr4.gaia_source` returns a row |

The main source table announced by ESA holds about 2.0 billion sources (586 GB,
against 10 TB of total DR4 products), with the source parameters consolidated
from several processing modules and lower-level epochs published separately.
The column count could not be read from `TAP_SCHEMA.columns` on ESA (the count
query answered zero, so the schema view is not exposed there); columns are
confirmed per query instead.

The acquisition engine can now fetch DR4 into its own tree
(`C:\GAIA_Data\DR4`), with its own table, columns and per-row reference epoch:
DR4 rows carry `ref_epoch = 2017.5`, where DR3 uses 2016.0. The verified schema,
the selection criteria and the acquisition commands are in [dr4.md](dr4.md).
DR3 remains the production catalogue, keeps its historical paths, and is never
mixed with DR4: identifiers, epochs and cached regions are kept per release. Before a migration, the source identifier encoding, the column names and
units of the astrometric and photometric products, the availability of the
fields the selection depends on, and the effect of the consolidation on
`bp_rp`, parallax signal-to-noise and proper-motion flags must all be re-verified
against the DR4 data model. A 2-billion-source catalogue would also change the
transport and memory budget measured in `benchmarks.md`, which is sized for
372 226 sources.
