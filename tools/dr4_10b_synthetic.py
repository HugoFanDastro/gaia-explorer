"""DR4-10-B synthetic validation and false-positive calibration (step B1).

Runs before any analysis on the real catalogue. Generates isotropic,
gradient, compact-cluster, radial and transverse populations, cone selections,
low-count maps and a contaminated local background, records every seed and
parameter, calibrates the primary detection rule on null maps, and writes
``<DATA_DIR>/audits/dr4_10b/synthetic_validation.json``. No network access,
no catalogue modification.

    .venv/Scripts/python.exe -m tools.dr4_10b_synthetic
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from config.settings import DATA_DIR
from src.science.dr4_10b import (
    CONFIRMATORY_LEVEL,
    ang2pix_nest,
    benjamini_hochberg,
    cell_directions,
    cell_statistics,
    cliffs_delta,
    cone_mask,
    detect_cells,
    galactic_gradient_directions,
    healpix_cell_count,
    healpix_pixel_area_deg2,
    local_negative_binomial,
    pca_geometry,
    robust_geometry,
    sample_cone_points,
    uniform_sky_directions
)

DEFAULT_OUTPUT = Path(DATA_DIR) / "audits" / "dr4_10b"

SEEDS = {
    "isotropic_fpr": 20270102,
    "gradient_fpr": 20270103,
    "sensitivity": 20270104,
    "geometry": 20270105,
    "cones": 20270106,
    "background": 20270107,
    "reproducibility": 20270108
}

NULL_SOURCES = 400_000
ISOTROPIC_MAPS = 30
GRADIENT_MAPS = 12
GRADIENT_SCALE_DEG = 6.0

CONTRAST = 5.0
PRIMARY_K = 8
Q_GRID = (0.05, 0.01, 0.005, 0.001, 0.0005, 0.0001, 0.00001)
N_MIN_GRID = (10, 20, 30, 50)
FPR_TARGET_MAPS = 0.05
FPR_TARGET_CELLS = 0.10

LEVEL = CONFIRMATORY_LEVEL
NSIDE_CELLS = healpix_cell_count(LEVEL)


def directions_to_radec(vectors):
    ra = np.degrees(np.arctan2(vectors[:, 1], vectors[:, 0])) % 360.0
    dec = np.degrees(np.arcsin(np.clip(vectors[:, 2], -1.0, 1.0)))
    return ra, dec


def map_from_vectors(vectors, level=LEVEL):
    ra, dec = directions_to_radec(vectors)
    cells = ang2pix_nest(ra, dec, level)
    counts = np.bincount(cells, minlength=healpix_cell_count(level))
    unique, cell_counts, directions = cell_directions(cells, vectors)
    return counts, unique, cell_counts, directions


def null_map_statistics(k=PRIMARY_K):
    """Null maps (isotropic and gradient) with background p-values."""

    results = {"isotropic": [], "gradient": []}
    rng = np.random.default_rng(SEEDS["isotropic_fpr"])
    for _ in range(ISOTROPIC_MAPS):
        vectors = uniform_sky_directions(NULL_SOURCES, rng)
        counts, cells, occupied_counts, directions = map_from_vectors(vectors)
        background = local_negative_binomial(occupied_counts, directions, k=k)
        results["isotropic"].append({
            "cells": cells,
            "counts": occupied_counts,
            "pvalue": background["pvalue"],
            "qvalue": benjamini_hochberg(background["pvalue"]),
            "median_occupied": float(np.median(occupied_counts)),
            "stats": cell_statistics(counts, LEVEL)
        })

    rng = np.random.default_rng(SEEDS["gradient_fpr"])
    for _ in range(GRADIENT_MAPS):
        vectors = galactic_gradient_directions(
            NULL_SOURCES, rng, scale_deg=GRADIENT_SCALE_DEG
        )
        counts, cells, occupied_counts, directions = map_from_vectors(vectors)
        background = local_negative_binomial(occupied_counts, directions, k=k)
        results["gradient"].append({
            "cells": cells,
            "counts": occupied_counts,
            "pvalue": background["pvalue"],
            "qvalue": benjamini_hochberg(background["pvalue"]),
            "median_occupied": float(np.median(occupied_counts)),
            "stats": cell_statistics(counts, LEVEL)
        })

    return results


def calibration_grid(null_maps):
    """False-positive rate of each (q, n_min) on the null maps."""

    grid = []
    best = None
    for q_threshold in Q_GRID:
        for n_min in N_MIN_GRID:
            summary = {}
            for kind in ("isotropic", "gradient"):
                maps = null_maps[kind]
                detections_per_map = []
                for entry in maps:
                    detected = (
                        (entry["qvalue"] <= q_threshold)
                        & np.isfinite(entry["qvalue"])
                        & (entry["counts"] >= n_min)
                        & (entry["counts"] >= CONTRAST * entry["median_occupied"])
                    )
                    detections_per_map.append(int(detected.sum()))
                detections_per_map = np.asarray(detections_per_map)
                summary[kind] = {
                    "maps_with_detection_fraction": round(
                        float((detections_per_map > 0).mean()), 6
                    ),
                    "mean_detected_cells": round(float(detections_per_map.mean()), 6),
                    "max_detected_cells": int(detections_per_map.max())
                }
            row = {
                "q": q_threshold,
                "n_min": n_min,
                "contrast": CONTRAST,
                "k": PRIMARY_K,
                **summary
            }
            grid.append(row)
            passes = all(
                row[kind]["maps_with_detection_fraction"] <= FPR_TARGET_MAPS
                and row[kind]["mean_detected_cells"] <= FPR_TARGET_CELLS
                for kind in ("isotropic", "gradient")
            )
            row["passes_fpr_target"] = bool(passes)
            if passes:
                key = (-q_threshold, n_min)
                if best is None or key < best[0]:
                    best = (key, row)

    return grid, (best[1] if best else None)


def recalibrate_k(seed_kind, k, seeds, q_threshold, n_min):
    """FPR at another k, regenerating the same maps deterministically."""

    if seed_kind == "isotropic":
        rng = np.random.default_rng(seeds[0])
        count = ISOTROPIC_MAPS
        generator = lambda: uniform_sky_directions(NULL_SOURCES, rng)
    else:
        rng = np.random.default_rng(seeds[0])
        count = GRADIENT_MAPS
        generator = lambda: galactic_gradient_directions(
            NULL_SOURCES, rng, scale_deg=GRADIENT_SCALE_DEG
        )

    detections = []
    for _ in range(count):
        vectors = generator()
        counts, cells, occupied_counts, directions = map_from_vectors(vectors)
        background = local_negative_binomial(occupied_counts, directions, k=k)
        qvalues = benjamini_hochberg(background["pvalue"])
        detected = (
            np.isfinite(qvalues) & (qvalues <= q_threshold)
            & (occupied_counts >= n_min)
            & (occupied_counts >= CONTRAST * float(np.median(occupied_counts)))
        )
        detections.append(int(detected.sum()))
    detections = np.asarray(detections)
    return {
        "maps_with_detection_fraction": round(float((detections > 0).mean()), 6),
        "mean_detected_cells": round(float(detections.mean()), 6)
    }


def sensitivity_run(q_threshold, n_min):
    """Detection fraction of injected compact clusters."""

    report = {}
    rng = np.random.default_rng(SEEDS["sensitivity"])
    for amplitude in (20, 40, 80, 160, 320):
        trials = []
        for _ in range(10):
            vectors = uniform_sky_directions(NULL_SOURCES, rng)
            centre = uniform_sky_directions(1, rng)[0]
            cluster_vectors, _ = sample_cone_points(
                np.full(amplitude, 50.0), 0.5, rng, centre=centre
            )
            cluster_directions = cluster_vectors / np.linalg.norm(
                cluster_vectors, axis=1, keepdims=True
            )
            all_vectors = np.vstack([vectors, cluster_directions])
            ra_all, dec_all = directions_to_radec(all_vectors)
            source_cells = ang2pix_nest(ra_all, dec_all, LEVEL)
            counts = np.bincount(source_cells, minlength=NSIDE_CELLS)
            unique_cells, occupied_counts, directions = cell_directions(
                source_cells, all_vectors
            )
            detection = detect_cells(
                counts, unique_cells.astype(np.int64), directions, LEVEL,
                q_threshold=q_threshold, contrast=CONTRAST, n_min=n_min, k=PRIMARY_K
            )
            detected_cells = detection["detected_cells"]
            if detected_cells.size == 0:
                trials.append({"detected": False, "within_1deg": 0})
                continue
            # Direction of each detected cell = centroid of its members.
            member_mask = np.isin(source_cells, detected_cells)
            _, _, det_directions = cell_directions(
                source_cells[member_mask], all_vectors[member_mask]
            )
            dots = det_directions @ centre
            within = dots >= np.cos(np.radians(1.0))
            trials.append({
                "detected": True,
                "within_1deg": int(within.sum())
            })
        report[str(amplitude)] = {
            "trials": len(trials),
            "detection_fraction": round(
                float(np.mean([trial["within_1deg"] > 0 for trial in trials])), 3
            ),
            "any_detection_fraction": round(
                float(np.mean([trial["detected"] for trial in trials])), 3
            )
        }
    return report


def geometry_run():
    """Radial and transverse artificial structures, cone selection, outliers."""

    rng = np.random.default_rng(SEEDS["geometry"])
    report = {"radial": [], "transverse": [], "radial_outliers_robust": []}

    for _ in range(20):
        distances = rng.uniform(5.0, 90.0, size=1500)
        centre = uniform_sky_directions(1, rng)[0]
        points, axis = sample_cone_points(distances, 0.1, rng, centre=centre)
        geometry = pca_geometry(points)
        report["radial"].append({
            "alignment_A": geometry["alignment_A"],
            "elongation": geometry["elongation"],
            "transverse_extent_pc": geometry["transverse_extent_pc"]
        })
        # Transverse compact cloud: 3-D Gaussian, sigma 2 pc, centred at 30 pc.
        cloud = rng.normal(0.0, 2.0, size=(1500, 3))
        cloud = cloud + 30.0 * axis
        transverse = pca_geometry(cloud)
        report["transverse"].append({
            "alignment_A": transverse["alignment_A"],
            "elongation": transverse["elongation"],
            "transverse_extent_pc": transverse["transverse_extent_pc"]
        })
        # Outliers: 1 % of points moved to random distances along the axis.
        outliers = points.copy()
        count = 15
        outliers[:count] = axis * rng.uniform(1.0, 100.0, size=(count, 1))
        robust = robust_geometry(outliers, trim=0.02)
        report["radial_outliers_robust"].append({
            "full_alignment_A": robust["full"]["alignment_A"],
            "trimmed_alignment_A": (
                robust["trimmed"]["alignment_A"] if robust["trimmed"] else None
            ),
            "full_elongation": robust["full"]["elongation"],
            "trimmed_elongation": (
                robust["trimmed"]["elongation"] if robust["trimmed"] else None
            )
        })

    def summarize(values):
        values = np.asarray([value for value in values if value is not None], dtype=float)
        return {
            "median": float(np.median(values)),
            "p05": float(np.percentile(values, 5)),
            "p95": float(np.percentile(values, 95)),
        }

    summary = {
        "radial": {
            "alignment_A": summarize([item["alignment_A"] for item in report["radial"]]),
            "elongation": summarize([item["elongation"] for item in report["radial"]]),
            "transverse_extent_pc": summarize(
                [item["transverse_extent_pc"] for item in report["radial"]]
            )
        },
        "transverse": {
            "alignment_A": summarize(
                [item["alignment_A"] for item in report["transverse"]]
            ),
            "elongation": summarize(
                [item["elongation"] for item in report["transverse"]]
            )
        },
        "outliers": {
            "full_alignment_A": summarize(
                [item["full_alignment_A"] for item in report["radial_outliers_robust"]]
            ),
            "trimmed_alignment_A": summarize(
                [item["trimmed_alignment_A"] for item in report["radial_outliers_robust"]]
            ),
            "full_elongation": summarize(
                [item["full_elongation"] for item in report["radial_outliers_robust"]]
            ),
            "trimmed_elongation": summarize(
                [item["trimmed_elongation"] for item in report["radial_outliers_robust"]]
            )
        }
    }
    return report, summary


def cone_mechanics_run():
    """Alignment produced mechanically by a cone selection on a smooth field."""

    rng = np.random.default_rng(SEEDS["cones"])
    report = {}
    for radius in (1.0, 2.0, 3.0):
        alignments = []
        elongations = []
        for _ in range(120):
            distances = rng.uniform(5.0, 90.0, size=1200)
            centre = uniform_sky_directions(1, rng)[0]
            points, _ = sample_cone_points(distances, radius, rng, centre=centre)
            geometry = pca_geometry(points)
            alignments.append(geometry["alignment_A"])
            if geometry["elongation"] is not None:
                elongations.append(geometry["elongation"])
        alignments = np.asarray(alignments)
        elongations = np.asarray(elongations)
        report[f"{radius}deg"] = {
            "alignment_A_median": float(np.median(alignments)),
            "alignment_A_p05": float(np.percentile(alignments, 5)),
            "alignment_A_p95": float(np.percentile(alignments, 95)),
            "elongation_median": float(np.median(elongations)),
            "elongation_p95": float(np.percentile(elongations, 95)),
            "repetitions": 120
        }
    return report


def background_run():
    """Local background excludes the candidate and resists widening."""

    rng = np.random.default_rng(SEEDS["background"])
    vectors = uniform_sky_directions(200_000, rng)
    centre = uniform_sky_directions(1, rng)[0]
    centre_ra = np.degrees(np.arctan2(centre[1], centre[0])) % 360.0
    centre_dec = np.degrees(np.arcsin(centre[2]))
    target_cell = int(ang2pix_nest(
        np.array([centre_ra]), np.array([centre_dec]), LEVEL
    )[0])
    cluster, _ = sample_cone_points(np.full(200, 50.0), 0.5, rng, centre=centre)
    cluster_vectors = cluster / np.linalg.norm(cluster, axis=1, keepdims=True)
    all_vectors = np.vstack([vectors, cluster_vectors])
    ra, dec = directions_to_radec(all_vectors)
    cells = ang2pix_nest(ra, dec, LEVEL)
    counts = np.bincount(cells, minlength=NSIDE_CELLS)
    unique, occupied_counts, directions = cell_directions(cells, all_vectors)
    report = {}
    for k in (8, 24, 48):
        background = local_negative_binomial(occupied_counts, directions, k=k)
        position = int(np.flatnonzero(unique == target_cell)[0])
        neighbours = background["mean"][position]
        report[f"k{k}"] = {
            "target_cell": target_cell,
            "target_count": int(occupied_counts[position]),
            "neighbour_mean_with_cluster": float(neighbours),
            "neighbour_pvalue_with_cluster": float(background["pvalue"][position]),
            "dispersion_kappa": (
                None if background["poisson_limit"][position]
                else float(background["dispersion"][position])
            )
        }
    return report


def reproducibility_run():
    """Same seed gives identical cells and counts."""

    def once():
        rng = np.random.default_rng(SEEDS["reproducibility"])
        vectors = uniform_sky_directions(50_000, rng)
        counts, cells, occupied_counts, _ = map_from_vectors(vectors)
        return cells.tobytes(), counts.tobytes()

    first = once()
    second = once()
    return {"identical": bool(first == second)}


def run(output_dir=DEFAULT_OUTPUT, dry_run=False, stream=sys.stdout):
    started = time.perf_counter()
    stream.write("Validation synthetique DR4-10-B...\n")
    null_maps = null_map_statistics()
    stream.write("Cartes nulles generees.\n")
    grid, best = calibration_grid(null_maps)
    if best is None:
        raise RuntimeError("Aucun jeu de parametres ne respecte la cible de faux positifs.")
    q_threshold = best["q"]
    n_min = best["n_min"]
    stream.write(f"Calibration : q={q_threshold}, n_min={n_min}, contraste={CONTRAST}\n")

    stability = {}
    for k in (8, 24, 48):
        stability[f"k{k}"] = {
            "isotropic": recalibrate_k(
                "isotropic", k, (SEEDS["isotropic_fpr"],), q_threshold, n_min
            ),
            "gradient": recalibrate_k(
                "gradient", k, (SEEDS["gradient_fpr"],), q_threshold, n_min
            )
        }

    null_summary = {}
    for kind in ("isotropic", "gradient"):
        medians = [entry["median_occupied"] for entry in null_maps[kind]]
        stats = null_maps[kind][0]["stats"]
        null_summary[kind] = {
            "maps": len(null_maps[kind]),
            "sources_per_map": NULL_SOURCES,
            "median_occupied_cells_median": float(np.median(medians)),
            "median_occupied_cells_p05": float(np.percentile(medians, 5)),
            "median_occupied_cells_p95": float(np.percentile(medians, 95)),
            "occupied_fraction_example": stats["occupied_fraction"]
        }

    sensitivity = sensitivity_run(q_threshold, n_min)
    geometry_detail, geometry_summary = geometry_run()
    cones = cone_mechanics_run()
    background = background_run()
    reproducibility = reproducibility_run()

    report = {
        "mission": "DR4-10-B synthetic validation",
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "level": LEVEL,
        "cell_area_deg2": round(float(healpix_pixel_area_deg2(LEVEL)), 6),
        "cells": NSIDE_CELLS,
        "seeds": SEEDS,
        "null_sources_per_map": NULL_SOURCES,
        "isotropic_maps": ISOTROPIC_MAPS,
        "gradient_maps": GRADIENT_MAPS,
        "gradient_scale_deg": GRADIENT_SCALE_DEG,
        "contrast": CONTRAST,
        "k_primary": PRIMARY_K,
        "fpr_target_maps": FPR_TARGET_MAPS,
        "fpr_target_cells": FPR_TARGET_CELLS,
        "calibrated": {
            "q_threshold": q_threshold,
            "n_min": n_min,
            "contrast": CONTRAST,
            "k": PRIMARY_K
        },
        "calibration_grid": grid,
        "null_maps": null_summary,
        "neighbour_stability": stability,
        "sensitivity": sensitivity,
        "geometry_summary": geometry_summary,
        "geometry_detail": geometry_detail,
        "cone_mechanics": cones,
        "background": background,
        "reproducibility": reproducibility,
        "duration_s": round(time.perf_counter() - started, 3)
    }

    if not dry_run:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        target = output_dir / "synthetic_validation.json"
        target.write_text(json.dumps(report, indent=2), encoding="utf-8")
        report["path"] = str(target)

    stream.write(f"Duree : {report['duration_s']} s\n")
    stream.write(f"Sensibilite : {sensitivity}\n")
    stream.write(f"Cone 1 deg : {cones['1.0deg']}\n")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validation synthetique DR4-10-B")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    run(args.output, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
