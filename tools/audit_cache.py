"""Audit scientifique du cache HEALPix local.

Verifie, pour chaque region mise en cache, que les sources respectent le
schema Gaia DR3 attendu, la selection scientifique (parallaxe, rapport
signal/bruit) et l'appartenance au pixel HEALPix declare par le chemin.

Proprietes :
- lecture seule : aucun fichier n'est ecrit, modifie ou supprime ;
- aucun acces reseau ;
- les fichiers `.split` (regions subdivisees) sont ignores, seuls les
  `*.parquet` terminaux sont audites.

Usage :
    python -m tools.audit_cache
    python -m tools.audit_cache --data-dir D:/astronomy/gaia
    python -m tools.audit_cache --quiet

Code de sortie : 0 si toutes les regions sont valides, 1 sinon.
"""

import argparse
import sys
from time import perf_counter
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd

from config.settings import CACHE_DIR, GAIA_CATALOGUE_PREFIX
from src.science.validation import validate_region


def cache_root_for(data_dir):
    """Racine du cache Gaia pour un dossier de donnees donne."""

    return Path(data_dir) / "cache" / GAIA_CATALOGUE_PREFIX


def parse_region_path(path):
    """Extrait (niveau, pixel, rayon) du chemin d'une region.

    Leve ValueError si la disposition ne correspond pas a la convention
    `level_<n>/radius_<r>_snr10_limit_<k>/pixel_<p>`.parquet`.
    """

    level = int(path.parent.parent.name.split("_")[1])
    radius = float(path.parent.name.split("_")[1])
    pixel = int(path.stem.split("_")[1])

    return level, pixel, radius


def audit_cache(cache_root, quiet=False, stream=sys.stdout):
    """Audite toutes les regions et retourne un resume.

    Le resume contient le nombre de fichiers examines, valides et invalides,
    le total d'enregistrements, le nombre de sources uniques et la liste des
    anomalies (chemin, message). Rien n'est ecrit sur disque.
    """

    root = Path(cache_root)

    files = sorted(root.rglob("*.parquet"))

    summary = {
        "cache_root": str(root),
        "files": len(files),
        "valid": 0,
        "invalid": 0,
        "records": 0,
        "unique_sources": 0,
        "errors": [],
        "elapsed_s": 0.0
    }

    start = perf_counter()

    unique_ids = set()

    for index, path in enumerate(files, start=1):

        try:

            level, pixel, radius = parse_region_path(path)

            stars = pd.read_parquet(path)

            validate_region(stars, pixel, level, radius)

            summary["valid"] += 1
            summary["records"] += len(stars)

            unique_ids.update(stars["source_id"])

            if not quiet:

                print(
                    f"[{index}/{len(files)}] VALIDE | "
                    f"Niveau {level} | "
                    f"Pixel {pixel} | "
                    f"{len(stars)} sources",
                    file=stream,
                    flush=True
                )

        except Exception as error:

            summary["invalid"] += 1

            summary["errors"].append(
                (str(path), str(error))
            )

            if not quiet:

                print(
                    f"[{index}/{len(files)}] INVALIDE | "
                    f"{path.name} | {error}",
                    file=stream,
                    flush=True
                )

    summary["unique_sources"] = len(unique_ids)
    summary["elapsed_s"] = perf_counter() - start

    return summary


def report(summary, stream=sys.stdout):
    """Affiche le bilan d'un audit."""

    print("\n=== BILAN SCIENTIFIQUE ===", file=stream)

    print(f"Racine du cache : {summary['cache_root']}", file=stream)
    print(f"Fichiers examines : {summary['files']}", file=stream)
    print(f"Fichiers valides : {summary['valid']}", file=stream)
    print(f"Fichiers invalides : {summary['invalid']}", file=stream)
    print(f"Enregistrements valides : {summary['records']}", file=stream)
    print(f"Sources uniques : {summary['unique_sources']}", file=stream)
    print(f"Duree : {summary['elapsed_s']:.2f} s", file=stream)

    if summary["errors"]:

        print("\n=== ANOMALIES DETECTEES ===", file=stream)

        for path, error in summary["errors"]:
            print(f"{path} : {error}", file=stream)

    elif summary["files"]:

        print("\n=== AUDIT REUSSI ===", file=stream)
        print(
            "Toutes les regions examinees respectent "
            "les controles scientifiques.",
            file=stream
        )

    else:

        print(
            "\nAucun fichier Gaia trouve a cet emplacement.",
            file=stream
        )


def build_parser():

    parser = argparse.ArgumentParser(
        description=(
            "Audit scientifique en lecture seule du cache HEALPix local."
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
        "--quiet",
        action="store_true",
        help="N'affiche que le bilan, pas le detail region par region"
    )

    return parser


def main(argv=None):

    args = build_parser().parse_args(argv)

    cache_root = (
        cache_root_for(args.data_dir)
        if args.data_dir is not None
        else Path(CACHE_DIR) / GAIA_CATALOGUE_PREFIX
    )

    if not cache_root.is_dir():

        print(
            f"Cache introuvable : {cache_root}",
            file=sys.stderr
        )

        return 2

    summary = audit_cache(cache_root, quiet=args.quiet)

    report(summary)

    if summary["invalid"] or not summary["files"]:
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
