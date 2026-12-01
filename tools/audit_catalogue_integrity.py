"""Audit d'integrite independant du catalogue local.

Reconstruit le catalogue final a partir des regions HEALPix mises en cache,
verifie la couverture angulaire exacte, puis compare le resultat au fichier
`raw/` colonne par colonne.

Cet audit est volontairement independant du code d'acquisition : il redecoupe
les identifiants a la main, recalcule la couverture avec des fractions
exactes et n'appelle aucune fonction de selection du projet.

Proprietes :
- lecture seule : aucun fichier n'est ecrit, modifie ou supprime ;
- aucun acces reseau ;
- les regions subdivisees (`.split`) sont explorees recursivement, les
  regions terminales sont lues.

Portee : etablit l'integrite locale du catalogue et de son cache. Il ne
demontre ni l'exhaustivite distante ni la fiabilite astrophysique.

Usage :
    python -m tools.audit_catalogue_integrity
    python -m tools.audit_catalogue_integrity --data-dir D:/gaia
    python -m tools.audit_catalogue_integrity --expected-count 372226

Code de sortie : 0 si l'audit passe, 1 s'il echoue, 2 si les entrees manquent.
"""

import argparse
import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path
from time import perf_counter

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from config.settings import GAIA_CATALOGUE_PREFIX
from src.storage.cache_keys import radius_key

COLUMNS = [
    "source_id",
    "ra",
    "dec",
    "parallax",
    "parallax_error",
    "pmra",
    "pmdec",
    "radial_velocity",
    "phot_g_mean_mag",
    "bp_rp"
]

MINIMUM_SNR = 10


class AuditFailure(RuntimeError):
    """Echec d'un controle : le rapport doit le signaler sans trace technique."""


def require(condition, message):

    if not condition:
        raise AuditFailure(message)


