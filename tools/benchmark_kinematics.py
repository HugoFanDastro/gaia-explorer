"""Mesure locale de la couche cinematique sur le catalogue.

Charge le catalogue local, reconstruit les coordonnees cartesiennes, calcule
les vitesses, propage les positions et affiche les statistiques de
disponibilite ainsi que quelques etoiles de reference connues.

Proprietes :
- lecture seule : le catalogue n'est jamais modifie ;
- aucun acces reseau : aucune requete TAP ni SIMBAD ;
- les durees affichees sont des mesures sur la machine courante, pas une
  performance garantie.

Usage :
    python -m tools.benchmark_kinematics
    python -m tools.benchmark_kinematics --catalogue D:/gaia/raw/mon.parquet

Code de sortie : 0 si le calcul aboutit, 2 si le catalogue est absent.
"""

import argparse
import sys
from pathlib import Path
from time import perf_counter

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np

from config.settings import RAW_DIR, GAIA_CATALOGUE_PREFIX
from src.storage.cache import load_cache
from src.catalogs.gaia import COLUMNS
from src.science.coordinates import compute_coordinates
from src.science.kinematics import (
    compute_kinematics,
    propagate_positions,
    compute_closest_approach,
    MOTION_COMPLETE,
    MOTION_PARTIAL,
    MOTION_UNAVAILABLE
)

# Etoiles proches dont les identifiants Gaia DR3 sont publics.
REFERENCE_STARS = {
    5853498713190525696: "Proxima Centauri",
    4472832130942575872: "Etoile de Barnard",
    3796072592206250624: "Ross 128"
}


def default_catalogue_path():
    return Path(RAW_DIR) / f"{GAIA_CATALOGUE_PREFIX}_full_sky_100pc.parquet"


def benchmark(catalogue_path, stream=sys.stdout):
    """Execute la chaine cinematique et retourne un resume chiffre."""

    start = perf_counter()

    stars = load_cache(catalogue_path, COLUMNS)

    if stars is None:
        raise FileNotFoundError(
            f"Catalogue absent ou invalide : {catalogue_path}"
        )

    stars = compute_coordinates(stars)

    print(f"Sources chargees : {len(stars):,}", file=stream)

    kinematics_start = perf_counter()

    stars = compute_kinematics(stars)

    elapsed = perf_counter() - kinematics_start

    print(f"Calcul cinematique : {elapsed:.3f} s", file=stream)

    print("\n--- DISPONIBILITE ---", file=stream)

    categories = [
        (MOTION_COMPLETE, "Cinematique complete"),
        (MOTION_PARTIAL, "Cinematique partielle"),
        (MOTION_UNAVAILABLE, "Cinematique indisponible")
    ]

    counts = {}

    for status, label in categories:

        count = int((stars["motion_status"] == status).sum())

        counts[status] = count

        percent = count / len(stars) * 100

        print(
            f"{label} : {count:,} ({percent:.2f} %)",
            file=stream
        )

    complete = stars.loc[stars["motion_status"] == MOTION_COMPLETE]

    print("\n--- VITESSES COMPLETES ---", file=stream)

    if len(complete) > 0:

        speeds = complete["speed_km_s"].to_numpy()

        for percentile in (0, 50, 90, 99, 100):

            value = np.percentile(speeds, percentile)

            print(
                f"Percentile {percentile:3d} : {value:.3f} km/s",
                file=stream
            )

    print("\n--- PROPAGATION ---", file=stream)

    for years in (-100000, 0, 100000):

        t0 = perf_counter()

        positions = propagate_positions(stars, years)

        elapsed = perf_counter() - t0

        print(
            f"Epoque relative {years:+d} ans : "
            f"{len(positions):,} positions, "
            f"{elapsed:.3f} s, "
            f"finies = {np.isfinite(positions).all()}",
            file=stream
        )

    print("\n--- ETOILES DE REFERENCE ---", file=stream)

    for source_id, name in REFERENCE_STARS.items():

        matches = stars.loc[stars["source_id"] == source_id]

        if matches.empty:

            print(f"\n{name} : absente du catalogue", file=stream)

            continue

        star = matches.iloc[0]

        print(f"\n{name}", file=stream)
        print(f"Distance : {star['distance_pc']:.6f} pc", file=stream)
        print(f"Statut : {star['motion_status']}", file=stream)
        print(f"Vitesse : {star['speed_km_s']:.3f} km/s", file=stream)

        if star["motion_status"] != MOTION_COMPLETE:

            print(
                "Rapprochement non calcule : cinematique incomplete.",
                file=stream
            )

            continue

        result = compute_closest_approach(
            [star["x"], star["y"], star["z"]],
            [star["vx_pc_year"], star["vy_pc_year"], star["vz_pc_year"]]
        )

        if result is None:

            print("Vitesse nulle.", file=stream)

            continue

        print(
            f"Passage au plus pres : {result['delta_years']:+.1f} ans",
            file=stream
        )

        print(
            f"Distance minimale : {result['distance_pc']:.6f} pc",
            file=stream
        )

        print(
            "Dans la plage de simulation : "
            f"{result['within_simulation_range']}",
            file=stream
        )

    print(
        f"\nDuree totale : {perf_counter() - start:.3f} s",
        file=stream
    )

    return {
        "sources": len(stars),
        "motion_counts": counts,
        "kinematics_s": elapsed
    }


def build_parser():

    parser = argparse.ArgumentParser(
        description=(
            "Mesure locale, en lecture seule, de la chaine cinematique."
        )
    )

    parser.add_argument(
        "--catalogue",
        default=None,
        help=(
            "Chemin du catalogue Parquet "
            "(defaut : <data-dir>/raw/gaia_dr3_full_sky_100pc.parquet)"
        )
    )

    return parser


def main(argv=None):

    args = build_parser().parse_args(argv)

    path = (
        Path(args.catalogue)
        if args.catalogue is not None
        else default_catalogue_path()
    )

    if not path.is_file():

        print(f"Catalogue introuvable : {path}", file=sys.stderr)

        return 2

    benchmark(path)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
