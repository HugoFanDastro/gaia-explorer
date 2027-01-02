"""DR4-10-B analysis: maps, detection, 3-D geometry, controls and astrometry.

Reads the local DR4 catalogue, the ACQ02 enrichment and the DR3 catalogue,
verifies their fingerprints, and writes every detailed result outside the
repository under ``<DATA_DIR>/audits/dr4_10b``. No network access, no catalogue
modification, no profile change.

Stages (``--stage``): ``maps``, ``geometry``, ``astrometry``, ``figures`` or
``all`` (default). Parameters are fixed by docs/dr4_10.md section 9A and the
synthetic calibration in ``synthetic_validation.json``.

    .venv/Scripts/python.exe -m tools.dr4_10b_analysis --stage all
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import struct
import subprocess
import sys
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow
import pyarrow.parquet as pq
from scipy.spatial import cKDTree
from scipy.stats import mannwhitneyu

from config.profiles import COVARIANCE_COLUMNS
from config.settings import DATA_DIR
from src.science.dr4_10b import (
    CONFIRMATORY_LEVEL,
    LEVELS,
    ang2pix_nest,
    axis_angles_to_frames,
    benjamini_hochberg,
    block_bootstrap_geometry,
    bootstrap_median_difference,
    cell_directions,
    cell_statistics,
    cliffs_delta,
    compare_cells,
    cone_mask,
    connected_groups,
    detect_cells,
    direction_to_galactic,
    galactic_to_icrs,
    healpix_cell_count,
    healpix_from_source_id,
    icrs_to_galactic,
    orientation_tensor,
    pca_geometry,
    robust_geometry,
    sample_cone_points,
    sector_blocks,
    unit_vectors
)
from src.science.profiles import evaluate

MISSION = "DR4-10-B"
DEFAULT_OUTPUT = Path(DATA_DIR) / "audits" / "dr4_10b"

DR4_FILE = Path(DATA_DIR) / "DR4" / "raw" / "gaia_dr4_full_sky_100pc.parquet"
ENRICHMENT_FILE = Path(DATA_DIR) / "DR4" / "enrichment" / "acq02" / (
    "gaia_dr4_astrometry_origin.parquet"
)
DR3_FILE = Path(DATA_DIR) / "raw" / "gaia_dr3_full_sky_100pc.parquet"

EXPECTED_SHA256 = {
    "dr4": "537637d4da6442273adf2b5f2ce2ff848e76e0cb777844955e8c6f2dc16fc768",
    "enrichment": "049c3f431ba869703241814bb3db18ada364051491b1408305145eaa7ed63290",
    "dr3": "72b12fff920ff7a2b13863110080f0fe06e72905d5ad5ee8e432ef6fa23f4f18"
}

#: Seed of the real-data bootstrap and sampling (synthetic seeds are in
#: tools/dr4_10b_synthetic.py).
SEED_REAL = 20270110

#: Retention rule fixed before the geometry: a detected connected group is
#: retained as a concentration when it holds at least 500 sources.
RETENTION_MIN_SOURCES = 500
MAX_RETAINED = 20
#: Exploratory tier: the densest cells of the primary resolution, compared to
#: the DR4-06 reference. They fail the local negative-binomial test because
#: their neighbours belong to the same broad ridge.
RIDGE_TOP_N = 12

DETECTION_DEFAULTS = {
    "q_threshold": 0.05,
    "n_min": 10,
    "contrast": 5.0,
    "k": 8,
    "level": CONFIRMATORY_LEVEL
}

ASTROMETRY_NUMERIC = (
    "parallax", "parallax_error", "parallax_over_error", "phot_g_mean_mag",
    "ruwe", "astrometric_excess_noise", "astrometric_sigma5d_max",
    "astrometric_gof_al", "visibility_periods_used", "pmra_error", "pmdec_error"
)
ASTROMETRY_AVAILABILITY = (
    "bp_rp", "radial_velocity", "ruwe", "astrometric_excess_noise",
    "astrometric_sigma5d_max", "astrometric_gof_al", "covariance"
)

FIGURE_RAMP = (
    (5, 7, 13), (18, 26, 43), (52, 74, 110),
    (111, 140, 180), (242, 179, 94), (255, 226, 160)
)


def sha256_file(path, block=1024 * 1024):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(block), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_head():
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True,
            cwd=str(Path(__file__).resolve().parents[1])
        ).strip()
    except Exception:
        return None


def verify_inputs():
    report = {}
    for kind, path in (("dr4", DR4_FILE), ("enrichment", ENRICHMENT_FILE),
                       ("dr3", DR3_FILE)):
        if not path.is_file():
            raise FileNotFoundError(f"Fichier absent : {path}")
        digest = sha256_file(path)
        report[kind] = {
            "path": str(path),
            "bytes": int(path.stat().st_size),
            "sha256": digest,
            "expected": EXPECTED_SHA256[kind],
            "match": digest == EXPECTED_SHA256[kind]
        }
        if not report[kind]["match"]:
            raise RuntimeError(f"Empreinte inattendue pour {kind}")
    return report


def load_data():
    columns = list(dict.fromkeys(list((
        "source_id", "ra", "dec", "parallax", "parallax_error",
        "parallax_over_error", "pmra", "pmdec", "radial_velocity",
        "phot_g_mean_mag", "bp_rp", "ra_error", "dec_error", "pmra_error",
        "pmdec_error", "radial_velocity_error", "astrometric_excess_noise",
        "ruwe", "visibility_periods_used", "astrometric_n_good_obs_al",
        "astrometric_chi2_al", "ipd_frac_multi_peak", "phot_bp_mean_mag",
        "phot_rp_mean_mag", "phot_bp_mean_flux_error",
        "phot_rp_mean_flux_error", "ref_epoch"
    )) + list(COVARIANCE_COLUMNS)))

    frame = pq.read_table(DR4_FILE, columns=columns).to_pandas()
    enrichment = pq.read_table(ENRICHMENT_FILE).to_pandas()
    frame = frame.merge(enrichment, on="source_id", how="left",
                        validate="one_to_one", sort=False)
    dr3 = pq.read_table(DR3_FILE, columns=["source_id", "ra", "dec"]).to_pandas()

    frame["l"], frame["b"] = icrs_to_galactic(
        frame["ra"].to_numpy(), frame["dec"].to_numpy()
    )
    frame["_vec"] = list(unit_vectors(frame["ra"].to_numpy(),
                                      frame["dec"].to_numpy()))
    vectors = np.vstack(frame["_vec"].to_numpy())
    frame = frame.drop(columns=["_vec"])

    standard_mask = evaluate(frame, "standard")["mask"]
    strict_mask = evaluate(frame, "strict")["mask"]
    covariance_complete = np.isfinite(
        frame[list(COVARIANCE_COLUMNS)].to_numpy(dtype=float)
    ).all(axis=1)

    origin = frame["astrometry_origin"].fillna("").to_numpy()
    masks = {
        "DR4 raw": np.ones(len(frame), dtype=bool),
        "DR4 AGIS": origin == "all_source_astrometry",
        "DR4 SE": origin == "gaia_source_environment",
        "DR4 NSS": np.char.startswith(origin.astype(str), "nss_"),
        "DR4 standard": standard_mask,
        "DR4 strict": strict_mask
    }

    dr3_vectors = unit_vectors(dr3["ra"].to_numpy(), dr3["dec"].to_numpy())

    context = {
        "frame": frame,
        "vectors": vectors,
        "dr3": dr3,
        "dr3_vectors": dr3_vectors,
        "masks": masks,
        "covariance_complete": covariance_complete,
        "cells": {}
    }
    for level in LEVELS:
        context["cells"][f"DR4_{level}"] = ang2pix_nest(
            frame["ra"].to_numpy(), frame["dec"].to_numpy(), level
        )
    context["cells"]["DR3"] = {
        level: ang2pix_nest(dr3["ra"].to_numpy(), dr3["dec"].to_numpy(), level)
        for level in LEVELS
    }
    return context


def load_calibration(output_dir):
    path = Path(output_dir) / "synthetic_validation.json"
    if not path.is_file():
        raise RuntimeError(
            "Lancer tools.dr4_10b_synthetic avant l'analyse reelle."
        )
    calibration = json.loads(path.read_text(encoding="utf-8"))["calibrated"]
    return calibration


def map_statistics(context, output_dir):
    frame = context["frame"]
    results = {
        "mission": MISSION,
        "level_primary": CONFIRMATORY_LEVEL,
        "healpix_method": {
            "primary": "measured ra/dec -> NESTED HEALPix",
            "control": "cell encoded in source_id (bits 36-63, level 12)",
            "epochs": {"DR4": "J2017.5 (ref_epoch per row)",
                       "DR3": "J2016.0 documented"}
        },
        "healpix_agreement": {},
        "populations": {}
    }
    for level in LEVELS:
        measured = context["cells"][f"DR4_{level}"]
        encoded = healpix_from_source_id(frame["source_id"].to_numpy(), level)
        results["healpix_agreement"][f"L{level}"] = compare_cells(measured, encoded)

    for name, mask in context["masks"].items():
        results["populations"][name] = {}
        for level in LEVELS:
            cells = context["cells"][f"DR4_{level}"][mask]
            counts = np.bincount(cells, minlength=healpix_cell_count(level))
            stats = cell_statistics(counts, level)
            unique, occupied_counts, directions = cell_directions(
                cells, context["vectors"][mask]
            )
            peak = int(np.argmax(occupied_counts))
            l, b = direction_to_galactic(directions[peak][None, :])
            ra = np.degrees(np.arctan2(directions[peak][1], directions[peak][0])) % 360.0
            dec = np.degrees(np.arcsin(np.clip(directions[peak][2], -1, 1)))
            stats["peak_cell_measured"] = int(unique[peak])
            stats["peak_galactic_l_deg"] = float(l[0])
            stats["peak_galactic_b_deg"] = float(b[0])
            stats["peak_ra_deg"] = float(ra)
            stats["peak_dec_deg"] = float(dec)
            results["populations"][name][f"L{level}"] = stats

    dr3 = context["dr3"]
    results["populations"]["DR3 raw"] = {}
    for level in LEVELS:
        cells = context["cells"]["DR3"][level]
        counts = np.bincount(cells, minlength=healpix_cell_count(level))
        stats = cell_statistics(counts, level)
        unique, occupied_counts, directions = cell_directions(
            cells, context["dr3_vectors"]
        )
        peak = int(np.argmax(occupied_counts))
        l, b = direction_to_galactic(directions[peak][None, :])
        ra = np.degrees(np.arctan2(directions[peak][1], directions[peak][0])) % 360.0
        dec = np.degrees(np.arcsin(np.clip(directions[peak][2], -1, 1)))
        stats["peak_cell_measured"] = int(unique[peak])
        stats["peak_galactic_l_deg"] = float(l[0])
        stats["peak_galactic_b_deg"] = float(b[0])
        stats["peak_ra_deg"] = float(ra)
        stats["peak_dec_deg"] = float(dec)
        results["populations"]["DR3 raw"][f"L{level}"] = stats

    return results


def detection_for(context, name, level, calibration, k=None, contrast=None):
    k = calibration["k"] if k is None else k
    contrast = calibration["contrast"] if contrast is None else contrast
    if name == "DR3 raw":
        cells = context["cells"]["DR3"][level]
        vectors = context["dr3_vectors"]
    else:
        mask = context["masks"][name]
        cells = context["cells"][f"DR4_{level}"][mask]
        vectors = context["vectors"][mask]
    counts = np.bincount(cells, minlength=healpix_cell_count(level))
    unique, occupied_counts, directions = cell_directions(cells, vectors)
    detection = detect_cells(
        counts, unique, directions, level,
        q_threshold=calibration["q_threshold"],
        contrast=contrast, n_min=calibration["n_min"], k=k
    )
    detected_cells = detection["detected_cells"]
    detected_dirs = directions[np.isin(unique, detected_cells)] if detected_cells.size else np.empty((0, 3))
    groups = connected_groups(detected_cells, detected_dirs, level)
    group_summaries = []
    for group in groups:
        member_cells = group["cells"]
        member_counts = detected_counts_for(unique, occupied_counts, member_cells)
        group_summaries.append({
            "cells": int(member_cells.size),
            "sources_in_detected_cells": int(member_counts.sum()),
            "peak_count": int(member_counts.max()),
            "cells_list": [int(cell) for cell in member_cells]
        })
    group_summaries.sort(key=lambda item: -item["sources_in_detected_cells"])
    return {
        "population": name,
        "level": level,
        "k": k,
        "contrast": contrast,
        "q_threshold": calibration["q_threshold"],
        "n_min": calibration["n_min"],
        "median_occupied": detection["median_occupied"],
        "detected_cells": int(detected_cells.size),
        "groups": len(group_summaries),
        "group_summaries": group_summaries,
        "detected_cell_ids": [int(cell) for cell in detected_cells],
        "detected_cell_counts": [int(count) for count in detection["detected_counts"]]
    }


def detected_counts_for(unique, occupied_counts, member_cells):
    positions = np.searchsorted(unique, member_cells)
    return occupied_counts[positions]


def detection_stage(context, output_dir, calibration):
    populations = ("DR4 raw", "DR4 AGIS", "DR4 SE", "DR4 NSS",
                   "DR4 standard", "DR4 strict", "DR3 raw")
    report = {
        "mission": MISSION,
        "calibration": calibration,
        "populations": {},
        "sensitivity": {}
    }
    for name in populations:
        entry = detection_for(context, name, CONFIRMATORY_LEVEL, calibration)
        entry.pop("detected_cell_ids")
        entry.pop("detected_cell_counts")
        report["populations"][name] = entry

    for k in (24, 48):
        entry = detection_for(context, "DR4 raw", CONFIRMATORY_LEVEL,
                              calibration, k=k)
        report["sensitivity"][f"DR4 raw k={k}"] = {
            "detected_cells": entry["detected_cells"],
            "groups": entry["groups"]
        }
    for contrast in (3.0, 8.0):
        entry = detection_for(context, "DR4 raw", CONFIRMATORY_LEVEL,
                              calibration, contrast=contrast)
        report["sensitivity"][f"DR4 raw contrast={contrast}"] = {
            "detected_cells": entry["detected_cells"],
            "groups": entry["groups"]
        }
    for level in (4, 6, 7):
        entry = detection_for(context, "DR4 raw", level, calibration)
        report["sensitivity"][f"DR4 raw L{level}"] = {
            "detected_cells": entry["detected_cells"],
            "groups": entry["groups"],
            "median_occupied": entry["median_occupied"]
        }
    return report


def retained_concentrations(context, calibration):
    """Detected DR4 raw L5 groups retained for the geometry."""

    detection = detection_for(context, "DR4 raw", CONFIRMATORY_LEVEL, calibration)
    groups = detection["group_summaries"]
    retained = [
        group for group in groups
        if group["sources_in_detected_cells"] >= RETENTION_MIN_SOURCES
    ][:MAX_RETAINED]
    return detection, groups, retained


def build_concentrations(context, output_dir, calibration):
    started = time.perf_counter()
    frame = context["frame"]
    vectors = context["vectors"]
    cells_l5 = context["cells"][f"DR4_{CONFIRMATORY_LEVEL}"]
    detection, all_groups, retained = retained_concentrations(context, calibration)

    # Positions of all finite sources (parallax > 0 everywhere in the extract).
    parallax = frame["parallax"].to_numpy(dtype=float)
    positions = vectors * (1000.0 / parallax)[:, None]
    finite_positions = np.isfinite(positions).all(axis=1) & (parallax > 0)
    distances = 1000.0 / parallax

    detected_cells = np.asarray(detection["detected_cell_ids"], dtype=np.int64)
    detected_set = set(int(cell) for cell in detected_cells)
    source_in_detected = np.isin(cells_l5, detected_cells)

    full_counts = np.bincount(cells_l5, minlength=healpix_cell_count(CONFIRMATORY_LEVEL))
    ridge_order = np.argsort(full_counts)[::-1][:RIDGE_TOP_N]
    ridge_groups = [
        {
            "cells_list": [int(cell)],
            "sources_in_detected_cells": int(full_counts[cell]),
            "peak_count": int(full_counts[cell])
        }
        for cell in ridge_order if int(cell) not in detected_set
    ]
    analysis_groups = [
        (f"DR4-L5-C{number:02d}", "primary_local_nb", group)
        for number, group in enumerate(retained, start=1)
    ] + [
        (f"DR4-L5-R{number:02d}", "exploratory_ridge", group)
        for number, group in enumerate(ridge_groups, start=1)
    ]

    retained_records = []
    sources_dir = Path(output_dir) / "concentration_sources"
    sources_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED_REAL)

    # Centres of analysed groups for the control exclusion (3 deg).
    centres = []
    for _, _, group in analysis_groups:
        member_mask = np.isin(cells_l5, np.asarray(group["cells_list"], dtype=np.int64))
        group_vectors = vectors[member_mask]
        centre = group_vectors.mean(axis=0)
        centre = centre / np.linalg.norm(centre)
        centres.append(centre)
    centres = np.vstack(centres) if centres else np.empty((0, 3))

    for index, (ident, tier, group) in enumerate(analysis_groups, start=1):
        member_cells = np.asarray(group["cells_list"], dtype=np.int64)
        member_mask = np.isin(cells_l5, member_cells) & finite_positions
        member_indices = np.flatnonzero(member_mask)
        group_vectors = vectors[member_indices]
        centre = group_vectors.mean(axis=0)
        centre = centre / np.linalg.norm(centre)
        centre_ra = float(np.degrees(np.arctan2(centre[1], centre[0])) % 360.0)
        centre_dec = float(np.degrees(np.arcsin(np.clip(centre[2], -1, 1))))
        centre_l, centre_b = direction_to_galactic(centre[None, :])
        origins = frame.loc[member_indices, "astrometry_origin"].value_counts()
        peak_position = int(np.argmax([
            int((cells_l5[member_indices] == cell).sum()) for cell in member_cells
        ]))
        # Peak direction from the densest detected cell centroid.
        peak_cell = member_cells[peak_position]
        peak_mask = cells_l5 == peak_cell
        peak_centre = vectors[peak_mask].mean(axis=0)
        peak_centre = peak_centre / np.linalg.norm(peak_centre)

        segmentations = {}
        segmentations["connected_cells"] = member_indices

        for radius in (1.0, 2.0, 3.0):
            mask = cone_mask(vectors, peak_centre, radius)
            segmentations[f"cone_{radius:g}deg"] = np.flatnonzero(mask & finite_positions)

        radius_50 = None
        radius_90 = None
        for fraction, label in ((0.5, "adaptive_50"), (0.9, "adaptive_90")):
            inside = np.flatnonzero(cone_mask(vectors, peak_centre, 3.0) & finite_positions)
            dots = np.clip(vectors[inside] @ peak_centre, -1, 1)
            angles = np.degrees(np.arccos(dots))
            order = np.argsort(angles)
            count = max(1, int(np.ceil(fraction * order.size)))
            radius = float(angles[order[count - 1]])
            if fraction == 0.5:
                radius_50 = radius
            else:
                radius_90 = radius
            segmentations[label] = np.flatnonzero(
                cone_mask(vectors, peak_centre, radius) & finite_positions
            )

        segmentation_results = {}
        for label, indices in segmentations.items():
            if indices.size < 3:
                segmentation_results[label] = {"n": int(indices.size), "geometry": None}
                continue
            geometry = pca_geometry(positions[indices])
            frames = axis_angles_to_frames(
                geometry["principal_axis"], centre
            )
            segmentation_results[label] = {
                "n": int(indices.size),
                "radius_deg": (
                    radius_50 if label == "adaptive_50"
                    else radius_90 if label == "adaptive_90"
                    else None
                ),
                "geometry": serialise_geometry(geometry, frames)
            }

        axes_for_tensor = np.vstack([
            item["geometry"]["principal_axis"]
            for item in segmentation_results.values() if item["geometry"]
        ]) if any(item["geometry"] for item in segmentation_results.values()) else None
        axis_convergence = (
            orientation_tensor(axes_for_tensor) if axes_for_tensor is not None else None
        )

        primary_indices = segmentations["connected_cells"]
        primary_points = positions[primary_indices]
        primary = robust_geometry(primary_points, trim=0.02)
        primary_frames = axis_angles_to_frames(
            primary["full"]["principal_axis"], centre
        )
        bootstrap = {}
        for sectors in (4, 8, 16):
            bootstrap[f"sectors_{sectors}"] = block_bootstrap_geometry(
                primary_points, vectors[primary_indices], centre,
                sector_count=sectors, iterations=100,
                seed=SEED_REAL + index * 10 + sectors
            )

        # Real control cells: occupied non-detected cells, matched on |b| and
        # median G, away from any detected cell (2 deg).
        controls = real_control_cells(
            context, member_cells, centre, index
        )
        synthetic_cones = {}
        distance_sample = distances[primary_indices]
        for radius in (1.0, 2.0, 3.0):
            n_cone = segmentation_results[f"cone_{radius:g}deg"]["n"]
            synthetic_cones[f"{radius:g}deg"] = synthetic_cone_controls(
                distance_sample, radius, n_cone,
                seed=SEED_REAL + 1000 + index * 10 + int(radius)
            )

        record = {
            "id": ident,
            "tier": tier,
            "detection_class": (
                "local NB significant (calibrated rule)" if tier == "primary_local_nb"
                else "exploratory densest-cell ridge reference"
            ),
            "level": CONFIRMATORY_LEVEL,
            "cells": [int(cell) for cell in member_cells],
            "n_sources": int(primary_indices.size),
            "origins": {str(key): int(value) for key, value in origins.items()},
            "centroid_ra_deg": centre_ra,
            "centroid_dec_deg": centre_dec,
            "centroid_galactic_l_deg": float(centre_l[0]),
            "centroid_galactic_b_deg": float(centre_b[0]),
            "peak_cell": int(peak_cell),
            "peak_ra_deg": float(np.degrees(np.arctan2(peak_centre[1], peak_centre[0])) % 360.0),
            "peak_dec_deg": float(np.degrees(np.arcsin(np.clip(peak_centre[2], -1, 1)))),
            "median_distance_pc": float(np.median(distances[primary_indices])),
            "distance_quantiles_pc": {
                "p01": float(np.percentile(distances[primary_indices], 1)),
                "p05": float(np.percentile(distances[primary_indices], 5)),
                "p16": float(np.percentile(distances[primary_indices], 16)),
                "p50": float(np.percentile(distances[primary_indices], 50)),
                "p84": float(np.percentile(distances[primary_indices], 84)),
                "p95": float(np.percentile(distances[primary_indices], 95)),
                "p99": float(np.percentile(distances[primary_indices], 99))
            },
            "primary_geometry": {
                "full": serialise_geometry(primary["full"], primary_frames),
                "trimmed": (
                    serialise_geometry(
                        primary["trimmed"],
                        axis_angles_to_frames(primary["trimmed"]["principal_axis"], centre)
                    ) if primary["trimmed"] else None
                )
            },
            "segmentations": segmentation_results,
            "axis_convergence": (
                {
                    "tensor": axis_convergence["tensor"].tolist(),
                    "eigenvalues": [
                        float(value) for value in axis_convergence["eigenvalues"]
                    ],
                    "axes": int(axes_for_tensor.shape[0])
                } if axis_convergence is not None else None
            ),
            "bootstrap": bootstrap,
            "real_control_cells": controls,
            "synthetic_cone_controls": synthetic_cones
        }
        retained_records.append(record)

        # Detailed source list (outside Git).
        source_list = frame.iloc[primary_indices][
            ["source_id", "ra", "dec", "parallax", "parallax_error",
             "parallax_over_error", "phot_g_mean_mag", "bp_rp", "ruwe",
             "astrometry_origin", "astrometric_params", "ref_epoch"]
        ].copy()
        source_list["distance_pc"] = distances[primary_indices]
        source_list["l"] = frame.iloc[primary_indices]["l"].to_numpy()
        source_list["b"] = frame.iloc[primary_indices]["b"].to_numpy()
        source_list.to_parquet(
            sources_dir / f"{ident}.parquet", index=False
        )

    aggregate_rows = []
    for record in retained_records:
        full = record["primary_geometry"]["full"]
        aggregate_rows.append({
            "id": record["id"],
            "tier": record["tier"],
            "cells": len(record["cells"]),
            "n_sources": record["n_sources"],
            "centroid_ra_deg": round(record["centroid_ra_deg"], 4),
            "centroid_dec_deg": round(record["centroid_dec_deg"], 4),
            "galactic_l_deg": round(record["centroid_galactic_l_deg"], 4),
            "galactic_b_deg": round(record["centroid_galactic_b_deg"], 4),
            "median_distance_pc": round(record["median_distance_pc"], 3),
            "radial_extent_pc": round(full["radial_extent_pc"], 3),
            "transverse_extent_pc": round(full["transverse_extent_pc"], 3),
            "elongation": round(full["elongation"], 3) if full["elongation"] else None,
            "alignment_A": round(full["alignment_A"], 6),
            "axis_ratio_sqrt_lambda": (
                round(full["axis_ratio_sqrt_lambda"], 3)
                if full["axis_ratio_sqrt_lambda"] else None
            ),
            "agis": record["origins"].get("all_source_astrometry", 0),
            "source_environment": record["origins"].get("gaia_source_environment", 0),
            "other_origins": record["n_sources"] - record["origins"].get(
                "all_source_astrometry", 0
            ) - record["origins"].get("gaia_source_environment", 0)
        })

    report = {
        "mission": MISSION,
        "stage": "geometry",
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "calibration": calibration,
        "retention": {
            "rule": "connected group of detected cells with at least "
                    f"{RETENTION_MIN_SOURCES} sources; top {MAX_RETAINED}",
            "exploratory_ridge_rule": "the "
                    f"{RIDGE_TOP_N} densest measured L5 cells not already retained",
            "detected_cells": detection["detected_cells"],
            "connected_groups": len(all_groups),
            "compact_retained": len(retained),
            "ridge_retained": len(ridge_groups),
            "retained": len(retained_records),
            "concentrations": len(aggregate_rows)
        },
        "concentrations": retained_records,
        "aggregate": aggregate_rows,
        "duration_s": round(time.perf_counter() - started, 3)
    }
    return report


def serialise_geometry(geometry, frames):
    return {
        "n": int(geometry["n"]),
        "centroid_pc": [float(value) for value in geometry["centroid_pc"]],
        "covariance_pc2": [
            [float(value) for value in row] for row in geometry["covariance_pc2"]
        ],
        "eigenvalues_pc2": [float(value) for value in geometry["eigenvalues_pc2"]],
        "principal_axis": [float(value) for value in geometry["principal_axis"]],
        "radial_extent_pc": float(geometry["radial_extent_pc"]),
        "transverse_extent_pc": float(geometry["transverse_extent_pc"]),
        "elongation": (
            float(geometry["elongation"]) if geometry["elongation"] is not None else None
        ),
        "axis_ratio_sqrt_lambda": (
            float(geometry["axis_ratio_sqrt_lambda"])
            if geometry["axis_ratio_sqrt_lambda"] is not None else None
        ),
        "alignment_A": float(geometry["alignment_A"]),
        "median_distance_pc": float(geometry["median_distance_pc"]),
        "distance_p05_pc": float(geometry["distance_p05_pc"]),
        "distance_p95_pc": float(geometry["distance_p95_pc"]),
        "frames": frames
    }


def real_control_cells(context, member_cells, centre, index):
    """Matched real control cells (non-detected, |db|<=0.5, |dG|<=0.3)."""

    frame = context["frame"]
    vectors = context["vectors"]
    cells_l5 = context["cells"][f"DR4_{CONFIRMATORY_LEVEL}"]
    # Use the detection mask stored implicitly: recompute with calibration is
    # avoided by passing non-detected cells through context.
    unique, counts, directions = context["cell_centroids_L5"]
    detected = context["detected_cells_L5"]
    occupied = counts > 0
    candidate = np.ones(unique.size, dtype=bool)
    if detected.size:
        dist_to_detected = np.arccos(np.clip(
            directions @ directions[np.isin(unique, detected)].T, -1, 1
        )) * 180 / np.pi
        candidate &= dist_to_detected.min(axis=1) > 2.0
    candidate &= ~np.isin(unique, detected)
    l, b = direction_to_galactic(directions)
    medians = np.empty(unique.size)
    medians[:] = np.nan
    # Median G per cell from a bincount-like pass (frame once).
    g = frame["phot_g_mean_mag"].to_numpy(dtype=float)
    order = np.argsort(cells_l5)
    sorted_cells = cells_l5[order]
    boundaries = np.searchsorted(sorted_cells, unique, side="left")
    ends = np.searchsorted(sorted_cells, unique, side="right")
    for position in range(unique.size):
        start, stop = boundaries[position], ends[position]
        if stop > start:
            medians[position] = float(np.median(g[order[start:stop]]))
    own_l, own_b = direction_to_galactic(centre[None, :])
    candidate &= np.isfinite(medians)
    candidate &= np.abs(b - own_b[0]) <= 0.5
    # Median G of the concentration.
    concentration_cells = np.asarray(member_cells, dtype=np.int64)
    concentration_mask = np.isin(cells_l5, concentration_cells)
    concentration_g = float(np.median(g[concentration_mask]))
    candidate &= np.abs(medians - concentration_g) <= 0.3

    positions = np.flatnonzero(candidate)
    if positions.size == 0:
        return {"matched_cells": 0}
    # Deterministic nearest 20 matched cells in (b, median G).
    scale_b = 0.5
    scale_g = 0.3
    features = np.column_stack([
        (b[positions] - own_b[0]) / scale_b,
        (medians[positions] - concentration_g) / scale_g
    ])
    order_candidates = np.argsort((features ** 2).sum(axis=1))[:20]
    chosen = positions[order_candidates]
    alignments = []
    elongations = []
    for position in chosen:
        cell = int(unique[position])
        source_mask = cells_l5 == cell
        if source_mask.sum() < 3:
            continue
        geometry = pca_geometry(vectors[source_mask] * (
            1000.0 / frame["parallax"].to_numpy(dtype=float)[source_mask]
        )[:, None])
        alignments.append(geometry["alignment_A"])
        if geometry["elongation"] is not None:
            elongations.append(geometry["elongation"])
    return {
        "matched_cells": len(chosen),
        "alignment_A_median": float(np.median(alignments)) if alignments else None,
        "alignment_A_p05": float(np.percentile(alignments, 5)) if alignments else None,
        "alignment_A_p95": float(np.percentile(alignments, 95)) if alignments else None,
        "elongation_median": float(np.median(elongations)) if elongations else None
    }


def synthetic_cone_controls(distance_sample, radius_deg, n_sources, seed,
                            repetitions=60):
    """Mechanical reference: smooth caps with the same radius and counts."""

    rng = np.random.default_rng(seed)
    distance_sample = np.asarray(distance_sample, dtype=float)
    distance_sample = distance_sample[np.isfinite(distance_sample)]
    if distance_sample.size == 0:
        return {}
    n_sources = int(max(10, min(int(n_sources), 5000)))
    alignments = []
    elongations = []
    for _ in range(int(repetitions)):
        sample = rng.choice(distance_sample, size=n_sources, replace=True)
        centre = rng.normal(size=3)
        centre = centre / np.linalg.norm(centre)
        points, axis = sample_cone_points(sample, radius_deg, rng, centre=centre)
        geometry = pca_geometry(points)
        alignments.append(geometry["alignment_A"])
        if geometry["elongation"] is not None:
            elongations.append(geometry["elongation"])
    return {
        "repetitions": int(repetitions),
        "n_sources": n_sources,
        "alignment_A_median": float(np.median(alignments)),
        "alignment_A_p05": float(np.percentile(alignments, 5)),
        "alignment_A_p95": float(np.percentile(alignments, 95)),
        "elongation_median": float(np.median(elongations)) if elongations else None
    }


def enrich_context_for_controls(context, calibration):
    frame = context["frame"]
    vectors = context["vectors"]
    cells_l5 = context["cells"][f"DR4_{CONFIRMATORY_LEVEL}"]
    unique, counts, directions = cell_directions(cells_l5, vectors)
    _, groups, retained = retained_concentrations(context, calibration)
    detection = detection_for(context, "DR4 raw", CONFIRMATORY_LEVEL, calibration)
    context["cell_centroids_L5"] = (unique, counts, directions)
    context["detected_cells_L5"] = np.asarray(
        detection["detected_cell_ids"], dtype=np.int64
    )
    return retained


def astrometry_stage(context, output_dir, calibration, geometry_report):
    started = time.perf_counter()
    frame = context["frame"]
    vectors = context["vectors"]
    cells_l5 = context["cells"][f"DR4_{CONFIRMATORY_LEVEL}"]
    detected = context["detected_cells_L5"]
    unique, counts, directions = context["cell_centroids_L5"]

    # Pool: every cell except the detected cells and the exploratory ridge
    # cells. Matched b and G strata then draw from the rest of the sky.
    excluded_cells = set(int(cell) for cell in detected)
    for record in geometry_report["concentrations"]:
        if record.get("tier") == "exploratory_ridge":
            excluded_cells.update(int(cell) for cell in record["cells"])
    excluded_array = np.asarray(sorted(excluded_cells), dtype=np.int64)
    pool_mask = ~np.isin(cells_l5, excluded_array)

    g = frame["phot_g_mean_mag"].to_numpy(dtype=float)
    b = frame["b"].to_numpy(dtype=float)
    origin = frame["astrometry_origin"].fillna("").astype(str).to_numpy()
    origin_codes = {name: code for code, name in enumerate(
        ("all_source_astrometry", "gaia_source_environment",
         "nss_two_body_orbit", "nss_multiple_orbits", "crowded_field_source",
         "nss_vim_fl")
    )}
    origin_code = np.array([origin_codes.get(item, 99) for item in origin])
    g_bin = np.floor(g / 0.5).astype(np.int64)
    b_bin = np.floor((b + 90.0) / 0.5).astype(np.int64)
    stride = 100000
    key_s1 = origin_code * stride * 1000 + g_bin * 1000 + b_bin
    key_s2 = g_bin * 1000 + b_bin

    pool_indices = np.flatnonzero(pool_mask)
    pool_keys = {
        "S1": key_s1[pool_indices],
        "S2": key_s2[pool_indices]
    }
    pool_lookup = {}
    for name, keys in pool_keys.items():
        order = np.argsort(keys, kind="stable")
        sorted_keys = keys[order]
        unique_keys, starts, counts_per_key = np.unique(
            sorted_keys, return_index=True, return_counts=True
        )
        pool_lookup[name] = {
            "indices": pool_indices[order],
            "keys": unique_keys,
            "starts": starts,
            "counts": counts_per_key
        }

    rng = np.random.default_rng(SEED_REAL + 5000)
    covariance_complete = context["covariance_complete"]

    results = {"mission": MISSION, "stage": "astrometry",
               "families": {}, "concentrations": {}}
    family_rows = {"S1": [], "S2": []}
    p_value_rows = []

    for record in geometry_report["concentrations"]:
        ident = record["id"]
        member_cells = np.asarray(record["cells"], dtype=np.int64)
        concentration_indices = np.flatnonzero(np.isin(cells_l5, member_cells))
        centre = vectors[concentration_indices].mean(axis=0)
        centre = centre / np.linalg.norm(centre)
        blocks_conc = sector_blocks(vectors[concentration_indices], centre, 8)

        strategies = {}
        for strategy in ("S1", "S2", "S3"):
            if strategy == "S3":
                strategies[strategy] = {}
                for origin_name, origin_code_value in (
                    ("AGIS", origin_codes["all_source_astrometry"]),
                    ("SE", origin_codes["gaia_source_environment"])
                ):
                    subset_conc = concentration_indices[
                        origin_code[concentration_indices] == origin_code_value
                    ]
                    if subset_conc.size < 50:
                        continue
                    result = compare_strategy(
                        frame, vectors, subset_conc, pool_lookup["S1"],
                        key_s1, origin_code_value, g_bin, b_bin, centre,
                        covariance_complete, rng, ident,
                        f"S3_{origin_name}", family_rows, p_value_rows,
                        origin_filter=origin_code_value
                    )
                    strategies[strategy][origin_name] = result
            else:
                result = compare_strategy(
                    frame, vectors, concentration_indices,
                    pool_lookup[strategy], key_s1 if strategy == "S1" else key_s2,
                    None, g_bin, b_bin, centre,
                    covariance_complete, rng, ident,
                    strategy, family_rows, p_value_rows,
                    origin_filter=None if strategy != "S1" else "origin"
                )
                strategies[strategy] = result
        results["concentrations"][ident] = strategies

    # Benjamini-Hochberg per declared strategy family.
    for family, rows in family_rows.items():
        pvalues = [row["pvalue"] for row in rows]
        qvalues = benjamini_hochberg(np.array(pvalues, dtype=float)) \
            if pvalues else np.array([])
        for row, qvalue in zip(rows, qvalues):
            row["qvalue"] = float(qvalue)
            concentration = results["concentrations"][row["concentration"]]
            if row["strategy"] in ("S1", "S2"):
                entry = concentration[row["strategy"]]["indicators"][row["indicator"]]
            else:
                origin_name = row["strategy"].split("_", 1)[1]
                entry = concentration["S3"][origin_name]["indicators"][row["indicator"]]
            entry["qvalue"] = float(qvalue)
        results["families"][family] = {
            "comparisons": len(rows),
            "rows": rows
        }

    results["duration_s"] = round(time.perf_counter() - started, 3)
    return results


def compare_strategy(frame, vectors, concentration_indices, lookup, keys,
                     origin_filter_value, g_bin, b_bin, centre,
                     covariance_complete, rng, ident, strategy_label,
                     family_rows, p_value_rows, origin_filter):
    """Matched control sampling and effect sizes for one strategy."""

    concentration_keys = keys[concentration_indices]
    unique_keys, starts, counts = np.unique(
        concentration_keys, return_index=True, return_counts=True
    )
    pool_positions = np.searchsorted(lookup["keys"], unique_keys)
    valid = (pool_positions < lookup["keys"].size)
    control_indices = []
    shortfall = 0
    replacement_deficit = 0
    unmatched = 0
    for position, (key, needed) in enumerate(zip(unique_keys, counts)):
        if not valid[position] or lookup["keys"][pool_positions[position]] != key:
            shortfall += int(needed)
            unmatched += int(needed)
            continue
        pool_index = pool_positions[position]
        start = lookup["starts"][pool_index]
        size = lookup["counts"][pool_index]
        available = lookup["indices"][start:start + size]
        if available.size >= needed:
            chosen = rng.choice(available, size=needed, replace=False)
        else:
            shortfall += int(needed - available.size)
            replacement_deficit += int(needed - available.size)
            unmatched += 1 if available.size == 0 else 0
            chosen = np.concatenate([
                available,
                rng.choice(available, size=needed - available.size, replace=True)
            ]) if available.size else np.array([], dtype=np.int64)
        control_indices.append(chosen)

    control_indices = np.concatenate(control_indices) if control_indices else np.array([], dtype=np.int64)

    if control_indices.size == 0:
        return {"n_concentration": int(concentration_indices.size),
                "n_control": 0, "shortfall": shortfall,
                "replacement_deficit": replacement_deficit,
                "unmatched_strata": unmatched, "indicators": {}}

    blocks_ctrl = sector_blocks(vectors[control_indices], centre, 8)
    blocks_conc = sector_blocks(vectors[concentration_indices], centre, 8)

    indicators = {}
    for column in ASTROMETRY_NUMERIC:
        values_conc = frame[column].to_numpy(dtype=float)[concentration_indices]
        values_ctrl = frame[column].to_numpy(dtype=float)[control_indices]
        finite_conc = np.isfinite(values_conc)
        finite_ctrl = np.isfinite(values_ctrl)
        n_conc = int(finite_conc.sum())
        n_ctrl = int(finite_ctrl.sum())
        entry = {
            "n_concentration": n_conc,
            "n_control": n_ctrl,
            "median_concentration": float(np.median(values_conc[finite_conc])) if n_conc else None,
            "median_control": float(np.median(values_ctrl[finite_ctrl])) if n_ctrl else None,
            "cliffs_delta": cliffs_delta(values_conc[finite_conc], values_ctrl[finite_ctrl]),
            "median_difference_ci": None,
            "pvalue": None,
            "qvalue": None
        }
        if n_conc >= 10 and n_ctrl >= 10:
            ci = bootstrap_median_difference(
                values_conc[finite_conc], values_ctrl[finite_ctrl],
                blocks_conc[finite_conc], blocks_ctrl[finite_ctrl],
                iterations=40, seed=SEED_REAL + 7000 + len(indicators)
            )
            entry["median_difference_ci"] = {
                "value": ci["difference"], "p05": ci["p05"], "p95": ci["p95"]
            }
            try:
                statistic, pvalue = mannwhitneyu(
                    values_conc[finite_conc], values_ctrl[finite_ctrl],
                    alternative="two-sided"
                )
                entry["pvalue"] = float(pvalue)
            except ValueError:
                pass
        indicators[column] = entry
        if entry["pvalue"] is not None:
            family_rows.setdefault(strategy_label, []).append({
                "concentration": ident,
                "strategy": strategy_label,
                "indicator": column,
                "pvalue": entry["pvalue"],
                "cliffs_delta": entry["cliffs_delta"]
            })

    availability_report = {}
    for column in ASTROMETRY_AVAILABILITY:
        if column == "covariance":
            conc_rate = float(covariance_complete[concentration_indices].mean())
            ctrl_rate = float(covariance_complete[control_indices].mean())
        else:
            conc_values = frame[column].to_numpy(dtype=float)[concentration_indices]
            ctrl_values = frame[column].to_numpy(dtype=float)[control_indices]
            conc_rate = float(np.isfinite(conc_values).mean())
            ctrl_rate = float(np.isfinite(ctrl_values).mean())
        availability_report[column] = {
            "concentration_published_share": conc_rate,
            "control_published_share": ctrl_rate
        }
    for column in COVARIANCE_COLUMNS:
        conc_values = frame[column].to_numpy(dtype=float)[concentration_indices]
        ctrl_values = frame[column].to_numpy(dtype=float)[control_indices]
        availability_report[f"corr:{column}"] = {
            "concentration_published_share": float(np.isfinite(conc_values).mean()),
            "control_published_share": float(np.isfinite(ctrl_values).mean())
        }

    return {
        "n_concentration": int(concentration_indices.size),
        "n_control": int(control_indices.size),
        "shortfall": int(shortfall),
        "replacement_deficit": int(replacement_deficit),
        "unmatched_strata": int(unmatched),
        "indicators": indicators,
        "availability": availability_report
    }


def write_png(path, image):
    height, width, _ = image.shape
    raw = b"".join(b"\x00" + image[row].tobytes() for row in range(height))

    def chunk(kind, payload):
        return (struct.pack(">I", len(payload)) + kind + payload
                + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    )


def colour_ramp(counts, ceiling):
    scaled = np.zeros_like(counts, dtype=float)
    positive = counts > 0
    scaled[positive] = np.log1p(counts[positive]) / np.log1p(max(ceiling, 1.0))
    scaled = np.clip(scaled, 0.0, 1.0)
    position = scaled * (len(FIGURE_RAMP) - 1)
    index = np.floor(position).astype(int)
    fraction = (position - index)[..., None]
    lower = np.array(FIGURE_RAMP)[np.clip(index, 0, len(FIGURE_RAMP) - 1)]
    upper = np.array(FIGURE_RAMP)[np.clip(index + 1, 0, len(FIGURE_RAMP) - 1)]
    return (lower + (upper - lower) * fraction).astype(np.uint8)


def map_raster(counts, level, frame_name, width=720, height=360):
    """Equirectangular raster: counts looked up at measured celestial pixels."""

    if frame_name == "galactic":
        lon = -180.0 + (np.arange(width) + 0.5) * 360.0 / width
        lat = 90.0 - (np.arange(height) + 0.5) * 180.0 / height
        grid_lon, grid_lat = np.meshgrid(lon, lat)
        ra, dec = galactic_to_icrs(grid_lon.ravel(), grid_lat.ravel())
    else:
        ra = (np.arange(width) + 0.5) * 360.0 / width
        dec = 90.0 - (np.arange(height) + 0.5) * 180.0 / height
        grid_ra, grid_dec = np.meshgrid(ra, dec)
        ra, dec = grid_ra.ravel(), grid_dec.ravel()
    pixels = ang2pix_nest(ra, dec, level)
    return counts[pixels].reshape(height, width)


def render_figures(context, output_dir, calibration, maps, geometry_report,
                   detection_report):
    figures_dir = Path(output_dir) / "figures"
    figures_dir.mkdir(parents=True, exist_ok=True)
    manifest = []

    frame = context["frame"]
    dr4_cells = context["cells"][f"DR4_{CONFIRMATORY_LEVEL}"]
    raw_counts = np.bincount(dr4_cells, minlength=healpix_cell_count(CONFIRMATORY_LEVEL))
    ceiling_raw = float(np.percentile(raw_counts, 99.9))

    for frame_name in ("galactic", "equatorial"):
        raster = map_raster(raw_counts, CONFIRMATORY_LEVEL, frame_name)
        image = colour_ramp(raster, ceiling_raw)
        name = f"map_dr4_raw_L5_{frame_name}.png"
        write_png(figures_dir / name, image)
        manifest.append({
            "file": name,
            "kind": "HEALPix density map",
            "population": "DR4 raw",
            "level": CONFIRMATORY_LEVEL,
            "frame": frame_name,
            "sources": int(raw_counts.sum()),
            "colour_scale": f"log1p linear from 0 to {ceiling_raw:.1f} sources per cell (common ceiling)",
            "pixel_scale": "equirectangular 720x360; longitude -180..180 (galactic centred) or 0..360 (equatorial)"
        })

    # Population panels at L5, galactic.
    panel_names = ("DR4 raw", "DR4 AGIS", "DR4 SE", "DR4 standard",
                   "DR4 strict", "DR3 raw")
    panel_counts = []
    for name in panel_names:
        if name == "DR3 raw":
            counts = np.bincount(context["cells"]["DR3"][CONFIRMATORY_LEVEL],
                                 minlength=healpix_cell_count(CONFIRMATORY_LEVEL))
        else:
            mask = context["masks"][name]
            counts = np.bincount(dr4_cells[mask],
                                 minlength=healpix_cell_count(CONFIRMATORY_LEVEL))
        panel_counts.append(counts)
    common_ceiling = float(np.percentile(np.maximum.reduce(panel_counts), 99.9))
    panels = []
    for counts in panel_counts:
        raster = map_raster(counts, CONFIRMATORY_LEVEL, "galactic", width=360, height=180)
        panels.append(colour_ramp(raster, common_ceiling))
    rows = [np.concatenate(panels[i:i + 3], axis=1) for i in range(0, 6, 3)]
    composite = np.concatenate(rows, axis=0)
    write_png(figures_dir / "maps_populations_L5_galactic.png", composite)
    manifest.append({
        "file": "maps_populations_L5_galactic.png",
        "kind": "six-panel comparative density map, L5, galactic frame",
        "panels": list(panel_names),
        "layout": "3 columns x 2 rows, 360x180 each, same colour scale",
        "colour_scale": f"log1p linear to {common_ceiling:.1f} sources per cell"
    })

    resolution_panels = []
    for level in LEVELS:
        counts = np.bincount(context["cells"][f"DR4_{level}"],
                             minlength=healpix_cell_count(level))
        ceiling = float(np.percentile(counts, 99.9))
        raster = map_raster(counts, level, "galactic", width=360, height=180)
        resolution_panels.append((level, colour_ramp(raster, ceiling), ceiling,
                                  float(np.median(counts[counts > 0]))))
    composite = np.concatenate([
        np.concatenate([resolution_panels[0][1], resolution_panels[1][1]], axis=1),
        np.concatenate([resolution_panels[2][1], resolution_panels[3][1]], axis=1)
    ], axis=0)
    write_png(figures_dir / "maps_resolution_dr4_raw_galactic.png", composite)
    manifest.append({
        "file": "maps_resolution_dr4_raw_galactic.png",
        "kind": "resolution sensitivity, DR4 raw, L4-L7",
        "panels": [f"L{level} ceiling={ceiling:.1f} median_occ={median:.1f}"
                   for level, _, ceiling, median in resolution_panels],
        "layout": "2x2: L4 top-left, L5 top-right, L6 bottom-left, L7 bottom-right"
    })

    # SVG chart: alignment against synthetic cone controls.
    records = geometry_report["concentrations"]
    if records:
        width, height = 820, 420
        left, right, top, bottom = 70, 20, 40, 90
        plot_w = width - left - right
        plot_h = height - top - bottom
        lines = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">',
            '<rect width="100%" height="100%" fill="#0b1020"/>',
            '<text x="16" y="24" fill="#e8edf7" font-family="Arial" font-size="15">'
            'Heliocentric alignment A = |dot(axis, r_hat)|: concentrations vs synthetic cone controls</text>',
            f'<line x1="{left}" y1="{top}" x2="{left}" y2="{top+plot_h}" stroke="#9aa7bd"/>',
            f'<line x1="{left}" y1="{top+plot_h}" x2="{left+plot_w}" y2="{top+plot_h}" stroke="#9aa7bd"/>'
        ]
        for tick in (0.0, 0.25, 0.5, 0.75, 1.0):
            y = top + plot_h * (1.0 - tick)
            lines.append(f'<line x1="{left-4}" y1="{y:.1f}" x2="{left}" y2="{y:.1f}" stroke="#9aa7bd"/>')
            lines.append(f'<text x="{left-8}" y="{y+4:.1f}" fill="#c7d2e4" font-family="Arial" font-size="11" text-anchor="end">{tick:.2f}</text>')
        n = len(records)
        step = plot_w / max(n, 1)
        for index, record in enumerate(records):
            x = left + step * (index + 0.5)
            observed = record["primary_geometry"]["full"]["alignment_A"]
            y_obs = top + plot_h * (1.0 - observed)
            control = record["synthetic_cone_controls"].get("1deg", {})
            if control:
                low = control.get("alignment_A_p05", observed)
                high = control.get("alignment_A_p95", observed)
                y_low = top + plot_h * (1.0 - low)
                y_high = top + plot_h * (1.0 - high)
                lines.append(f'<rect x="{x-7:.1f}" y="{y_high:.1f}" width="14" height="{max(y_low-y_high,1):.1f}" fill="#46557a"/>')
            lines.append(f'<circle cx="{x:.1f}" cy="{y_obs:.1f}" r="2.5" fill="#f2b35e"/>')
            lines.append(f'<text x="{x:.1f}" y="{top+plot_h+14}" fill="#c7d2e4" font-family="Arial" font-size="10" text-anchor="end" transform="rotate(-45 {x:.1f} {top+plot_h+14})">{record["id"]}</text>')
        lines.append(f'<text x="{width/2}" y="{height-10}" fill="#c7d2e4" font-family="Arial" font-size="12" text-anchor="middle">concentrations (orange dots); grey band: synthetic cone control p05-p95 (1 deg cone)</text>')
        lines.append('</svg>')
        (figures_dir / "alignment_controls.svg").write_text("\n".join(lines), encoding="utf-8")
        manifest.append({
            "file": "alignment_controls.svg",
            "kind": "SVG chart: observed alignment A vs synthetic cone controls",
            "axes": "x: concentration identifier; y: A dimensionless in [0, 1]"
        })

    (figures_dir / "figure_manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    return manifest


def write_outputs(output_dir, maps, detection, geometry_report):
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    (output / "maps_summary.json").write_text(
        json.dumps(maps, indent=2), encoding="utf-8"
    )
    (output / "detections.json").write_text(
        json.dumps(detection, indent=2), encoding="utf-8"
    )
    (output / "concentrations.json").write_text(
        json.dumps(geometry_report, indent=2), encoding="utf-8"
    )
    if geometry_report.get("aggregate"):
        columns = list(geometry_report["aggregate"][0].keys())
        with (output / "concentrations.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=columns)
            writer.writeheader()
            writer.writerows(geometry_report["aggregate"])


def write_manifest(output_dir, inputs, calibration, stages, started):
    output = Path(output_dir)
    files = []
    for path in sorted(output.rglob("*")):
        if path.is_file() and path.name != "results_manifest.json":
            files.append({
                "path": str(path.relative_to(output)),
                "bytes": int(path.stat().st_size),
                "sha256": sha256_file(path)
            })
    manifest = {
        "mission": MISSION,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_head": git_head(),
        "inputs": inputs,
        "calibration": calibration,
        "parameters": {
            "seed_real": SEED_REAL,
            "retention_min_sources": RETENTION_MIN_SOURCES,
            "max_retained": MAX_RETAINED,
            "levels": list(LEVELS),
            "confirmatory_level": CONFIRMATORY_LEVEL
        },
        "stages": stages,
        "files": files,
        "duration_s": round(time.perf_counter() - started, 3),
        "environment": {
            "python": sys.version.split()[0],
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "pyarrow": pyarrow.__version__
        }
    }
    (output / "results_manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description="Analyse DR4-10-B")
    parser.add_argument("--stage", default="all",
                        choices=("maps", "geometry", "astrometry", "figures", "all"))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args(argv)

    started = time.perf_counter()
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    calibration = load_calibration(output_dir)
    inputs = verify_inputs()
    context = load_data()
    stages = {}

    if args.stage in ("maps", "all"):
        maps = map_statistics(context, output_dir)
        (output_dir / "maps_summary.json").write_text(
            json.dumps(maps, indent=2), encoding="utf-8"
        )
        stages["maps"] = {"duration_s": round(time.perf_counter() - started, 3)}
        print("Cartes : DR4 raw L5 agreement",
              maps["healpix_agreement"]["L5"], flush=True)

    if args.stage in ("geometry", "all"):
        enrich_context_for_controls(context, calibration)
        geometry_report = build_concentrations(context, output_dir, calibration)
        detection_report = detection_stage(context, output_dir, calibration)
        (output_dir / "detections.json").write_text(
            json.dumps(detection_report, indent=2), encoding="utf-8"
        )
        (output_dir / "concentrations.json").write_text(
            json.dumps(geometry_report, indent=2), encoding="utf-8"
        )
        if geometry_report["aggregate"]:
            columns = list(geometry_report["aggregate"][0].keys())
            with (output_dir / "concentrations.csv").open(
                    "w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=columns)
                writer.writeheader()
                writer.writerows(geometry_report["aggregate"])
        stages["geometry"] = {
            "duration_s": round(time.perf_counter() - started, 3),
            "retained": geometry_report["retention"]["retained"]
        }
        print("Geometrie : concentrations retenues",
              geometry_report["retention"]["retained"], flush=True)

    if args.stage == "astrometry":
        enrich_context_for_controls(context, calibration)
        geometry_report = json.loads(
            (output_dir / "concentrations.json").read_text(encoding="utf-8")
        )
        astrometry = astrometry_stage(context, output_dir, calibration, geometry_report)
        (output_dir / "astrometry.json").write_text(
            json.dumps(astrometry, indent=2), encoding="utf-8"
        )
        stages["astrometry"] = {"duration_s": round(time.perf_counter() - started, 3)}
        print("Astrometrie terminee", flush=True)

    if args.stage == "all":
        astrometry = astrometry_stage(context, output_dir, calibration, geometry_report)
        (output_dir / "astrometry.json").write_text(
            json.dumps(astrometry, indent=2), encoding="utf-8"
        )
        stages["astrometry"] = {"duration_s": round(time.perf_counter() - started, 3)}

    if args.stage in ("figures", "all"):
        maps = json.loads((output_dir / "maps_summary.json").read_text(encoding="utf-8"))
        geometry_report = json.loads(
            (output_dir / "concentrations.json").read_text(encoding="utf-8")
        )
        detection_report = json.loads(
            (output_dir / "detections.json").read_text(encoding="utf-8")
        )
        render_figures(context, output_dir, calibration, maps, geometry_report,
                       detection_report)
        stages["figures"] = {"duration_s": round(time.perf_counter() - started, 3)}

    manifest = write_manifest(output_dir, inputs, calibration, stages, started)
    print(f"Termine en {manifest['duration_s']} s ; fichiers {len(manifest['files'])}",
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