class CatalogueAudit:

    def __init__(
        self,
        data_dir,
        initial_level=2,
        max_level=8,
        radius_pc=100,
        limit=10000,
        expected_count=None,
        catalogue=None,
        stream=sys.stdout
    ):

        self.data_dir = Path(data_dir)

        self.cache_root = (
            self.data_dir / "cache" / GAIA_CATALOGUE_PREFIX
        )

        self.catalogue = (
            Path(catalogue)
            if catalogue is not None
            else self.data_dir
            / "raw"
            / f"{GAIA_CATALOGUE_PREFIX}_full_sky_100pc.parquet"
        )

        self.initial_level = int(initial_level)
        self.max_level = int(max_level)
        self.radius_pc = float(radius_pc)
        self.limit = int(limit)
        self.expected_count = (
            None if expected_count is None else int(expected_count)
        )

        self.stream = stream

        self.minimum_parallax = 1000.0 / self.radius_pc

        self.region_directory = (
            f"radius_{radius_key(self.radius_pc)}"
            f"_snr{MINIMUM_SNR}_limit_{self.limit}"
        )

        require(
            0 <= self.initial_level <= self.max_level,
            "Niveaux HEALPix incoherents"
        )

        self.selected = []
        self.regions = []
        self.splits = []
        self.used_paths = set()

    def region_path(self, level, pixel):

        return (
            self.cache_root
            / f"level_{level}"
            / self.region_directory
            / f"pixel_{pixel:05d}.parquet"
        )

    def validate_table(self, table, label):

        require(
            len(table.columns) == len(COLUMNS)
            and set(table.columns) == set(COLUMNS),
            f"{label} : schema incorrect"
        )

        ids = table["source_id"]

        require(
            pd.api.types.is_integer_dtype(ids.dtype),
            f"{label} : identifiants non entiers"
        )

        require(not ids.isna().any(), f"{label} : identifiants manquants")

        require(
            not ids.duplicated().any(),
            f"{label} : identifiants dupliques"
        )

        require(not (ids < 0).any(), f"{label} : identifiants negatifs")

        for column in COLUMNS[1:]:

            require(
                pd.api.types.is_numeric_dtype(table[column].dtype),
                f"{label} : type non numerique : {column}"
            )

            values = table[column].to_numpy(
                dtype=np.float64,
                na_value=np.nan
            )

            require(
                not np.isinf(values).any(),
                f"{label} : valeurs infinies : {column}"
            )

        ra = table["ra"].to_numpy(dtype=np.float64)
        dec = table["dec"].to_numpy(dtype=np.float64)
        parallax = table["parallax"].to_numpy(dtype=np.float64)
        error = table["parallax_error"].to_numpy(dtype=np.float64)

        require(
            np.all(np.isfinite(ra) & (ra >= 0) & (ra < 360)),
            f"{label} : ascension droite invalide"
        )

        require(
            np.all(np.isfinite(dec) & (dec >= -90) & (dec <= 90)),
            f"{label} : declinaison invalide"
        )

        require(
            np.all(
                np.isfinite(parallax)
                & (parallax >= self.minimum_parallax - 1e-8)
            ),
            f"{label} : parallaxe hors selection"
        )

        require(
            np.all(np.isfinite(error) & (error > 0)),
            f"{label} : erreur de parallaxe invalide"
        )

        snr = parallax / error

        require(
            np.all(np.isfinite(snr) & (snr >= MINIMUM_SNR - 1e-5)),
            f"{label} : rapport signal/bruit insuffisant"
        )

    def reconstruct_region(self, level, pixel):

        require(
            0 <= level <= self.max_level,
            "Niveau HEALPix invalide"
        )

        require(
            0 <= pixel < 12 * 4 ** level,
            "Pixel HEALPix invalide"
        )

        path = self.region_path(level, pixel)

        if path.is_file():

            table = pd.read_parquet(path)

            self.validate_table(table, str(path))

            require(
                len(table) < self.limit,
                f"Cache potentiellement tronque : {path}"
            )

            ids = table["source_id"].to_numpy(dtype=np.int64)

            decoded_pixels = ids >> (59 - 2 * level)

            require(
                np.all(decoded_pixels == pixel),
                f"Sources hors region : {path}"
            )

            require(
                path not in self.used_paths,
                f"Cache utilise deux fois : {path}"
            )

            self.used_paths.add(path)

            self.selected.append(table[COLUMNS])

            self.regions.append({
                "level": level,
                "pixel": pixel,
                "count": len(table)
            })

            return len(table)

        require(
            level < self.max_level,
            f"Region manquante au niveau maximal : {pixel}"
        )

        self.splits.append((level, pixel))

        total = 0

        for child in range(4):

            total += self.reconstruct_region(
                level + 1,
                4 * pixel + child
            )

        return total

    def verify_partition(self):

        intervals = []

        for region in self.regions:

            level = region["level"]
            pixel = region["pixel"]

            factor = 4 ** (self.max_level - level)

            intervals.append((
                pixel * factor,
                (pixel + 1) * factor
            ))

        intervals.sort()

        cursor = 0

        for start, end in intervals:

            require(
                start == cursor,
                f"Trou ou chevauchement : {cursor} -> {start}"
            )

            cursor = end

        require(
            cursor == 12 * 4 ** self.max_level,
            "Couverture angulaire incomplete"
        )

        coverage = sum(
            (
                Fraction(1, 12 * 4 ** region["level"])
                for region in self.regions
            ),
            Fraction(0)
        )

        require(coverage == Fraction(1), f"Couverture incorrecte : {coverage}")

        return coverage

    def compare_catalogues(self, reconstructed, original):

        self.validate_table(reconstructed, "Catalogue reconstruit")

        self.validate_table(original, "Catalogue original")

        ids_reconstructed = pd.Index(reconstructed["source_id"])
        ids_original = pd.Index(original["source_id"])

        missing = ids_reconstructed.difference(ids_original)
        extra = ids_original.difference(ids_reconstructed)

        print(f"Sources manquantes : {len(missing)}", file=self.stream)
        print(f"Sources supplementaires : {len(extra)}", file=self.stream)

        require(
            len(missing) == 0 and len(extra) == 0,
            "Ensembles d'identifiants differents"
        )

        left = (
            reconstructed[COLUMNS]
            .sort_values("source_id")
            .reset_index(drop=True)
        )

        right = (
            original[COLUMNS]
            .sort_values("source_id")
            .reset_index(drop=True)
        )

        failures = 0

        print("\nCOMPARAISON DES COLONNES", file=self.stream)

        for column in COLUMNS:

            try:

                pd.testing.assert_series_equal(
                    left[column],
                    right[column],
                    check_dtype=True,
                    check_exact=True
                )

                print(f"{column:22s} : IDENTIQUE", file=self.stream)

            except AssertionError as error:

                failures += 1

                print(f"{column:22s} : DIFFERENCE", file=self.stream)
                print(str(error)[:1500], file=self.stream)

        require(failures == 0, f"{failures} colonnes non conformes")

        same_order = reconstructed["source_id"].equals(
            original["source_id"].reset_index(drop=True)
        )

        print(
            f"\nOrdre original conserve : {same_order}",
            file=self.stream
        )

        return same_order

    def run(self):

        start = perf_counter()

        self.selected.clear()
        self.regions.clear()
        self.splits.clear()
        self.used_paths.clear()

        stream = self.stream

        print("=== AUDIT INDEPENDANT D'INTEGRITE ===", file=stream)
        print(f"Racine : {self.data_dir}", file=stream)
        print(f"Catalogue : {self.catalogue}", file=stream)
        print(f"Rayon nominal : {self.radius_pc:g} pc", file=stream)
        print(f"Rapport signal/bruit minimal : {MINIMUM_SNR}", file=stream)
        print("Mode : lecture seule, sans reseau\n", file=stream)

        require(self.catalogue.is_file(), "Catalogue final introuvable")

        root_count = 12 * 4 ** self.initial_level

        root_counts = []

        for pixel in range(root_count):

            count = self.reconstruct_region(self.initial_level, pixel)

            root_counts.append(count)

            print(
                f"[{pixel + 1:3d}/{root_count}] "
                f"Pixel {pixel:3d} : {count:6d} sources",
                file=stream,
                flush=True
            )

        coverage = self.verify_partition()

        reconstructed = pd.concat(self.selected, ignore_index=True)

        original = pd.read_parquet(self.catalogue)

        print("\n=== COUVERTURE HEALPIX ===", file=stream)
        print(f"Regions initiales : {root_count}", file=stream)
        print(f"Regions subdivisees : {len(self.splits)}", file=stream)
        print(f"Regions terminales : {len(self.regions)}", file=stream)
        print(f"Couverture exacte : {coverage}", file=stream)
        print(f"Couverture : {float(coverage) * 100:.6f} %", file=stream)

        print("\nRepartition par niveau :", file=stream)

        levels = Counter(region["level"] for region in self.regions)

        for level, count in sorted(levels.items()):
            print(f"Niveau {level} : {count} regions", file=stream)

        print("\n=== COMPARAISON DU CATALOGUE ===", file=stream)
        print(f"Sources reconstruites : {len(reconstructed)}", file=stream)
        print(f"Sources originales : {len(original)}", file=stream)

        if self.expected_count is not None:

            require(
                len(original) == self.expected_count,
                "Nombre de sources different du nombre attendu"
            )

            require(
                len(reconstructed) == self.expected_count,
                "Nombre de sources reconstruites incorrect"
            )

        same_order = self.compare_catalogues(reconstructed, original)

        print("\n=== STATISTIQUES COMPLEMENTAIRES ===", file=stream)
        print(
            "Doublons :",
            original["source_id"].duplicated().sum(),
            file=stream
        )
        print(
            "Parallaxe minimale :",
            original["parallax"].min(),
            file=stream
        )
        print(
            "SNR minimal :",
            (original["parallax"] / original["parallax_error"]).min(),
            file=stream
        )

        all_cache_paths = set(self.cache_root.rglob("*.parquet"))

        print(f"Caches utilises : {len(self.used_paths)}", file=stream)
        print(
            "Caches non utilises :",
            len(all_cache_paths - self.used_paths),
            file=stream
        )

        print("\nRegions initiales les plus peuplees :", file=stream)

        ranked = sorted(
            enumerate(root_counts),
            key=lambda item: item[1],
            reverse=True
        )

        for pixel, count in ranked[:10]:
            print(f"Pixel {pixel:3d} : {count:6d} sources", file=stream)

        print(f"\nDuree : {perf_counter() - start:.2f} s", file=stream)

        if not same_order:
            print("RESERVE : ordre des sources different.", file=stream)

        print("\nINTEGRITE LOCALE VALIDEE", file=stream)
        print(
            "Exhaustivite distante et fiabilite astrophysique "
            "non demontrees par cet audit.",
            file=stream
        )

        return 0


