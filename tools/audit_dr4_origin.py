"""Audit by astrometric origin of the local DR4 catalogue (ACQ02).

Reads the catalogue and the ACQ02 enrichment, writes a JSON report outside the
repository (``<DATA_DIR>/audits/dr4_origin``), and changes no data file.

    .venv/Scripts/python.exe tools/audit_dr4_origin.py

Sections: origin inventory, per-origin distributions and availability, effect on
the four profiles, contribution to the densest cells, DR3/DR4 comparison
restricted to ``all_source_astrometry``, and the pairs above one arcsecond
re-measured after propagating the positions to a common epoch.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from numpy import cos, radians, sin

from config.releases import DR3
from config.settings import DATA_DIR
from src.api.release_runtime import catalogue_path_for
from src.science.audit import cell_counts, density_summary, healpix_cell
from src.science.profiles import evaluate

DEFAULT_OUTPUT = Path(DATA_DIR) / "audits" / "dr4_origin"

CATALOGUE = Path(DATA_DIR) / "DR4" / "raw" / "gaia_dr4_full_sky_100pc.parquet"

ENRICHMENT = Path(DATA_DIR) / "DR4" / "enrichment" / "acq02" / (
    "gaia_dr4_astrometry_origin.parquet"
)

DENSITY_LEVEL = 5

PROFILES = ("raw", "standard", "strict", "custom")

COLUMNS = [
    "source_id", "ra", "dec", "parallax", "parallax_error", "pmra", "pmdec",
    "radial_velocity", "phot_g_mean_mag", "bp_rp", "ruwe",
    "astrometric_excess_noise", "visibility_periods_used",
    "ipd_frac_multi_peak", "ref_epoch", "parallax_over_error",
    "ra_dec_corr", "ra_parallax_corr", "ra_pmra_corr", "ra_pmdec_corr",
    "dec_parallax_corr", "dec_pmra_corr", "dec_pmdec_corr",
    "parallax_pmra_corr", "parallax_pmdec_corr", "pmra_pmdec_corr"
]

ORIGIN_COLUMNS = [
    "source_id", "astrometry_origin", "astrometric_params",
    "astrometric_sigma5d_max", "astrometric_gof_al"
]

DR3_COLUMNS = [
    "source_id", "ra", "dec", "parallax", "pmra", "pmdec"
]

#: DR3 refers every astrometric parameter to J2016.0. The local DR3 extract does
#: not carry the column, so the documented epoch is used and named as such.
DR3_REFERENCE_EPOCH = 2016.0

ARCSEC = 206264.806


def quantiles(values, points=(0.05, 0.16, 0.5, 0.84, 0.95)):
    """Quantiles of a numeric vector, ignoring non-finite values."""

    values = np.asarray(values, dtype=float)
    values = values[np.isfinite(values)]

    if not values.size:
        return None

    result = {
        f"p{int(round(point * 100)):02d}": float(np.quantile(values, point))
        for point in points
    }
    result["mean"] = float(values.mean())
    result["count"] = int(values.size)

    return result


def availability(values) -> float:
    """Share of published (non-null) values."""

    return round(float(np.isfinite(np.asarray(values, dtype=float)).mean()), 6)


def unit_vectors(ra, dec):

    ra = radians(np.asarray(ra, dtype=float))
    dec = radians(np.asarray(dec, dtype=float))

    return np.column_stack([
        cos(dec) * cos(ra),
        cos(dec) * sin(ra),
        sin(dec)
    ])


def separation_arcsec(first, second):
    """Angular separation of two unit vectors, in arcseconds."""

    chord = np.linalg.norm(np.asarray(first) - np.asarray(second), axis=1)

    return 2.0 * np.arcsin(np.clip(chord / 2.0, 0.0, 1.0)) * ARCSEC


def propagate(ra, dec, pmra, pmdec, from_epoch, to_epoch):
    """Move a position along its proper motion, in the tangent plane.

    Small-angle move: enough to re-measure a one-arcsecond pair, and stated as
    such in the report. No radial velocity, no perspective term.
    """

    dt = np.asarray(to_epoch, dtype=float) - np.asarray(from_epoch, dtype=float)

    cos_dec = np.cos(radians(np.asarray(dec, dtype=float)))

    with np.errstate(divide="ignore", invalid="ignore"):
        dra = np.where(
            np.abs(cos_dec) > 1e-6,
            np.asarray(pmra, dtype=float) * dt / cos_dec,
            0.0
        )

    ddec = np.asarray(pmdec, dtype=float) * dt

    moved_ra = np.asarray(ra, dtype=float) + dra / 3.6e6
    moved_dec = np.asarray(dec, dtype=float) + ddec / 3.6e6

    return moved_ra, np.clip(moved_dec, -90.0, 90.0)


def origin_statistics(frame, origin) -> dict:
    """Everything the report needs for one astrometric origin."""

    subset = frame[frame["astrometry_origin"] == origin]
    distance = 1000.0 / subset["parallax"].to_numpy(dtype=float)

    params = subset["astrometric_params"].value_counts().sort_index()

    return {
        "count": int(len(subset)),
        "share": round(float(len(subset) / len(frame)), 6),
        "g_magnitude": quantiles(subset["phot_g_mean_mag"]),
        "parallax": quantiles(subset["parallax"]),
        "parallax_error": quantiles(subset["parallax_error"]),
        "distance": quantiles(distance),
        "sigma5d_max": quantiles(subset["astrometric_sigma5d_max"]),
        "gof_al": quantiles(subset["astrometric_gof_al"]),
        "solution_types": {
            f"params_{int(key)}": int(value) for key, value in params.items()
        },
        "available": {
            "ruwe": availability(subset["ruwe"]),
            "visibility_periods": availability(
                subset["visibility_periods_used"]
            ),
            "bp_rp": availability(subset["bp_rp"]),
            "radial_velocity": availability(subset["radial_velocity"]),
            "sigma5d_max": availability(subset["astrometric_sigma5d_max"]),
            "gof_al": availability(subset["astrometric_gof_al"])
        },
        "visibility_zero": int(
            (subset["visibility_periods_used"].fillna(0) == 0).sum()
        ),
        "distance_below_100pc": round(float((distance < 100.0).mean()), 6)
    }


def profile_effect(frame, origin) -> dict:
    """Kept and excluded counts, per profile, inside one origin."""

    subset = frame[frame["astrometry_origin"] == origin]

    if subset.empty:
        return {}

    result = {}

    for name in PROFILES:

        mask = evaluate(subset, name).get("mask")

        if mask is None:
            result[name] = {"kept": None}
            continue

        result[name] = {
            "kept": int(mask.sum()),
            "kept_share": round(float(mask.mean()), 6)
        }

    return result


def cell_contribution(frame, cells, top) -> list:
    """Origin breakdown of the densest cells, and their density without SE."""

    selected = frame[frame["astrometry_origin"] != "gaia_source_environment"]
    selected_cells = healpix_cell(
        selected["source_id"].to_numpy(), DENSITY_LEVEL
    )
    selected_counts = cell_counts(selected_cells, DENSITY_LEVEL)

    total = cell_counts(cells, DENSITY_LEVEL)
    overall = density_summary(selected_counts)

    rows = []

    for cell in top:

        inside = cells == cell
        origin_counts = (
            frame.loc[inside, "astrometry_origin"].value_counts().to_dict()
        )
        without = int(selected_counts[cell])

        rows.append(
            {
                "cell": int(cell),
                "sources": int(inside.sum()),
                "origins": {str(k): int(v) for k, v in origin_counts.items()},
                "without_source_environment": without,
                "without_source_environment_ratio": round(
                    float(without / overall["median"]), 3
                ) if overall["median"] else None
            }
        )

    return rows


def top_cells(counts, number):
    """Densest cells, from the bincount array of ``cell_counts``."""

    counts = np.asarray(counts)

    order = np.argsort(-counts, kind="stable")[:number]

    return [int(cell) for cell in order if counts[cell] > 0]


def dr3_comparison(frame, dr3_path) -> dict:
    """DR3/DR4 comparison limited to the nominal AGIS astrometry."""

    nominal = frame[frame["astrometry_origin"] == "all_source_astrometry"]

    dr3 = pq.read_table(dr3_path, columns=DR3_COLUMNS).to_pandas()

    dr3["ref_epoch"] = DR3_REFERENCE_EPOCH

    common = np.intersect1d(
        nominal["source_id"].to_numpy(), dr3["source_id"].to_numpy()
    )

    indexed_nominal = nominal.set_index("source_id")
    indexed_dr3 = dr3.set_index("source_id")

    matched4 = indexed_nominal.loc[common]
    matched3 = indexed_dr3.loc[common]

    published = separation_arcsec(
        unit_vectors(matched4["ra"], matched4["dec"]),
        unit_vectors(matched3["ra"], matched3["dec"])
    )

    # Same epoch: move both positions to the DR4 reference epoch.
    moved4 = propagate(
        matched4["ra"], matched4["dec"], matched4["pmra"], matched4["pmdec"],
        matched4["ref_epoch"], matched4["ref_epoch"]
    )
    moved3 = propagate(
        matched3["ra"], matched3["dec"], matched3["pmra"], matched3["pmdec"],
        matched3["ref_epoch"], matched4["ref_epoch"]
    )

    common_epoch = separation_arcsec(
        unit_vectors(*moved4), unit_vectors(*moved3)
    )

    above = published > 1.0
    resolved = int((common_epoch[above] <= 1.0).sum())

    only_dr4 = int(
        len(nominal) - np.isin(nominal["source_id"].to_numpy(), common).sum()
    )
    absent_dr4 = int(
        len(dr3) - np.isin(dr3["source_id"].to_numpy(), common).sum()
    )

    return {
        "nominal_rows": int(len(nominal)),
        "dr3_rows": int(len(dr3)),
        "common": int(len(common)),
        "dr4_only": only_dr4,
        "dr3_absent_from_dr4": absent_dr4,
        "separation_arcsec": quantiles(published),
        "separation_same_epoch_arcsec": quantiles(common_epoch),
        "above_1_arcsec": int(above.sum()),
        "above_1_arcsec_explained_by_epoch": resolved,
        "above_1_arcsec_still_open": int(above.sum() - resolved),
        "worst": [
            {
                "source_id": str(int(identifier)),
                "published_arcsec": round(float(published[index]), 4),
                "same_epoch_arcsec": round(float(common_epoch[index]), 4),
                "pm_total_mas": round(
                    float(
                        np.hypot(
                            matched3["pmra"].to_numpy()[index],
                            matched3["pmdec"].to_numpy()[index]
                        )
                    ), 2
                )
            }
            for index, identifier in enumerate(common)
            if published[index] > 1.0
        ][:20]
    }


def run(args) -> int:

    enrichment = Path(args.enrichment)

    if not enrichment.is_file():
        print(f"Enrichissement introuvable : {enrichment}")
        print("Lancer d'abord tools/enrich_dr4.py")
        return 2

    catalogue = Path(args.catalogue)

    frame = pq.read_table(catalogue, columns=COLUMNS).to_pandas()
    extra = pq.read_table(enrichment, columns=ORIGIN_COLUMNS).to_pandas()

    frame = frame.merge(extra, on="source_id", how="left", validate="one_to_one")

    if frame["astrometry_origin"].isna().any():
        missing = int(frame["astrometry_origin"].isna().sum())
        print(f"Jointure incomplete : {missing} source(s) sans origine")
        return 1

    cells = healpix_cell(frame["source_id"].to_numpy(), DENSITY_LEVEL)
    counts = cell_counts(cells, DENSITY_LEVEL)

    report = {
        "acquisition": "ACQ02",
        "catalogue": str(catalogue),
        "enrichment": str(enrichment),
        "rows": int(len(frame)),
        "level": DENSITY_LEVEL,
        "origins": {},
        "profiles_by_origin": {},
        "density": {
            "global": density_summary(counts)
        },
        "cells": cell_contribution(frame, cells, top_cells(counts, 30)),
        "comparison": dr3_comparison(frame, catalogue_path_for(DR3))
    }

    for origin in sorted(frame["astrometry_origin"].unique()):

        report["origins"][origin] = origin_statistics(frame, origin)
        report["profiles_by_origin"][origin] = profile_effect(frame, origin)

    # Contribution of each origin to the raw profile's total count per profile.
    report["profiles_total"] = {}

    for name in PROFILES:

        mask = evaluate(frame, name).get("mask")

        report["profiles_total"][name] = (
            int(mask.sum()) if mask is not None else None
        )

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    path = output / "report.json"
    path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8"
    )

    print(f"Rapport : {path}")
    print()
    print(f"{'origine':32s} {'sources':>10s} {'part':>7s} {'G p50':>6s} "
          f"{'RUWE':>6s} {'vpu=0':>8s} {'bp_rp':>6s} {'rv':>6s}")

    for origin, entry in report["origins"].items():
        print(
            f"{origin:32s} {entry['count']:10d} "
            f"{entry['share'] * 100:6.2f}% "
            f"{entry['g_magnitude']['p50']:6.2f} "
            f"{entry['available']['ruwe'] * 100:5.1f}% "
            f"{entry['visibility_zero']:8d} "
            f"{entry['available']['bp_rp'] * 100:5.1f}% "
            f"{entry['available']['radial_velocity'] * 100:5.1f}%"
        )

    return 0


def main(argv=None):

    parser = argparse.ArgumentParser(
        description="Audit du catalogue DR4 par origine astrometrique"
    )

    parser.add_argument("--catalogue", default=str(CATALOGUE))
    parser.add_argument("--enrichment", default=str(ENRICHMENT))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))

    return run(parser.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
