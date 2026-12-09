"""Measure candidate criteria for an experimental Source Environment profile.

The Source Environment population is 56.93 % of the catalogue and is excluded
from every filtered profile, because the visibility-period criterion removes
it. This tool measures what a few candidate criteria would keep, and what they
would do to the dense cells, so the proposal rests on numbers instead of
intuition.

It changes no profile: ``config/profiles.py`` is not touched, and the proposal
is a document until the owner validates it.

    .venv/Scripts/python.exe tools/propose_source_environment_profile.py

Writes ``<DATA_DIR>/audits/dr4_source_environment/report.json``.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from config.settings import DATA_DIR
from src.science.audit import cell_counts, healpix_cell

DEFAULT_OUTPUT = Path(DATA_DIR) / "audits" / "dr4_source_environment"

CATALOGUE = Path(DATA_DIR) / "DR4" / "raw" / "gaia_dr4_full_sky_100pc.parquet"

ENRICHMENT = Path(DATA_DIR) / "DR4" / "enrichment" / "acq02" / (
    "gaia_dr4_astrometry_origin.parquet"
)

COLUMNS = [
    "source_id", "parallax", "parallax_error", "phot_g_mean_mag", "bp_rp",
    "visibility_periods_used", "ruwe"
]

LEVEL = 5

ENVIRONMENT = "gaia_source_environment"

#: Candidate criteria. Each one is a name and a predicate on the frame.
CANDIDATES = (
    ("raw", lambda frame: np.ones(len(frame), dtype=bool)),
    ("snr10", lambda frame: frame["parallax_over_error"] >= 10.0),
    ("snr20", lambda frame: frame["parallax_over_error"] >= 20.0),
    ("snr10_g20", lambda frame: (
        (frame["parallax_over_error"] >= 10.0)
        & (frame["phot_g_mean_mag"] <= 20.0)
    )),
    ("snr20_g20", lambda frame: (
        (frame["parallax_over_error"] >= 20.0)
        & (frame["phot_g_mean_mag"] <= 20.0)
    )),
    ("vpu10", lambda frame: frame["visibility_periods_used"] >= 10)
)


def top(counts, number=30):

    order = np.argsort(-counts, kind="stable")

    return [int(cell) for cell in order[:number] if counts[cell] > 0]


def run(args) -> int:

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    frame = pq.read_table(args.catalogue, columns=COLUMNS).to_pandas()

    origin = pq.read_table(
        args.enrichment, columns=["source_id", "astrometry_origin"]
    ).to_pandas()

    frame = frame.merge(origin, on="source_id", how="left", validate="one_to_one")

    frame["parallax_over_error"] = (
        frame["parallax"] / frame["parallax_error"]
    )

    cells = healpix_cell(frame["source_id"].to_numpy(), LEVEL)

    environment = frame[frame["astrometry_origin"] == ENVIRONMENT].reset_index(
        drop=True
    )

    environment_cells = cells[
        (frame["astrometry_origin"] == ENVIRONMENT).to_numpy()
    ]

    reference = set(top(cell_counts(cells, LEVEL)))

    rows = []

    for name, predicate in CANDIDATES:

        mask = np.asarray(predicate(environment), dtype=bool)

        kept = environment.loc[mask]

        counts = cell_counts(environment_cells[mask], LEVEL)

        ranking = top(counts)

        distance = 1000.0 / kept["parallax"].to_numpy(dtype=float)

        entry = {
            "criterion": name,
            "kept": int(len(kept)),
            "share_of_catalogue": round(len(kept) / len(frame), 6),
            "share_of_environment": round(len(kept) / len(environment), 6),
            "g_median": round(float(kept["phot_g_mean_mag"].median()), 3)
            if len(kept) else None,
            "parallax_over_error_median": round(
                float(kept["parallax_over_error"].median()), 3
            ) if len(kept) else None,
            "distance_median_pc": round(float(np.median(distance)), 3)
            if len(kept) else None,
            "bp_rp_published": round(float(kept["bp_rp"].notna().mean()), 6)
            if len(kept) else None,
            "densest_cell": ranking[0] if ranking else None,
            "densest_count": int(counts[ranking[0]]) if ranking else None,
            "median_cell": float(np.median(counts[counts > 0]))
            if (counts > 0).any() else None,
            "top30_shared_with_all": len(set(ranking) & reference),
            "top30_jaccard": round(
                len(set(ranking) & reference)
                / len(set(ranking) | reference), 4
            ) if ranking else None
        }

        rows.append(entry)

        print(
            f"{name:10s} kept {entry['kept']:8d} "
            f"({entry['share_of_catalogue'] * 100:5.2f} %) "
            f"G {entry['g_median']} plx/e {entry['parallax_over_error_median']} "
            f"densest {entry['densest_cell']} ({entry['densest_count']}) "
            f"jaccard {entry['top30_jaccard']}"
        )

    report = {
        "population": ENVIRONMENT,
        "population_count": int(len(environment)),
        "catalogue_count": int(len(frame)),
        "level": LEVEL,
        "candidates": rows,
        "note": (
            "Mesures seules. Aucun seuil n'est ajoute a config/profiles.py et "
            "aucun profil public n'est modifie."
        )
    }

    (output / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )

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
