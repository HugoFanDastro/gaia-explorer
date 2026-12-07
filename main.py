import argparse
from pathlib import Path
from types import SimpleNamespace

from config.releases import get_release
from config.settings import DATA_DIR, RAW_DIR, GAIA_CATALOGUE_PREFIX
from src.catalogs.gaia import fetch_nearby_stars, COLUMNS
from src.science.coordinates import compute_coordinates
from src.visualization.map3d import show_map
from src.storage.cache import (
    save_cache,
    load_cache,
    cleanup_acquisition_temporary_files
)
from src.storage.cache_keys import radius_key
from src.storage.acquisition_lock import (
    acquisition_lock,
    AcquisitionAlreadyRunningError
)

def resolve_release(name):
    """Release demandee, avec ses propres repertoires.

    DR3 conserve les constantes historiques du module : la production et les
    appelants existants ne changent pas de chemin, et l'espace DR4 reste
    entierement separe (``DATA_DIR / "DR4"``).
    """

    release = get_release(name)

    if release.name != "DR3":

        release.ensure_directories()

        return release

    data_dir = Path(DATA_DIR)

    return SimpleNamespace(
        name=release.name,
        source_table=release.source_table,
        catalogue_prefix=GAIA_CATALOGUE_PREFIX,
        columns=release.columns,
        data_dir=data_dir,
        raw_dir=Path(RAW_DIR),
        cache_dir=data_dir / "cache",
        lock_path=data_dir / "acquisition.lock",
        ensure_directories=lambda: None
    )


def main():
    parser = argparse.ArgumentParser(description="GAIA Explorer")

    parser.add_argument(
        "--full-sky",
        action="store_true",
        help="Selection du ciel entier"
    )

    parser.add_argument(
        "--radius",
        type=float,
        default=100,
        help="Rayon de selection en parsecs"
    )

    parser.add_argument(
        "--release",
        default="DR3",
        choices=["DR3", "DR4"],
        help="Release Gaia a acquerir (DR3 par defaut)"
    )

    parser.add_argument(
        "--no-map",
        action="store_true",
        help="Ne pas ouvrir la carte 3D"
    )

    parser.add_argument(
        "--offline",
        action="store_true",
        help="Charger uniquement le catalogue local"
    )

    args = parser.parse_args()

    if not 0 < args.radius < float("inf"):
        parser.error("Le rayon doit etre fini et positif.")

    release = resolve_release(args.release)

    mode = "full_sky" if args.full_sky else "sample"

    output = release.raw_dir / (
        f"{release.catalogue_prefix}_{mode}_"
        f"{radius_key(args.radius)}pc.parquet"
    )

    print("=== GAIA EXPLORER ===")
    print(f"Release : {release.name} ({release.source_table})")
    print(f"Stockage local : {release.data_dir}")
    print(f"Mode : {mode}")
    print(f"Rayon : {args.radius:g} pc")
    print(f"Hors ligne : {args.offline}")

    if args.offline:
        print("\nChargement du catalogue local...")
        print(f"Fichier : {output}")

        stars = load_cache(output, release.columns)

        if stars is None:
            parser.exit(
                1,
                "ERREUR : catalogue local absent ou invalide.\n"
                "Aucun telechargement ne sera effectue.\n"
            )

        print(f"Sources chargees : {len(stars)}")
        print("Aucune acquisition reseau effectuee.")


    else:

        try:

            with acquisition_lock(release.lock_path):

                removed = cleanup_acquisition_temporary_files(
                    raw_dir=release.raw_dir,
                    cache_dir=release.cache_dir,
                    prefix=release.catalogue_prefix
                )

                if removed:
                    print(
                        f"Fichiers temporaires orphelins "
                        f"supprimes : {removed}"
                    )

                stars = fetch_nearby_stars(

                    limit=10000,

                    radius_pc=args.radius,

                    full_sky=args.full_sky,

                    release=release

                )

                save_cache(stars, output)

                print(f"\nCatalogue sauvegarde : {output}")


        except AcquisitionAlreadyRunningError as error:

            parser.exit(

                1,

                f"ERREUR : {error}\n"

            )

    if args.no_map:
        print("Operation terminee.")
        return

    print("\nCalcul des coordonnees 3D...")

    stars = compute_coordinates(stars)

    print(f"Sources affichables : {len(stars)}")
    print("Ouverture de la carte 3D...")

    show_map(stars)


if __name__ == "__main__":
    main()
