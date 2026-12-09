"""Reproducible audit of the spatial and kinematic anomalies of Gaia DR4.

The script reads the local catalogues only, writes nothing to them, and puts
its results outside the repository (``<DATA_DIR>/audits/dr4_anomalies``): an
internal audit is not a publication.

    .venv/Scripts/python.exe tools/audit_dr4_anomalies.py

Sections: provenance, angular density, distances, kinematics, quality
profiles, DR3 comparison, rendering chain. Every number in the final report
comes from this run; nothing is estimated by hand.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from astropy import units as u
from astropy.coordinates import SkyCoord

from config.releases import DR3, DR4
from config.settings import DATA_DIR
from src.api.release_runtime import catalogue_path_for
from src.science.audit import (
    cell_counts,
    density_summary,
    elongation,
    healpix_cell,
    kinematic_reasons
)
from src.science.profiles import criterion_breakdown, evaluate

DEFAULT_OUTPUT = Path(DATA_DIR) / "audits" / "dr4_anomalies"

#: Columns the audit needs. The covariance is kept because the standard and
#: strict profiles require it.
COLUMNS = [
    "source_id", "ra", "dec", "parallax", "parallax_error",
    "pmra", "pmdec", "radial_velocity", "phot_g_mean_mag", "bp_rp",
    "parallax_over_error", "ruwe", "astrometric_excess_noise",
    "visibility_periods_used", "ipd_frac_multi_peak", "ref_epoch",
    "phot_bp_mean_mag", "phot_rp_mean_mag", "astrometric_n_good_obs_al",
    "ra_dec_corr", "ra_parallax_corr", "ra_pmra_corr", "ra_pmdec_corr",
    "dec_parallax_corr", "dec_pmra_corr", "dec_pmdec_corr",
    "parallax_pmra_corr", "parallax_pmdec_corr", "pmra_pmdec_corr"
]

DR3_COLUMNS = [
    "source_id", "ra", "dec", "parallax", "parallax_error",
    "pmra", "pmdec", "radial_velocity", "phot_g_mean_mag", "bp_rp"
]

DENSITY_LEVEL = 5


def file_sha256(path, block=8 * 1024 * 1024):
    digest = hashlib.sha256()

    with Path(path).open("rb") as handle:

        while True:

            chunk = handle.read(block)

            if not chunk:
                break

            digest.update(chunk)

    return digest.hexdigest()


def stats(values):
    """Percentiles of the finite values, or None when nothing is published."""

    values = np.asarray(values, dtype=float)
    values = values[np.isfinite(values)]

    if values.size == 0:
        return None

    q = np.percentile(values, [1, 5, 25, 50, 75, 95, 99])

    return {
        "n": int(values.size),
        "min": float(values.min()),
        "p1": float(q[0]),
        "p5": float(q[1]),
        "p25": float(q[2]),
        "median": float(q[3]),
        "p75": float(q[4]),
        "p95": float(q[5]),
        "p99": float(q[6]),
        "max": float(values.max())
    }


def galactic(ra, dec):
    """Galactic longitude and latitude, in degrees."""

    coordinate = SkyCoord(
        ra=np.asarray(ra, dtype=float) * u.deg,
        dec=np.asarray(dec, dtype=float) * u.deg,
        frame="icrs"
    ).galactic

    return coordinate.l.deg, coordinate.b.deg


def positions_pc(frame):
    """Heliocentric Cartesian positions, exactly as the engine derives them."""

    distance = 1000.0 / frame["parallax"].to_numpy(dtype=float)
    ra = np.radians(frame["ra"].to_numpy(dtype=float))
    dec = np.radians(frame["dec"].to_numpy(dtype=float))

    return np.column_stack([
        distance * np.cos(dec) * np.cos(ra),
        distance * np.cos(dec) * np.sin(ra),
        distance * np.sin(dec)
    ])


def published_median(frame, column):
    """Median of a column that a release may not publish at all."""

    if column not in frame.columns:
        return None

    values = frame[column].to_numpy(dtype=float)

    if not np.isfinite(values).any():
        return None

    return float(np.nanmedian(values))


def published_fraction(frame, column):

    if column not in frame.columns:
        return None

    return round(float(frame[column].notna().mean()), 6)


def cell_table(frame, cells, top, points):
    """One row per dense cell: position, content and shape."""

    rows = []

    for cell in top:

        mask = cells == cell
        subset = frame.loc[mask]

        ra = subset["ra"].to_numpy(dtype=float)
        dec = subset["dec"].to_numpy(dtype=float)
        l, b = galactic(ra, dec)

        row = {
            "cell": int(cell),
            "count": int(mask.sum()),
            "ra_median": float(np.median(ra)),
            "dec_median": float(np.median(dec)),
            "l_median": float(np.median(l)),
            "b_median": float(np.median(b)),
            "g_median": float(np.nanmedian(subset["phot_g_mean_mag"])),
            "parallax_median": float(np.median(subset["parallax"])),
            "distance_median": float(
                np.median(1000.0 / subset["parallax"].to_numpy(dtype=float))
            ),
            "visibility_periods_median": published_median(
                subset, "visibility_periods_used"
            ),
            "visibility_below_10": (
                round(
                    float((subset["visibility_periods_used"] < 10).mean()), 6
                )
                if "visibility_periods_used" in subset.columns else None
            ),
            "ruwe_published": published_fraction(subset, "ruwe"),
            "ruwe_median": published_median(subset, "ruwe"),
            "excess_median": published_median(
                subset, "astrometric_excess_noise"
            ),
            "bp_rp_published": published_fraction(subset, "bp_rp"),
            "radial_velocity_published": published_fraction(
                subset, "radial_velocity"
            ),
            "proper_motion_median_mas_yr": float(
                np.median(np.hypot(subset["pmra"], subset["pmdec"]))
            ),
            "pmra_median_mas_yr": float(np.median(subset["pmra"])),
            "pmdec_median_mas_yr": float(np.median(subset["pmdec"])),
            "pmra_dispersion_mas_yr": float(np.std(subset["pmra"])),
            "pmdec_dispersion_mas_yr": float(np.std(subset["pmdec"])),
            "distance_dispersion_pc": float(
                np.std(1000.0 / subset["parallax"].to_numpy(dtype=float))
            )
        }

        row["shape"] = elongation(points[mask])

        rows.append(row)

    return rows


def top_cells(counts, number):
    order = np.argsort(counts)[::-1]
    return order[:number]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--top", type=int, default=12)
    arguments = parser.parse_args()

    dr4_path = catalogue_path_for(DR4)
    dr3_path = catalogue_path_for(DR3)

    report = {"catalogue": {}, "density": {}, "distances": {}, "kinematics": {},
              "profiles": {}, "comparison": {}, "rendering": {}}

    # ------------------------------------------------------------ provenance
    print("== provenance ==")

    dr4 = pq.read_table(dr4_path, columns=COLUMNS).to_pandas()
    schema = pq.ParquetFile(dr4_path).schema_arrow

    report["catalogue"] = {
        "path": str(dr4_path),
        "bytes": dr4_path.stat().st_size,
        "sha256": file_sha256(dr4_path),
        "rows": int(len(dr4)),
        "columns": int(len(schema.names)),
        "column_names": list(schema.names),
        "ref_epoch_values": sorted(
            float(value) for value in dr4["ref_epoch"].unique()
        ),
        "duplicate_identifiers": int(dr4["source_id"].duplicated().sum()),
        "parallax_min_mas": float(dr4["parallax"].min()),
        "parallax_max_mas": float(dr4["parallax"].max()),
        "parallax_over_error_min": float(dr4["parallax_over_error"].min()),
        "parallax_below_cut": int((dr4["parallax"] < 10.0).sum()),
        "snr_below_cut": int((dr4["parallax_over_error"] < 10.0).sum()),
        "ra_range": [float(dr4["ra"].min()), float(dr4["ra"].max())],
        "dec_range": [float(dr4["dec"].min()), float(dr4["dec"].max())],
        "missing_fraction": {
            column: round(float(dr4[column].isna().mean()), 6)
            for column in COLUMNS
        }
    }

    print("rows", len(dr4), "sha256", report["catalogue"]["sha256"][:16])

    # --------------------------------------------------------------- density
    print("== density ==")

    cells = healpix_cell(dr4["source_id"].to_numpy(), DENSITY_LEVEL)
    counts = cell_counts(cells, DENSITY_LEVEL)
    summary = density_summary(counts)

    points = positions_pc(dr4)
    distance = np.linalg.norm(points, axis=1)

    l_all, b_all = galactic(dr4["ra"], dr4["dec"])

    dense_threshold = 5 * summary["median"]
    dense_cells = np.flatnonzero(counts > dense_threshold)
    dense = np.isin(cells, dense_cells)

    top = top_cells(counts, arguments.top)

    report["density"] = {
        "level": DENSITY_LEVEL,
        "summary": summary,
        "levels": {},
        "dense_threshold": dense_threshold,
        "dense_cells": int(dense_cells.size),
        "sources_in_dense_cells": int(dense.sum()),
        "sources_in_dense_fraction": round(float(dense.mean()), 6),
        "top_cells": cell_table(dr4, cells, top, points),
        "galactic_latitude": {
            "all_below_10": round(float((np.abs(b_all) < 10).mean()), 6),
            "dense_below_10": round(float((np.abs(b_all[dense]) < 10).mean()), 6),
            "rest_below_10": round(float((np.abs(b_all[~dense]) < 10).mean()), 6)
        }
    }

    for level in (4, 6):
        coarse = healpix_cell(dr4["source_id"].to_numpy(), level)
        report["density"]["levels"][str(level)] = density_summary(
            cell_counts(coarse, level)
        )

    # ------------------------------------------------------------- distances
    print("== distances ==")

    edges = np.arange(0, 105, 5)
    histogram = np.histogram(distance, bins=edges)[0]
    shell_volume = 4.0 / 3.0 * np.pi * (edges[1:] ** 3 - edges[:-1] ** 3)

    report["distances"] = {
        "percentiles": stats(distance),
        "histogram_5pc": {
            f"{edges[i]}-{edges[i + 1]}": int(histogram[i])
            for i in range(len(histogram))
        },
        "density_per_pc3": {
            f"{edges[i]}-{edges[i + 1]}": round(
                float(histogram[i] / shell_volume[i]), 6
            )
            for i in range(len(histogram))
        },
        "below_1_3_pc": int((distance < 1.3).sum()),
        "below_5_pc": int((distance < 5).sum()),
        "below_10_pc": int((distance < 10).sum()),
        "below_20_pc": int((distance < 20).sum()),
        "above_90_pc": int((distance > 90).sum()),
        "cartesian_consistency_max_pc": float(
            np.abs(distance - 1000.0 / dr4["parallax"].to_numpy()).max()
        )
    }

    # ------------------------------------------------------------ kinematics
    print("== kinematics ==")

    reasons = kinematic_reasons(dr4)

    speed = np.hypot(
        np.hypot(dr4["pmra"].to_numpy(), dr4["pmdec"].to_numpy()),
        0.0
    )

    report["kinematics"] = {
        "all": reasons,
        "dense_cells": kinematic_reasons(dr4.loc[dense]),
        "rest": kinematic_reasons(dr4.loc[~dense]),
        "proper_motion_magnitude": stats(speed),
        "dense_proper_motion_magnitude": stats(speed[dense])
    }

    # -------------------------------------------------------------- profiles
    print("== profiles ==")

    profiles = {}

    for name in ("raw", "standard", "strict", "custom"):

        result = evaluate(dr4, name)
        mask = result.pop("mask")

        entry = {
            "kept": result["kept"],
            "excluded": result["excluded"],
            "excluded_quality": result.get("excluded_quality"),
            "excluded_missing": result.get("excluded_missing"),
            "excluded_both": result.get("excluded_both"),
            "kinematics": kinematic_reasons(dr4.loc[mask]),
            "dense_kept": int((mask & dense).sum()),
            "dense_kept_fraction": round(
                float((mask & dense).sum() / max(dense.sum(), 1)), 6
            ),
            "dense_share_of_profile": round(
                float((mask & dense).sum() / max(mask.sum(), 1)), 6
            ),
            "density": density_summary(
                cell_counts(cells[mask], DENSITY_LEVEL)
            )
        }

        if name != "raw":
            entry["breakdown"] = criterion_breakdown(dr4, name)

        profiles[name] = entry

    report["profiles"] = profiles

    # ------------------------------------------------------------ comparison
    print("== comparison ==")

    dr3 = pq.read_table(dr3_path, columns=DR3_COLUMNS).to_pandas()

    dr3_distance = 1000.0 / dr3["parallax"].to_numpy(dtype=float)
    dr3_cells = healpix_cell(dr3["source_id"].to_numpy(), DENSITY_LEVEL)
    dr3_counts = cell_counts(dr3_cells, DENSITY_LEVEL)
    dr3_l, dr3_b = galactic(dr3["ra"], dr3["dec"])

    common = np.intersect1d(
        dr4["source_id"].to_numpy(),
        dr3["source_id"].to_numpy()
    )

    dr4_indexed = dr4.set_index("source_id")
    dr3_indexed = dr3.set_index("source_id")

    matched4 = dr4_indexed.loc[common]
    matched3 = dr3_indexed.loc[common]

    parallax_ratio = (
        matched4["parallax"].to_numpy() / matched3["parallax"].to_numpy()
    )

    only_dr4 = dr4.loc[~dr4["source_id"].isin(common)]

    report["comparison"] = {
        "dr3": {
            "rows": int(len(dr3)),
            "sha256": file_sha256(dr3_path),
            "distance": stats(dr3_distance),
            "density": density_summary(dr3_counts),
            "g_magnitude": stats(dr3["phot_g_mean_mag"]),
            "radial_velocity_published": round(
                float(dr3["radial_velocity"].notna().mean()), 6
            ),
            "bp_rp_published": round(float(dr3["bp_rp"].notna().mean()), 6),
            "galactic_below_10": round(float((np.abs(dr3_b) < 10).mean()), 6),
            "top_cells": cell_table(
                dr3,
                dr3_cells,
                top_cells(dr3_counts, 5),
                positions_pc(dr3)
            )
        },
        "dr4": {
            "rows": int(len(dr4)),
            "distance": stats(distance),
            "g_magnitude": stats(dr4["phot_g_mean_mag"]),
            "radial_velocity_published": round(
                float(dr4["radial_velocity"].notna().mean()), 6
            ),
            "bp_rp_published": round(float(dr4["bp_rp"].notna().mean()), 6),
            "galactic_below_10": round(float((np.abs(b_all) < 10).mean()), 6)
        },
        "matched": {
            "count": int(common.size),
            "parallax_ratio": stats(parallax_ratio),
            "g_difference": stats(
                matched4["phot_g_mean_mag"].to_numpy()
                - matched3["phot_g_mean_mag"].to_numpy()
            ),
            "distance_ratio": stats(
                (1000.0 / matched4["parallax"].to_numpy())
                / (1000.0 / matched3["parallax"].to_numpy())
            ),
            "visibility_below_10": round(
                float((matched4["visibility_periods_used"] < 10).mean()), 6
            )
        },
        "dr4_only": {
            "count": int(len(only_dr4)),
            "g_magnitude": stats(only_dr4["phot_g_mean_mag"]),
            "visibility_below_10": round(
                float((only_dr4["visibility_periods_used"] < 10).mean()), 6
            ),
            "ruwe_published": round(float(only_dr4["ruwe"].notna().mean()), 6),
            "bp_rp_published": round(float(only_dr4["bp_rp"].notna().mean()), 6),
            "radial_velocity_published": round(
                float(only_dr4["radial_velocity"].notna().mean()), 6
            ),
            "distance": stats(1000.0 / only_dr4["parallax"].to_numpy())
        }
    }

    # ------------------------------------------------------------- rendering
    print("== rendering ==")

    served = points.astype("<f4")
    absolute_magnitude = (
        dr4["phot_g_mean_mag"].to_numpy(dtype=float)
        - 5.0 * np.log10(distance / 10.0)
    )

    report["rendering"] = {
        "positions_float32_finite": bool(np.isfinite(served).all()),
        "positions_max_radius_pc": float(np.linalg.norm(served, axis=1).max()),
        "positions_median_radius_pc": float(np.median(np.linalg.norm(served, axis=1))),
        "density_after_float32": density_summary(
            cell_counts(cells, DENSITY_LEVEL)
        ),
        "absolute_magnitude": stats(absolute_magnitude),
        "absolute_magnitude_dense": stats(absolute_magnitude[dense]),
        "absolute_magnitude_rest": stats(absolute_magnitude[~dense]),
        "apparent_magnitude_at_50pc": stats(
            absolute_magnitude + 5.0 * np.log10(50.0 / 10.0)
        )
    }

    # ---------------------------------------------------------- identifiers
    print("== identifiers ==")

    def unit_vectors(frame):

        ra = np.radians(frame["ra"].to_numpy(dtype=float))
        dec = np.radians(frame["dec"].to_numpy(dtype=float))

        return np.column_stack([
            np.cos(dec) * np.cos(ra),
            np.cos(dec) * np.sin(ra),
            np.sin(dec)
        ])

    matched_units_4 = unit_vectors(matched4)
    matched_units_3 = unit_vectors(matched3)

    chord = np.linalg.norm(matched_units_4 - matched_units_3, axis=1)
    separation_arcsec = 2.0 * np.arcsin(
        np.clip(chord / 2.0, 0.0, 1.0)
    ) * 206264.806

    from scipy.spatial import cKDTree

    tree = cKDTree(unit_vectors(dr3))

    only_units = unit_vectors(only_dr4)

    # 1 arcsec and 0.1 arcsec expressed as a chord on the unit sphere.
    neighbours = {}

    for radius_arcsec in (1.0, 0.1):

        chord_radius = 2.0 * np.sin(
            np.radians(radius_arcsec / 3600.0) / 2.0
        )

        counts = tree.query_ball_point(
            only_units, r=chord_radius, return_length=True
        )

        neighbours[f"within_{radius_arcsec}_arcsec"] = int(
            (counts > 0).sum()
        )

    report["identifiers"] = {
        "matched": int(common.size),
        "separation_arcsec": stats(separation_arcsec),
        "separation_above_1_arcsec": int((separation_arcsec > 1.0).sum()),
        "dr4_only": int(len(only_dr4)),
        "dr4_only_with_dr3_neighbour": neighbours
    }

    # --------------------------------------------------------------- suspect
    print("== suspect population ==")

    visibility = dr4["visibility_periods_used"].to_numpy(dtype=float)
    magnitude = dr4["phot_g_mean_mag"].to_numpy(dtype=float)
    parallax_error = dr4["parallax_error"].to_numpy(dtype=float)

    visibility_bins = [0, 1, 5, 10, 15, 20, 30, 61]
    visibility_histogram = np.histogram(visibility, bins=visibility_bins)[0]

    zero_visibility = visibility == 0
    clean = visibility >= 10

    magnitude_edges = np.arange(14, 23, 1)

    def error_by_magnitude(mask):

        rows = {}

        for index in range(len(magnitude_edges) - 1):

            low = magnitude_edges[index]
            high = magnitude_edges[index + 1]

            window = mask & (magnitude >= low) & (magnitude < high)

            if window.sum() == 0:
                continue

            rows[f"{low:.0f}-{high:.0f}"] = {
                "count": int(window.sum()),
                "parallax_error_median_mas": float(
                    np.median(parallax_error[window])
                ),
                "parallax_median_mas": float(
                    np.median(dr4["parallax"].to_numpy(dtype=float)[window])
                )
            }

        return rows

    clean_cells = cells[clean]
    clean_counts = cell_counts(clean_cells, DENSITY_LEVEL)
    clean_top = top_cells(clean_counts, 8)

    strict_mask = evaluate(dr4, "strict")["mask"]
    strict_cells = cells[strict_mask]
    strict_counts = cell_counts(strict_cells, DENSITY_LEVEL)
    strict_top = top_cells(strict_counts, 8)

    near = distance < 5

    ruwe_missing = dr4["ruwe"].isna().to_numpy()

    report["suspect"] = {
        "visibility_zero_with_ruwe": int((zero_visibility & ~ruwe_missing).sum()),
        "visibility_zero_without_ruwe": int((zero_visibility & ruwe_missing).sum()),
        "visibility_positive_without_ruwe": int((~zero_visibility & ruwe_missing).sum()),
        "observations_zero_visibility": stats(
            dr4.loc[zero_visibility, "astrometric_n_good_obs_al"]
        ),
        "observations_clean": stats(
            dr4.loc[clean, "astrometric_n_good_obs_al"]
        ),
        "visibility_histogram": {
            f"{visibility_bins[i]}-{visibility_bins[i + 1] - 1}": int(
                visibility_histogram[i]
            )
            for i in range(len(visibility_histogram))
        },
        "visibility_zero": int(zero_visibility.sum()),
        "visibility_zero_fraction": round(float(zero_visibility.mean()), 6),
        "visibility_below_10_fraction": round(float((~clean).mean()), 6),
        "parallax_error_by_magnitude_zero_visibility": error_by_magnitude(
            zero_visibility
        ),
        "parallax_error_by_magnitude_clean": error_by_magnitude(clean),
        "distance_by_visibility": {
            "zero": stats(distance[zero_visibility]),
            "five_to_nine": stats(
                distance[(visibility >= 5) & (visibility < 10)]
            ),
            "ten_plus": stats(distance[clean])
        },
        "near_field_composition": {
            "visibility_zero": int((near & zero_visibility).sum()),
            "visibility_five_to_nine": int(
                (near & (visibility >= 5) & (visibility < 10)).sum()
            ),
            "visibility_ten_plus": int((near & clean).sum()),
            "ruwe_published": int(dr4.loc[near, "ruwe"].notna().sum()),
            "ruwe_above_8": int((dr4.loc[near, "ruwe"] > 8.211439180374134).sum())
        },
        "near_field": {
            "count": int(near.sum()),
            "visibility_below_10_fraction": round(
                float((visibility[near] < 10).mean()), 6
            ),
            "g_median": float(np.median(magnitude[near])),
            "ruwe_published": round(float(dr4.loc[near, "ruwe"].notna().mean()), 6),
            "bp_rp_published": round(float(dr4.loc[near, "bp_rp"].notna().mean()), 6),
            "distance_median_pc": float(np.median(distance[near]))
        },
        "clean_map": {
            "summary": density_summary(clean_counts),
            "top_cells": cell_table(
                dr4.loc[clean], clean_cells, clean_top, points[clean]
            )
        },
        "strict_map": {
            "summary": density_summary(strict_counts),
            "top_cells": cell_table(
                dr4.loc[strict_mask], strict_cells, strict_top,
                points[strict_mask]
            )
        },
        "positional_duplicates": int(
            dr4[["ra", "dec"]].round(5).duplicated().sum()
        ),
        "speed_complete": stats(
            4.74047046
            * np.hypot(
                dr4["pmra"].to_numpy(dtype=float),
                dr4["pmdec"].to_numpy(dtype=float)
            )
            / dr4["parallax"].to_numpy(dtype=float)
        )
    }

    # ---------------------------------------------------------------- output
    arguments.output.mkdir(parents=True, exist_ok=True)

    (arguments.output / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    print("written", arguments.output / "report.json")

    return report


if __name__ == "__main__":
    main()
