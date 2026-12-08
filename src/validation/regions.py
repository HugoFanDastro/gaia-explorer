"""Surdensites, distributions et cinematique par region (DR4-02, section 5).

Le catalogue est decrit, pas explique : chaque sortie est une mesure. Les
cartes, histogrammes et diagrammes sont conserves sous forme de tableaux
reproductibles, le rendu SVG etant fait par ``src.validation.report``.

Choix documentes :

- les coordonnees des regions sont **lues dans les donnees** (medianes RA/Dec
  et l/b des sources), pas deduites du numero de pixel : une interpretation ne
  commence jamais par une hypothese sur ce que le pixel contient ;
- le champ de reference est apparie en latitude galactique (|b| a moins de
  10 deg) et exclut les regions prioritaires ;
- une distance est ``1000 / parallax`` sans correction de Lutz-Kelker ; sa
  distribution n'est donc pas une distribution de distances vraies, et une
  parallaxe negative ou nulle ne donne aucune distance (valeur manquante,
  jamais 0) ;
- la concentration spatiale est mesuree par la fraction de sources dans les
  cellules de 0,25 deg les plus peuplees, comparable entre regions de tailles
  differentes.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from src.validation import RESULTS_ROOT, WORK_ROOT

BIN_SPECS = {
    "parallax": (np.linspace(0, 50, 101), "mas"),
    "distance_pc": (np.logspace(1, 3, 97), "pc"),
    "phot_g_mean_mag": (np.linspace(10, 22, 97), "mag"),
    "bp_rp": (np.linspace(-1, 6, 141), "mag"),
    "pmra": (np.linspace(-200, 200, 161), "mas/an"),
    "pmdec": (np.linspace(-200, 200, 161), "mas/an"),
    "ruwe": (np.linspace(0, 5, 101), "sans dimension"),
    "astrometric_excess_noise": (np.linspace(0, 10, 101), "mas"),
    "visibility_periods_used": (np.arange(0, 41, 1), "periodes"),
    "ipd_frac_multi_peak": (np.linspace(0, 100, 51), "%")
}

CELL_DEG = 0.25
KINEMATIC_SIGMA = 3.0


def histogram(values, bins):
    finite = np.asarray(values, dtype=float)
    finite = finite[np.isfinite(finite)]

    counts, edges = np.histogram(finite, bins=bins)

    return {
        "counts": counts.tolist(),
        "edges": [float(edge) for edge in edges],
        "finite": int(finite.size),
        "missing": int(np.asarray(values).size - finite.size)
    }


def two_dimensional(x, y, x_edges, y_edges):
    finite = np.isfinite(x) & np.isfinite(y)

    counts, _, _ = np.histogram2d(x[finite], y[finite], bins=(x_edges, y_edges))

    return counts.astype(int)


def sky_maps(frame, region=None):
    """Cartes equatoriales et galactiques en cellules de 2 deg."""

    subset = frame if region is None else frame[frame["region"] == region]

    equatorial = two_dimensional(
        subset["ra"].to_numpy(dtype=float),
        subset["dec"].to_numpy(dtype=float),
        np.linspace(0, 360, 181),
        np.linspace(-90, 90, 91)
    )

    galactic = two_dimensional(
        subset["l_deg"].to_numpy(dtype=float),
        subset["b_deg"].to_numpy(dtype=float),
        np.linspace(0, 360, 181),
        np.linspace(-90, 90, 91)
    )

    return equatorial, galactic


def hr_diagram(frame, region=None):
    subset = frame if region is None else frame[frame["region"] == region]

    colour = subset["bp_rp"].to_numpy(dtype=float)
    absolute = subset["absolute_g"].to_numpy(dtype=float)

    return two_dimensional(
        colour,
        absolute,
        np.linspace(-1, 6, 141),
        np.linspace(-5, 15, 101)
    )


def concentration(frame, region=None):
    """Part des sources dans les cellules de 0,25 deg les plus peuplees."""

    subset = frame if region is None else frame[frame["region"] == region]

    if subset.empty:
        return {"cells": 0, "max_cell": 0, "top1pct_share": None,
                "top1pct_density_deg2": None}

    ra = subset["ra"].to_numpy(dtype=float)
    dec = subset["dec"].to_numpy(dtype=float)

    cos_dec = np.cos(np.deg2rad(np.median(dec)))
    x = np.floor(ra / CELL_DEG).astype(np.int64)
    y = np.floor(dec / CELL_DEG).astype(np.int64)

    keys = (x - x.min()) * 100_000 + (y - y.min())
    _, counts = np.unique(keys, return_counts=True)

    ordered = np.sort(counts)[::-1]
    top = max(1, int(np.ceil(len(ordered) * 0.01)))

    cell_area = (CELL_DEG ** 2) * max(cos_dec, 1e-6)

    return {
        "cells": int(len(ordered)),
        "max_cell": int(ordered[0]),
        "top1pct_share": round(float(ordered[:top].sum() / len(subset)), 6),
        "top1pct_density_deg2": round(float(ordered[:top].mean() / cell_area), 2)
    }


def kinematics(frame, region=None):
    """Mouvement propre median, dispersion robuste, coherence cinematica."""

    subset = frame if region is None else frame[frame["region"] == region]

    pmra = subset["pmra"].to_numpy(dtype=float)
    pmdec = subset["pmdec"].to_numpy(dtype=float)

    finite = np.isfinite(pmra) & np.isfinite(pmdec)

    if finite.sum() < 10:
        return {"rows": int(finite.sum())}

    pmra = pmra[finite]
    pmdec = pmdec[finite]

    median_ra, median_dec = np.median(pmra), np.median(pmdec)

    mad_ra = 1.4826 * np.median(np.abs(pmra - median_ra))
    mad_dec = 1.4826 * np.median(np.abs(pmdec - median_dec))

    deviation = np.hypot(
        (pmra - median_ra) / max(mad_ra, 1e-6),
        (pmdec - median_dec) / max(mad_dec, 1e-6)
    )

    coherent = int((deviation <= KINEMATIC_SIGMA).sum())

    return {
        "rows": int(finite.sum()),
        "pmra_median": round(float(median_ra), 4),
        "pmdec_median": round(float(median_dec), 4),
        "pmra_mad": round(float(mad_ra), 4),
        "pmdec_mad": round(float(mad_dec), 4),
        "coherent_fraction": round(coherent / finite.sum(), 6),
        "correlation_pm": round(float(np.corrcoef(pmra, pmdec)[0, 1]), 4)
    }


def parallax_zero_fraction(frame, region=None):
    subset = frame if region is None else frame[frame["region"] == region]
    parallax = subset["parallax"].to_numpy(dtype=float)

    return {
        "negative": int((parallax < 0).sum()),
        "fraction": round(float((parallax <= 0).mean()), 6)
    }


def select_controls(summary, priority_regions, per_region=1, b_tolerance=10.0):
    """Regions temoins appariees en latitude galactique, peu denses."""

    controls = {}

    for region in priority_regions:

        if region not in summary.index:
            continue

        target_b = abs(float(summary.loc[region, "b_median"]))

        candidates = summary[
            (~summary.index.isin(priority_regions))
            & (summary["b_median"].abs().sub(target_b).abs() <= b_tolerance)
        ].sort_values("rows")

        picked = [int(index) for index in candidates.index[:per_region]]

        controls[int(region)] = picked

    return controls


def region_descriptions(frame, regions):
    """Coordonnees reelles verifiees dans les donnees."""

    descriptions = {}

    for region in regions:

        subset = frame[frame["region"] == region]

        if subset.empty:
            descriptions[str(region)] = {"rows": 0}
            continue

        ra = subset["ra"].to_numpy(dtype=float)
        l_deg = subset["l_deg"].to_numpy(dtype=float)
        b_deg = subset["b_deg"].to_numpy(dtype=float)

        descriptions[str(region)] = {
            "rows": int(len(subset)),
            "ra_median": round(float(np.median(ra)), 3),
            "ra_span": [round(float(ra.min()), 3), round(float(ra.max()), 3)],
            "dec_median": round(float(np.median(subset["dec"])), 3),
            "l_median": round(float(np.median(l_deg)), 3),
            "l_span": [round(float(l_deg.min()), 3), round(float(l_deg.max()), 3)],
            "b_median": round(float(np.median(b_deg)), 3),
            "b_span": [round(float(b_deg.min()), 3), round(float(b_deg.max()), 3)],
            "parallax_median": round(float(np.median(subset["parallax"])), 3),
            "distance_median": round(float(np.median(subset["distance_pc"])), 2),
            "g_median": round(float(np.median(subset["phot_g_mean_mag"])), 3)
        }

    return descriptions


def run(priority_regions=(), control_regions_per_priority=1):
    """Etape 5 : descriptions, distributions, cartes, cinema­tique, preuves."""

    from src.validation import ensure_directories
    from src.validation.catalogue import (
        add_derived,
        load_catalogue,
        region_summary
    )
    from src.validation.tap_query import utc_now

    ensure_directories()

    frame = load_catalogue()
    frame = add_derived(frame)

    summary = region_summary(frame)
    controls = select_controls(summary, priority_regions, control_regions_per_priority)

    payload = {
        "priority_regions": list(priority_regions),
        "descriptions": region_descriptions(frame, priority_regions),
        "controls": controls,
        "regions": {},
        "catalogue": {
            "rows": int(len(frame)),
            "regions": int(frame["region"].nunique()),
            "top_regions": [
                {
                    "region": int(index),
                    "rows": int(row["rows"]),
                    "l_median": round(float(row["l_median"]), 2),
                    "b_median": round(float(row["b_median"]), 2)
                }
                for index, row in summary.head(15).iterrows()
            ]
        }
    }

    targets = list(priority_regions) + sorted(
        {region for values in controls.values() for region in values}
    )

    for region in targets:

        subset = frame[frame["region"] == region]

        entry = {
            "rows": int(len(subset)),
            "role": "priority" if region in priority_regions else "control",
            "histograms": {
                name: histogram(subset[name].to_numpy(dtype=float), bins)
                for name, (bins, _unit) in BIN_SPECS.items()
            },
            "concentration": concentration(frame, region),
            "kinematics": kinematics(frame, region),
            "parallax_zero": parallax_zero_fraction(frame, region),
            "missing": {
                column: round(float(subset[column].isna().mean()), 6)
                for column in ("ruwe", "astrometric_excess_noise", "bp_rp",
                               "radial_velocity", "pmra")
            }
        }

        payload["regions"][str(region)] = entry

    # Cartes globales et cartes par region prioritaire, conservees en binaire.
    equatorial, galactic = sky_maps(frame)
    hr = hr_diagram(frame)

    maps = {
        "catalogue": {
            "equatorial": equatorial,
            "galactic": galactic,
            "hr": hr
        }
    }

    for region in priority_regions:

        equatorial_region, galactic_region = sky_maps(frame, region)

        maps[f"region_{region}"] = {
            "equatorial": equatorial_region,
            "galactic": galactic_region,
            "hr": hr_diagram(frame, region)
        }

    arrays = {}

    for name, block in maps.items():

        arrays[f"{name}_equatorial"] = block["equatorial"]
        arrays[f"{name}_galactic"] = block["galactic"]
        arrays[f"{name}_hr"] = block["hr"]

    np.savez_compressed(WORK_ROOT / "density_maps.npz", **arrays)

    summary_path = WORK_ROOT / "region_summary.parquet"
    summary.to_parquet(summary_path)

    payload["summary_path"] = str(summary_path)
    payload["maps_path"] = str(WORK_ROOT / "density_maps.npz")
    payload["cells_deg"] = CELL_DEG
    payload["generated_utc"] = utc_now()

    output = RESULTS_ROOT / "regions.json"
    output.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    print(json.dumps(payload["descriptions"], indent=2, ensure_ascii=False)[:3000])
    print(f"preuves: {output}")

    return payload
