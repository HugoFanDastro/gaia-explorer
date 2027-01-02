"""DR4-10-A inventory and provenance audit of the local Gaia data.

Reads the local DR4 catalogue, the ACQ02 enrichment and the DR3 reference
catalogue, verifies their fingerprints, inventories every column with its type,
unit, definition, availability and missing rate, splits the missing and
published values by astrometric origin, reproduces the four profile
populations and checks the documented selection.

Read-only: no network access, no catalogue is written, no threshold is
changed. One JSON report is written outside the repository, under
``<DATA_DIR>/audits/dr4_10a/``.

    .venv/Scripts/python.exe -m tools.dr4_10a_inventory
    .venv/Scripts/python.exe -m tools.dr4_10a_inventory --dry-run
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow
import pyarrow.parquet as pq

from config.profiles import COVARIANCE_COLUMNS
from config.releases import DR3, DR4
from config.settings import DATA_DIR
from src.science.profiles import evaluate

MISSION = "DR4-10-A"

DR4_CATALOGUE = Path(DATA_DIR) / "DR4" / "raw" / "gaia_dr4_full_sky_100pc.parquet"
ENRICHMENT_FILE = Path(DATA_DIR) / "DR4" / "enrichment" / "acq02" / (
    "gaia_dr4_astrometry_origin.parquet"
)
DR3_CATALOGUE = Path(DATA_DIR) / "raw" / "gaia_dr3_full_sky_100pc.parquet"
DEFAULT_OUTPUT = Path(DATA_DIR) / "audits" / "dr4_10a"

#: Fingerprints expected for the reference extraction (DR4-02, ACQ02, DR3).
EXPECTED_SHA256 = {
    "dr4": "537637d4da6442273adf2b5f2ce2ff848e76e0cb777844955e8c6f2dc16fc768",
    "enrichment": "049c3f431ba869703241814bb3db18ada364051491b1408305145eaa7ed63290",
    "dr3": "72b12fff920ff7a2b13863110080f0fe06e72905d5ad5ee8e432ef6fa23f4f18"
}

EXPECTED_COUNTS = {"dr4": 1864797, "enrichment": 1864797, "dr3": 372226}

SELECTION = {"minimum_parallax_mas": 10.0, "minimum_parallax_over_error": 10.0}

#: Reference epoch documented for DR4 and DR3 (Gaia DR4 data model, J2017.5;
#: the local DR3 extract has no ref_epoch column, J2016.0 is documented).
DR4_REFERENCE_EPOCH = 2017.5
DR3_REFERENCE_EPOCH = 2016.0

#: One entry per column: unit, official definition, scientific use, limits.
#: ``concerned_origins`` names the astrometric origins that publish the column.
DR4_METADATA = (
    ("source_id", None, "Unique source identifier within Gaia DR4 (int64)",
     "Join key; nested HEALPix index in bits 36-63",
     "Unique within a release only; not a physical identity across releases",
     "all"),
    ("ra", "deg", "Right ascension in ICRS at ref_epoch",
     "Sky position, unit vector, field and control definition",
     "Referred to J2017.5; propagate before comparing with DR3 (J2016.0)",
     "all"),
    ("dec", "deg", "Declination in ICRS at ref_epoch",
     "Sky position, unit vector, field and control definition",
     "Referred to J2017.5; propagate before comparing with DR3 (J2016.0)",
     "all"),
    ("parallax", "mas", "Measured absolute stellar parallax at ref_epoch",
     "Primary selection variable; inverse-distance estimator",
     "Truncated selection (>= 10 mas); formal error is not the real error; "
     "global DR4 zero point about -46 microarcsec",
     "all origins; formal errors are not trusted for secondary SEAPipe sources"),
    ("parallax_error", "mas", "Formal standard error of the parallax",
     "Signal-to-noise and precision comparison; distance uncertainty proxy",
     "Formal only: a fit precision, not an accuracy; underestimated for "
     "SEAPipe secondary sources",
     "all"),
    ("parallax_over_error", None, "Parallax divided by its formal standard error",
     "Selection cut (>= 10); precision comparison at fixed magnitude",
     "A cut on the formal ratio cannot reject a population whose formal "
     "errors are too small",
     "all"),
    ("pmra", "mas yr^-1", "Proper motion in right ascension, pmra = mua*cos(dec)",
     "Kinematics, epoch propagation, membership candidates",
     "Already includes cos(dec); never divide by cos(dec) a second time",
     "all"),
    ("pmdec", "mas yr^-1", "Proper motion in declination",
     "Kinematics, epoch propagation, membership candidates",
     "Same limits as pmra for secondary SEAPipe sources",
     "all"),
    ("radial_velocity", "km s^-1", "Spectroscopic radial velocity",
     "Complete 3D kinematics and membership",
     "Missing values must stay missing: never zero, never extrapolated",
     "published per origin; rare outside AGIS"),
    ("phot_g_mean_mag", "mag", "Mean G-band apparent magnitude",
     "Luminosity proxy, magnitude matching of controls, HR diagram",
     "Not extinction corrected; photometric origin is a separate column",
     "all"),
    ("bp_rp", "mag", "BP - RP colour index",
     "HR diagram and colour comparisons",
     "Missing for most faint rows: absence of colour is not a red colour",
     "published per origin"),
    ("ra_error", "mas", "Formal standard error of right ascension",
     "Astrometric precision and covariance reconstruction",
     "Formal only", "all"),
    ("dec_error", "mas", "Formal standard error of declination",
     "Astrometric precision and covariance reconstruction",
     "Formal only", "all"),
    ("pmra_error", "mas yr^-1", "Formal standard error of pmra",
     "Proper motion precision and covariance reconstruction",
     "Formal only", "all"),
    ("pmdec_error", "mas yr^-1", "Formal standard error of pmdec",
     "Proper motion precision and covariance reconstruction",
     "Formal only", "all"),
    ("radial_velocity_error", "km s^-1", "Formal standard error of radial_velocity",
     "Radial velocity reliability",
     "Published only with a radial velocity; formal only", "with radial velocity"),
    ("ra_dec_corr", None, "Correlation ra/dec (dimensionless, [-1, 1])",
     "Reconstruct the 5x5 astrometric covariance",
     "An unknown covariance is not zero; all ten must be published",
     "all"),
    ("ra_parallax_corr", None, "Correlation ra/parallax", "Covariance reconstruction",
     "Unknown is not zero", "all"),
    ("ra_pmra_corr", None, "Correlation ra/pmra", "Covariance reconstruction",
     "Unknown is not zero", "all"),
    ("ra_pmdec_corr", None, "Correlation ra/pmdec", "Covariance reconstruction",
     "Unknown is not zero", "all"),
    ("dec_parallax_corr", None, "Correlation dec/parallax", "Covariance reconstruction",
     "Unknown is not zero", "all"),
    ("dec_pmra_corr", None, "Correlation dec/pmra", "Covariance reconstruction",
     "Unknown is not zero", "all"),
    ("dec_pmdec_corr", None, "Correlation dec/pmdec", "Covariance reconstruction",
     "Unknown is not zero", "all"),
    ("parallax_pmra_corr", None, "Correlation parallax/pmra",
     "Covariance reconstruction", "Unknown is not zero", "all"),
    ("parallax_pmdec_corr", None, "Correlation parallax/pmdec",
     "Covariance reconstruction", "Unknown is not zero", "all"),
    ("pmra_pmdec_corr", None, "Correlation pmra/pmdec", "Covariance reconstruction",
     "Unknown is not zero", "all"),
    ("astrometric_excess_noise", "mas", "Rescaled astrometric excess noise epsilon_R",
     "Fit quality indicator, rescaled in DR4",
     "DR4 scale, not comparable to the DR3 excess noise or its 2 mas cut",
     "AGIS only; null for SEAPipe, crowded field and NSS"),
    ("ruwe", None, "Renormalised unit weight error",
     "Fit quality indicator",
     "Published for every AGIS row and no other origin; null for "
     "two-parameter solutions; absence is not bad astrometry",
     "all_source_astrometry only (measured); null for other origins"),
    ("visibility_periods_used", "count", "Number of visibility periods used",
     "Observation coverage; documented floor of 10 for a robust parallax",
     "0 is a not-computed marker for SEAPipe, crowded field and NSS; "
     "not zero observations",
     "AGIS and crowded field; null/0 for SEAPipe and NSS"),
    ("astrometric_n_good_obs_al", "count", "Number of good AL observations",
     "Observation count, distinct from visibility periods",
     "Not a substitute for visibility_periods_used", "AGIS; unavailable for SEAPipe"),
    ("astrometric_chi2_al", None, "Along-scan chi-square of the astrometric fit",
     "Fit quality, raw chi-square", "Depends on the number of degrees of freedom",
     "AGIS"),
    ("ipd_frac_multi_peak", "%", "Percent of IPD windows with more than one peak",
     "Source blending indicator",
     "Percent, not a fraction; threshold is a measured percentile", "all"),
    ("phot_bp_mean_mag", "mag", "Integrated BP mean magnitude",
     "Colour and photometry",
     "Missing for most faint rows; not extinction corrected", "all"),
    ("phot_rp_mean_mag", "mag", "Integrated RP mean magnitude",
     "Colour and photometry",
     "Missing for most faint rows; not extinction corrected", "all"),
    ("phot_bp_mean_flux_error", "electron s^-1", "Error on the integrated BP mean flux",
     "Photometric precision", "Flux error, not magnitude error", "all"),
    ("phot_rp_mean_flux_error", "electron s^-1", "Error on the integrated RP mean flux",
     "Photometric precision", "Flux error, not magnitude error", "all"),
    ("ref_epoch", "Julian year (TCB)", "Reference epoch of the astrometric parameters",
     "Epoch propagation per source",
     "J2017.5 for every row of this extraction, read per row never assumed",
     "all")
)

ENRICHMENT_METADATA = (
    ("source_id", None, "Join key to the DR4 catalogue (int64)",
     "Exact 64-bit join on identifier",
     "Never converted to float; unique within the release",
     "all"),
    ("astrometry_origin", None, "Module that provided the consolidated astrometry",
     "Split populations by astrometric pipeline",
     "Categorical population label, not a quality label",
     "all; names the origin itself"),
    ("astrometric_params", None, "Bitmask of the estimated astrometric parameters",
     "Solution type (31, 95, 2079, 2463, 3999, 4127 measured)",
     "Bitmask, not an ordinal quality score", "all"),
    ("astrometric_sigma5d_max", "mas", "Longest semi-major axis of the 5-d error ellipsoid",
     "Precision scale for AGIS and crowded-field solutions",
     "Null except AGIS, crowded field and acceleration and jerk solutions",
     "all_source_astrometry and crowded_field_source"),
    ("astrometric_gof_al", None, "Gaussianised goodness-of-fit statistic (sigma)",
     "Fit quality for AGIS rows",
     "Normally distributed with zero mean and unit variance for a good fit; "
     "null for SEAPipe and NSS",
     "all_source_astrometry and crowded_field_source")
)

DR3_METADATA = (
    ("source_id", None, "Unique source identifier within Gaia DR3 (int64)",
     "DR3/DR4 comparison", "Not a physical identity across releases",
     "single population"),
    ("ra", "deg", "Right ascension in ICRS at J2016.0",
     "DR3 position", "Epoch J2016.0, 1.5 yr before DR4", "single population"),
    ("dec", "deg", "Declination in ICRS at J2016.0",
     "DR3 position", "Epoch J2016.0, 1.5 yr before DR4", "single population"),
    ("parallax", "mas", "Measured parallax at J2016.0",
     "DR3 distance and selection", "Truncated selection, inverse-parallax bias",
     "single population"),
    ("parallax_error", "mas", "Formal standard error of the DR3 parallax",
     "DR3 precision", "Formal only", "single population"),
    ("pmra", "mas yr^-1", "Proper motion in RA, pmra = mua*cos(dec)",
     "DR3 kinematics", "Includes cos(dec)", "single population"),
    ("pmdec", "mas yr^-1", "Proper motion in dec",
     "DR3 kinematics", "Same conventions as DR4", "single population"),
    ("radial_velocity", "km s^-1", "Spectroscopic radial velocity",
     "DR3 kinematics", "Missing values stay missing", "single population"),
    ("phot_g_mean_mag", "mag", "Mean G magnitude", "DR3 photometry",
     "Not extinction corrected", "single population"),
    ("bp_rp", "mag", "BP - RP colour", "DR3 colour", "No extinction correction",
     "single population")
)


def sha256_file(path, block=1024 * 1024):
    digest = sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(block), b""):
            digest.update(chunk)
    return digest.hexdigest()


def reference_epoch_of(kind):
    return DR4_REFERENCE_EPOCH if kind == "dr4" else DR3_REFERENCE_EPOCH


def missing_rate(values):
    """Fraction of missing (null or NaN) values; zero is a value, not missing."""

    series = pd.Series(values) if not isinstance(values, pd.Series) else values
    if len(series) == 0:
        return None
    return round(float(series.isna().mean()), 6)


def fingerprint(path, expected=None):
    path = Path(path)
    if not path.is_file():
        return {"path": str(path), "exists": False}
    digest = sha256_file(path)
    return {
        "path": str(path),
        "exists": True,
        "bytes": int(path.stat().st_size),
        "sha256": digest,
        "expected_sha256": expected,
        "match": (digest == expected) if expected else None
    }


def read_parquet(path):
    return pd.read_parquet(path)


def inventory(frame, metadata, group, per_origin=None):
    """One row per declared column: type, unit, definition, availability."""

    rows = []
    for name, unit, definition, utility, limits, origins in metadata:
        available = name in frame.columns
        entry = {
            "column": name,
            "group": group,
            "unit": unit,
            "definition": definition,
            "utility": utility,
            "limits": limits,
            "origins_concerned": origins,
            "available": available
        }
        if available:
            series = frame[name]
            entry["dtype"] = str(series.dtype)
            entry["count"] = int(len(series))
            entry["missing"] = int(series.isna().sum())
            entry["missing_rate"] = missing_rate(series)
            if per_origin:
                entry["missing_rate_by_origin"] = per_origin.get(name, {})
        else:
            entry["dtype"] = None
            entry["count"] = 0
            entry["missing"] = None
            entry["missing_rate"] = None
        rows.append(entry)
    return rows


def selection_checks(frame):
    """Documented selection and identifier checks on the DR4 catalogue."""

    identifiers = frame["source_id"]
    parallax = frame["parallax"].to_numpy(dtype=float)
    ratio = frame["parallax_over_error"].to_numpy(dtype=float)
    epochs = frame["ref_epoch"].to_numpy(dtype=float) if "ref_epoch" in frame else None

    checks = {
        "rows": int(len(frame)),
        "source_id_dtype": str(identifiers.dtype),
        "source_id_is_int64": str(identifiers.dtype) == "int64",
        "source_id_unique": bool(identifiers.is_unique),
        "source_id_duplicates": int(len(identifiers) - identifiers.nunique()),
        "parallax_min_mas": float(np.nanmin(parallax)) if len(parallax) else None,
        "parallax_max_mas": float(np.nanmax(parallax)) if len(parallax) else None,
        "parallax_below_cut": int((parallax < SELECTION["minimum_parallax_mas"]).sum()),
        "parallax_over_error_min": float(np.nanmin(ratio)) if len(ratio) else None,
        "parallax_over_error_below_cut": int(
            (ratio < SELECTION["minimum_parallax_over_error"] - 1e-5).sum()
        ),
        "ra_in_range": bool(
            frame["ra"].between(0.0, 360.0, inclusive="both").all()
        ),
        "dec_in_range": bool(
            frame["dec"].between(-90.0, 90.0, inclusive="both").all()
        )
    }
    if epochs is not None:
        unique_epochs = np.unique(epochs[np.isfinite(epochs)])
        checks["ref_epoch_values"] = [float(value) for value in unique_epochs]
        checks["ref_epoch_all_j2017_5"] = bool(
            len(unique_epochs) == 1
            and abs(unique_epochs[0] - DR4_REFERENCE_EPOCH) < 1e-9
        )
    return checks


def join_enrichment(catalogue, enrichment):
    """Exact int64 join, one-to-one, with no silent loss."""

    left = catalogue["source_id"]
    right = enrichment["source_id"]

    if str(left.dtype) != "int64" or str(right.dtype) != "int64":
        raise ValueError("Les identifiants doivent etre des entiers int64.")

    if not left.is_unique or not right.is_unique:
        raise ValueError("Identifiants en double dans le catalogue ou l'enrichissement.")

    merged = catalogue.merge(
        enrichment[["source_id", "astrometry_origin", "astrometric_params",
                    "astrometric_sigma5d_max", "astrometric_gof_al"]],
        on="source_id",
        how="left",
        validate="one_to_one",
        sort=False
    )

    matched = int(merged["astrometry_origin"].notna().sum())
    summary = {
        "catalogue_rows": int(len(catalogue)),
        "enrichment_rows": int(len(enrichment)),
        "merged_rows": int(len(merged)),
        "matched": matched,
        "missing": int(len(merged) - matched),
        "complete": bool(matched == len(catalogue) == len(enrichment))
    }
    return merged, summary


def build_origin_blocks(merged):
    """Counts, availability and distributions per astrometric origin."""

    indicators = (
        "parallax", "parallax_error", "ruwe", "astrometric_excess_noise",
        "visibility_periods_used", "ipd_frac_multi_peak", "bp_rp",
        "radial_velocity", "phot_bp_mean_mag", "phot_rp_mean_mag",
        "phot_g_mean_mag", "astrometric_sigma5d_max", "astrometric_gof_al"
    )
    medians = (
        "phot_g_mean_mag", "parallax", "parallax_error", "parallax_over_error",
        "ruwe", "astrometric_excess_noise", "visibility_periods_used",
        "astrometric_sigma5d_max", "astrometric_gof_al"
    )
    total = len(merged)
    blocks = {}
    origin_series = merged["astrometry_origin"]
    origin_masks = {
        str(origin): origin_series == origin
        for origin in origin_series.dropna().unique()
    }
    per_origin_missing = {
        column: {}
        for column in merged.columns
        if column not in ("source_id", "astrometry_origin", "astrometric_params")
    }
    per_origin_missing["covariance_complete"] = {}

    for origin_name, mask in origin_masks.items():
        for column in per_origin_missing:
            if column == "covariance_complete" or column not in merged.columns:
                continue
            per_origin_missing[column][origin_name] = missing_rate(
                merged.loc[mask, column]
            )

    for origin, group in merged.groupby("astrometry_origin", dropna=True, sort=False):
        origin = str(origin)
        count = int(len(group))
        entry = {
            "count": count,
            "share": round(count / total, 6) if total else None,
            "missing_rate": {},
            "medians": {},
            "astrometric_params": {
                str(int(key)): int(value)
                for key, value in group["astrometric_params"].value_counts().sort_index().items()
            }
        }
        for column in indicators:
            if column not in group.columns:
                continue
            rate = missing_rate(group[column])
            published = group[column].notna()
            entry["missing_rate"][column] = rate
            per_origin_missing[column][origin] = rate
            if column in medians and published.any():
                values = group.loc[published, column].to_numpy(dtype=float)
                values = values[np.isfinite(values)]
                entry["medians"][column] = (
                    float(np.median(values)) if values.size else None
                )
        covariance = np.isfinite(
            group[list(COVARIANCE_COLUMNS)].to_numpy(dtype=float)
        ).all(axis=1)
        entry["covariance_complete"] = {
            "published": int(covariance.sum()),
            "missing_rate": round(float(1.0 - covariance.mean()), 6) if count else None
        }
        per_origin_missing["covariance_complete"][origin] = entry["covariance_complete"]["missing_rate"]
        blocks[origin] = entry

    return blocks, per_origin_missing


def profile_populations(frame):
    """Reproduce the four documented DR4 profiles from config/profiles.py."""

    report = {}
    for name in ("raw", "standard", "strict", "custom"):
        result = evaluate(frame, name)
        report[name] = {
            "available": result.get("available"),
            "kept": result.get("kept"),
            "excluded": result.get("excluded"),
            "excluded_quality": result.get("excluded_quality"),
            "excluded_missing": result.get("excluded_missing"),
            "excluded_both": result.get("excluded_both"),
            "kept_fraction": result.get("kept_fraction"),
            "criteria": [
                {
                    "key": item["key"], "column": item["column"],
                    "minimum": item["minimum"], "maximum": item["maximum"],
                    "origin": item["origin"], "failing": item["failing"],
                    "undecidable": item["undecidable"]
                }
                for item in result.get("criteria", [])
            ]
        }
    return report


def library_versions():
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "pyarrow": pyarrow.__version__
    }


def run(catalogue_path, enrichment_path, dr3_path, output_path,
        reference_hashes=True, dry_run=False, stream=None):
    """Build the inventory report; return (report, exit_code)."""

    if stream is None:
        stream = sys.stdout
    started = time.perf_counter()
    paths = {
        "dr4": Path(catalogue_path),
        "enrichment": Path(enrichment_path),
        "dr3": Path(dr3_path)
    }
    for kind, path in paths.items():
        if not path.is_file():
            print(f"Fichier absent : {kind} ({path})", file=stream)
            return None, 2

    files = {}
    for kind, path in paths.items():
        expected = EXPECTED_SHA256.get(kind) if reference_hashes else None
        files[kind] = fingerprint(path, expected)
        files[kind]["rows_expected"] = EXPECTED_COUNTS.get(kind)

    catalogue = read_parquet(paths["dr4"])
    enrichment = read_parquet(paths["enrichment"])
    dr3 = read_parquet(paths["dr3"])

    files["dr4"]["rows"] = int(len(catalogue))
    files["dr4"]["columns"] = int(len(catalogue.columns))
    files["enrichment"]["rows"] = int(len(enrichment))
    files["enrichment"]["columns"] = int(len(enrichment.columns))
    files["dr3"]["rows"] = int(len(dr3))
    files["dr3"]["columns"] = int(len(dr3.columns))

    merged, join = join_enrichment(catalogue, enrichment)
    origins, per_origin_missing = build_origin_blocks(merged)

    dr4_inventory = inventory(catalogue, DR4_METADATA, "dr4", per_origin_missing)
    enrichment_inventory = inventory(merged, ENRICHMENT_METADATA, "enrichment",
                                     per_origin_missing)
    dr3_inventory = inventory(dr3, DR3_METADATA, "dr3")

    checks = selection_checks(catalogue)
    checks["enrichment_join_complete"] = join["complete"]
    checks["dr3_source_id_is_int64"] = str(dr3["source_id"].dtype) == "int64"
    checks["dr3_source_id_unique"] = bool(dr3["source_id"].is_unique)

    profiles = profile_populations(catalogue)

    hashes_ok = all(
        files[kind]["match"] is not False for kind in ("dr4", "enrichment", "dr3")
    )
    checks["reference_hashes_match"] = hashes_ok if reference_hashes else None

    failures = []
    for key in ("source_id_is_int64", "source_id_unique", "ra_in_range",
                "dec_in_range", "enrichment_join_complete",
                "dr3_source_id_is_int64", "dr3_source_id_unique"):
        if not checks.get(key):
            failures.append(key)
    if checks.get("parallax_below_cut"):
        failures.append("parallax_below_cut")
    if checks.get("parallax_over_error_below_cut"):
        failures.append("parallax_over_error_below_cut")
    if checks.get("ref_epoch_all_j2017_5") is False:
        failures.append("ref_epoch_all_j2017_5")
    if reference_hashes and not hashes_ok:
        failures.append("reference_hashes_match")
    for kind in ("dr4", "enrichment", "dr3"):
        expected_rows = EXPECTED_COUNTS.get(kind)
        if reference_hashes and expected_rows and files[kind].get("rows") != expected_rows:
            failures.append(f"{kind}_row_count")

    report = {
        "mission": MISSION,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "environment": library_versions(),
        "files": files,
        "join": join,
        "catalogue": checks,
        "selection": SELECTION,
        "reference_epoch": {
            "dr4_read_per_row": DR4_REFERENCE_EPOCH,
            "dr3_documented": DR3_REFERENCE_EPOCH
        },
        "declared_columns": {
            "dr4_release_columns": len(DR4.columns),
            "dr3_release_columns": len(DR3.columns)
        },
        "origin_populations": origins,
        "profiles": profiles,
        "column_inventory": {
            "dr4": dr4_inventory,
            "enrichment": enrichment_inventory,
            "dr3": dr3_inventory
        },
        "failures": failures,
        "duration_s": round(time.perf_counter() - started, 3)
    }

    if not dry_run:
        output_path = Path(output_path)
        output_path.mkdir(parents=True, exist_ok=True)
        target = output_path / "inventory.json"
        target.write_text(
            json.dumps(report, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )
        report["report_path"] = str(target)

    print(f"Rapport DR4-10-A : {len(failures)} echec(s)", file=stream)
    print(f"DR4 : {files['dr4'].get('rows')} lignes, "
          f"{files['dr4'].get('columns')} colonnes, "
          f"empreinte {'ok' if files['dr4']['match'] is not False else 'ECART'}",
          file=stream)
    print(f"Enrichissement : {files['enrichment'].get('rows')} lignes, "
          f"appariement complet : {join['complete']}", file=stream)
    print(f"DR3 : {files['dr3'].get('rows')} lignes", file=stream)
    print("Origines : " + ", ".join(
        f"{name}={block['count']}" for name, block in origins.items()
    ), file=stream)
    print("Profils : " + ", ".join(
        f"{name}={item['kept']}" for name, item in profiles.items()
    ), file=stream)
    if failures:
        print("Echecs : " + ", ".join(failures), file=stream)

    return report, (0 if not failures else 1)


def build_parser():
    parser = argparse.ArgumentParser(
        description="Inventaire DR4-10-A (lecture seule, hors reseau)"
    )
    parser.add_argument("--catalogue", default=str(DR4_CATALOGUE),
                        help="Catalogue DR4 Parquet")
    parser.add_argument("--enrichment", default=str(ENRICHMENT_FILE),
                        help="Enrichissement ACQ02 Parquet")
    parser.add_argument("--dr3", default=str(DR3_CATALOGUE),
                        help="Catalogue DR3 Parquet")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT),
                        help="Repertoire du rapport JSON hors depot")
    parser.add_argument("--no-reference-hashes", action="store_true",
                        help="Ne pas exiger les empreintes de reference")
    parser.add_argument("--dry-run", action="store_true",
                        help="N'ecrit pas le rapport")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    report, code = run(
        args.catalogue, args.enrichment, args.dr3, args.output,
        reference_hashes=not args.no_reference_hashes,
        dry_run=args.dry_run
    )
    return code


if __name__ == "__main__":
    raise SystemExit(main())
