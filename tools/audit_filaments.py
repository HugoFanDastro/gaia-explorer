"""Dense cells against control fields, by astrometric origin (DR4-06).

The question is not "is this cell dense" but "is this density a structure". The
tool therefore compares the densest level-5 cells with control cells matched in
galactic latitude and median magnitude, separates the AGIS and Source
Environment populations, and measures angular density, volume density, the
distance and quality distributions, the shape of each cloud, and how much the
ranking depends on the selection criteria.

    .venv/Scripts/python.exe tools/audit_filaments.py

Writes ``<DATA_DIR>/audits/dr4_filaments/report.json``. No data file is
modified, and no parallax or uncertainty is corrected.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from astropy import units as u

from config.settings import DATA_DIR
from src.science.audit import cell_counts, density_summary, elongation, healpix_cell
from src.science.profiles import evaluate
from tools.audit_dr4_anomalies import galactic, positions_pc, stats

DEFAULT_OUTPUT = Path(DATA_DIR) / "audits" / "dr4_filaments"

CATALOGUE = Path(DATA_DIR) / "DR4" / "raw" / "gaia_dr4_full_sky_100pc.parquet"

ENRICHMENT = Path(DATA_DIR) / "DR4" / "enrichment" / "acq02" / (
    "gaia_dr4_astrometry_origin.parquet"
)

COLUMNS = [
    "source_id", "ra", "dec", "parallax", "parallax_error", "pmra", "pmdec",
    "radial_velocity", "phot_g_mean_mag", "bp_rp", "ruwe",
    "astrometric_excess_noise", "visibility_periods_used",
    "ipd_frac_multi_peak", "ref_epoch", "parallax_over_error",
    "astrometric_n_good_obs_al", "astrometric_chi2_al",
    "ra_dec_corr", "ra_parallax_corr", "ra_pmra_corr", "ra_pmdec_corr",
    "dec_parallax_corr", "dec_pmra_corr", "dec_pmdec_corr",
    "parallax_pmra_corr", "parallax_pmdec_corr", "pmra_pmdec_corr"
]

ORIGIN_COLUMNS = [
    "source_id", "astrometry_origin", "astrometric_params",
    "astrometric_sigma5d_max", "astrometric_gof_al"
]

LEVEL = 5

#: Number of dense cells studied, and of control cells matched to them.
TOP = 30

#: A control cell must be an ordinary field: between these counts.
CONTROL_MIN = 1
CONTROL_MAX = 500

#: Distance shells used for the volume density, in parsecs.
SHELLS = ((20.0, 50.0), (50.0, 100.0))

#: Selections whose densest cells are compared.
SELECTIONS = ("all", "agis", "source_environment", "standard", "strict")

AGIS = "all_source_astrometry"
ENVIRONMENT = "gaia_source_environment"


def cell_area_deg2(level=LEVEL) -> float:
    """Solid angle of one HEALPix cell, in square degrees."""

    return float(4.0 * np.pi / (12 * 4 ** level) * (180.0 / np.pi) ** 2)


def shell_density(distances, area_deg2, low, high) -> dict:
    """Sources per cubic parsec inside one distance shell of one cell."""

    distances = np.asarray(distances, dtype=float)
    distances = distances[np.isfinite(distances)]

    inside = distances[(distances >= low) & (distances < high)]

    solid_angle = area_deg2 * (np.pi / 180.0) ** 2

    volume = solid_angle / 3.0 * (high ** 3 - low ** 3)

    return {
        "shell_pc": [low, high],
        "sources": int(inside.size),
        "volume_pc3": round(float(volume), 3),
        "density_per_pc3": round(float(inside.size / volume), 6)
    }


def describe(subset, area_deg2) -> dict:
    """Everything measured on one population of one cell."""

    if subset.empty:
        return {"sources": 0}

    distance = 1000.0 / subset["parallax"].to_numpy(dtype=float)
    parallax = subset["parallax"].to_numpy(dtype=float)
    error = subset["parallax_error"].to_numpy(dtype=float)

    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = parallax / error

    finite = np.isfinite(distance) & (parallax > 0)

    params = subset["astrometric_params"].value_counts().sort_index()

    return {
        "sources": int(len(subset)),
        "angular_density_per_deg2": round(len(subset) / area_deg2, 3),
        "g_magnitude": stats(subset["phot_g_mean_mag"]),
        "bp_rp": stats(subset["bp_rp"]),
        "parallax": stats(parallax),
        "parallax_error": stats(error),
        "parallax_over_error": stats(ratio),
        "distance": stats(distance[finite]),
        "distance_negative_parallax": int((parallax <= 0).sum()),
        "parallax_over_error_below_5": round(
            float(np.nanmean(ratio < 5.0)), 6
        ),
        "parallax_over_error_below_10": round(
            float(np.nanmean(ratio < 10.0)), 6
        ),
        "ruwe": stats(subset["ruwe"]),
        "ruwe_published": round(float(subset["ruwe"].notna().mean()), 6),
        "visibility_periods": stats(subset["visibility_periods_used"]),
        "visibility_below_10": round(
            float((subset["visibility_periods_used"].fillna(0) < 10).mean()), 6
        ),
        "sigma5d_max": stats(subset["astrometric_sigma5d_max"]),
        "gof_al": stats(subset["astrometric_gof_al"]),
        "excess_noise": stats(subset["astrometric_excess_noise"]),
        "ipd_frac_multi_peak": stats(subset["ipd_frac_multi_peak"]),
        "proper_motion_total": stats(
            np.hypot(subset["pmra"], subset["pmdec"])
        ),
        "pmra_dispersion": round(float(np.nanstd(subset["pmra"])), 3),
        "pmdec_dispersion": round(float(np.nanstd(subset["pmdec"])), 3),
        "solution_types": {
            f"params_{int(key)}": int(value) for key, value in params.items()
        },
        "shells": [
            shell_density(distance[finite], area_deg2, low, high)
            for low, high in SHELLS
        ]
    }


def shape(subset) -> dict:
    """Radial against transverse extent, and the orientation on the sky."""

    if len(subset) < 3:
        return {}

    points = positions_pc(subset)

    if not np.isfinite(points).all():
        return {}

    result = elongation(points)

    l, b = galactic(subset["ra"], subset["dec"])

    # Tangent plane around the centre of the cell: a raw longitude would wrap
    # at l = 0 and turn a compact field into a 180-degree segment.
    delta_l = (l - np.median(l) + 180.0) % 360.0 - 180.0

    x = np.radians(delta_l) * np.cos(np.radians(np.median(b)))
    y = np.radians(b - np.median(b))

    covariance = np.cov(np.vstack([x, y]))

    eigenvalues, eigenvectors = np.linalg.eigh(covariance)

    major = eigenvectors[:, -1]

    angle = float(np.degrees(np.arctan2(major[1], major[0])) % 180.0)

    result.update({
        "position_angle_deg": round(angle, 2),
        "axis_ratio": round(
            float(np.sqrt(max(eigenvalues[-1], 0.0))
                  / max(np.sqrt(max(eigenvalues[0], 1e-12)), 1e-12)), 3
        ),
        "extent_deg": round(
            float(np.sqrt(max(eigenvalues[-1], 0.0)) * 180.0 / np.pi), 4
        ),
        "l_median": round(float(np.median(l)), 3),
        "b_median": round(float(np.median(b)), 3)
    })

    return result


def control_cells(frame, cells, counts, dense) -> list:
    """Ordinary cells matched in galactic latitude and median magnitude."""

    l, b = galactic(frame["ra"], frame["dec"])

    table = pd.DataFrame({
        "cell": cells,
        "b": b,
        "g": frame["phot_g_mean_mag"].to_numpy(dtype=float)
    })

    grouped = table.groupby("cell").agg(
        b_median=("b", "median"), g_median=("g", "median")
    )

    grouped["count"] = counts[grouped.index.to_numpy()]

    pool = grouped[
        (grouped["count"] >= CONTROL_MIN)
        & (grouped["count"] <= CONTROL_MAX)
        & (~grouped.index.isin(dense))
    ]

    chosen = []

    for cell in dense:

        target = grouped.loc[cell]

        distance = (
            (pool["b_median"] - target["b_median"]).abs()
            + (pool["g_median"] - target["g_median"]).abs() / 0.5
        )

        candidate = distance.idxmin()

        chosen.append({
            "dense": int(cell),
            "control": int(candidate),
            "delta_b_deg": round(
                float(pool.loc[candidate, "b_median"] - target["b_median"]), 3
            ),
            "delta_g_mag": round(
                float(pool.loc[candidate, "g_median"] - target["g_median"]), 3
            ),
            "control_count": int(pool.loc[candidate, "count"])
        })

    return chosen


def ranking(frame, cells, mask, number=TOP) -> list:
    """Densest cells of one selection."""

    selected = cells[mask]

    counts = cell_counts(selected, LEVEL)

    order = np.argsort(-counts, kind="stable")

    return [int(cell) for cell in order[:number] if counts[cell] > 0]


def run(args) -> int:

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    frame = pq.read_table(args.catalogue, columns=COLUMNS).to_pandas()

    origin = pq.read_table(args.enrichment, columns=ORIGIN_COLUMNS).to_pandas()

    frame = frame.merge(origin, on="source_id", how="left", validate="one_to_one")

    if frame["astrometry_origin"].isna().any():
        raise SystemExit("the enrichment does not cover the catalogue")

    area = cell_area_deg2()

    cells = healpix_cell(frame["source_id"].to_numpy(), LEVEL)
    counts = cell_counts(cells, LEVEL)

    overall = density_summary(counts)

    dense = ranking(frame, cells, np.ones(len(frame), dtype=bool))

    controls = control_cells(frame, cells, counts, dense)

    print(f"rows {len(frame)}, cells {len(counts)}, area {area:.4f} deg2")
    print(f"median {overall['median']}, max {overall['max']}, "
          f"contrast {overall['contrast']:.1f}")
    print()

    agis = frame["astrometry_origin"] == AGIS
    environment = frame["astrometry_origin"] == ENVIRONMENT

    standard = evaluate(frame, "standard").get("mask")
    strict = evaluate(frame, "strict").get("mask")

    selections = {
        "all": np.ones(len(frame), dtype=bool),
        "agis": agis.to_numpy(),
        "source_environment": environment.to_numpy(),
        "standard": np.asarray(standard) if standard is not None else None,
        "strict": np.asarray(strict) if strict is not None else None
    }

    rankings = {}
    selection_counts = {}

    for name, mask in selections.items():

        if mask is None:
            rankings[name] = None
            continue

        rankings[name] = ranking(frame, cells, mask)
        selection_counts[name] = cell_counts(cells[mask], LEVEL)

    reference = set(rankings["all"])

    sensitivity = {
        name: (
            {
                "top": len(cells_set),
                "shared_with_all": len(cells_set & reference),
                "jaccard": round(
                    len(cells_set & reference) / len(cells_set | reference), 4
                ),
                "densest_cell": cells_set and rankings[name][0],
                "densest_count": int(selection_counts[name][rankings[name][0]])
                if rankings[name] else None,
                "kept": int(np.asarray(selections[name]).sum()),
                "median_cell": float(
                    np.median(selection_counts[name][selection_counts[name] > 0])
                )
            }
            if cells_set else None
        )
        for name, cells_set in (
            (name, set(value) if value else set())
            for name, value in rankings.items()
        )
    }

    cells_report = []

    for entry in controls:

        for role in ("dense", "control"):

            cell = entry[role]

            inside = cells == cell

            subset = frame.loc[inside]

            block = {
                "role": role,
                "cell": int(cell),
                "pair": entry["dense"] if role == "control" else None,
                "count": int(inside.sum()),
                "all": describe(subset, area),
                "agis": describe(subset[subset["astrometry_origin"] == AGIS], area),
                "source_environment": describe(
                    subset[subset["astrometry_origin"] == ENVIRONMENT], area
                ),
                "shape": shape(subset),
                "shape_agis": shape(
                    subset[subset["astrometry_origin"] == AGIS]
                ),
                "kept_by_selection": {
                    name: int(np.asarray(selections[name])[inside].sum())
                    for name in SELECTIONS
                    if selections[name] is not None
                }
            }

            cells_report.append(block)

        print(
            f"cell {entry['dense']:5d} ({entry['control_count']:4d} in control "
            f"{entry['control']:5d}, db {entry['delta_b_deg']:+.2f}, "
            f"dG {entry['delta_g_mag']:+.2f})"
        )

    # Population totals, for the same two populations, over the whole catalogue.
    totals = {
        "all": describe(frame, 41252.96),
        "agis": describe(frame[agis], 41252.96),
        "source_environment": describe(frame[environment], 41252.96)
    }

    report = {
        "level": LEVEL,
        "cell_area_deg2": round(area, 6),
        "rows": int(len(frame)),
        "density": overall,
        "top": TOP,
        "control_rule": {
            "count_between": [CONTROL_MIN, CONTROL_MAX],
            "matched_on": "galactic latitude and median G"
        },
        "rankings": rankings,
        "sensitivity": sensitivity,
        "totals": totals,
        "cells": cells_report
    }

    (output / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    print()
    print("== sensitivity ==")

    for name, value in sensitivity.items():
        print(name, value)

    print()
    print(f"Rapport : {output / 'report.json'}")

    return 0


def main(argv=None) -> int:

    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument("--catalogue", default=str(CATALOGUE))
    parser.add_argument("--enrichment", default=str(ENRICHMENT))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))

    return run(parser.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