def build_parser():

    parser = argparse.ArgumentParser(
        description=(
            "Audit independant, en lecture seule, de l'integrite du catalogue "
            "et de son cache HEALPix."
        )
    )

    parser.add_argument(
        "--data-dir",
        default=None,
        help=(
            "Racine de stockage (defaut : configuration du projet, "
            "GAIA_DATA_DIR ou l'emplacement historique)"
        )
    )

    parser.add_argument(
        "--catalogue",
        default=None,
        help="Chemin explicite du catalogue Parquet a auditer"
    )

    parser.add_argument(
        "--initial-level",
        type=int,
        default=2,
        help="Niveau HEALPix des regions racines (defaut : 2)"
    )

    parser.add_argument(
        "--max-level",
        type=int,
        default=8,
        help="Niveau HEALPix maximal autorise (defaut : 8)"
    )

    parser.add_argument(
        "--radius",
        type=float,
        default=100,
        help="Rayon nominal en parsecs, utilise pour la selection (defaut : 100)"
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=10000,
        help="Plafond de lignes par region (defaut : 10000)"
    )

    parser.add_argument(
        "--expected-count",
        type=int,
        default=None,
        help=(
            "Nombre de sources attendu ; omis, la comparaison de comptage "
            "n'est pas effectuee"
        )
    )

    return parser


def main(argv=None):

    args = build_parser().parse_args(argv)

    if args.data_dir is None:

        from config.settings import DATA_DIR

        data_dir = DATA_DIR

    else:

        data_dir = Path(args.data_dir)

    try:

        audit = CatalogueAudit(
            data_dir,
            initial_level=args.initial_level,
            max_level=args.max_level,
            radius_pc=args.radius,
            limit=args.limit,
            expected_count=args.expected_count,
            catalogue=args.catalogue
        )

    except AuditFailure as error:

        print(f"Parametres invalides : {error}", file=sys.stderr)

        return 2

    try:

        return audit.run()

    except AuditFailure as error:

        print(f"\nAUDIT EN ECHEC : {error}", file=sys.stderr)

        return 1


if __name__ == "__main__":
    raise SystemExit(main())
