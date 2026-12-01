
import argparse

from config.settings import DATA_DIR, RAW_DIR
from src.catalogs.gaia import fetch_nearby_stars, COLUMNS
from src.science.coordinates import compute_coordinates
from src.visualization.map3d import show_map
from src.storage.cache import (
    save_cache,
    load_cache,
    cleanup_acquisition_temporary_files
)
from src.storage.cache_keys import radius_key
from config.settings import GAIA_CATALOGUE_PREFIX
from src.storage.acquisition_lock import (
    acquisition_lock,
    AcquisitionAlreadyRunningError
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

    mode = "full_sky" if args.full_sky else "sample"

    output = RAW_DIR / (
    f"{GAIA_CATALOGUE_PREFIX}_{mode}_"
    f"{radius_key(args.radius)}pc.parquet"
)

    print("=== GAIA EXPLORER ===")
    print(f"Stockage local : {DATA_DIR}")
    print(f"Mode : {mode}")
    print(f"Rayon : {args.radius:g} pc")
    print(f"Hors ligne : {args.offline}")

    if args.offline:
        print("\nChargement du catalogue local...")
        print(f"Fichier : {output}")

        stars = load_cache(output, COLUMNS)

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

            with acquisition_lock():

                removed = cleanup_acquisition_temporary_files()

                if removed:
                    print(
                        f"Fichiers temporaires orphelins "
                        f"supprimes : {removed}"
                    )

                stars = fetch_nearby_stars(

                    limit=10000,

                    radius_pc=args.radius,

                    full_sky=args.full_sky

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
