"""Manifeste verifie d'une release Gaia (lecture seule).

Usage :
    python -m tools.obs_manifest --release DR4
    python -m tools.obs_manifest --release DR4 --no-hash --quiet
    python -m tools.obs_manifest --release DR3 --data-dir D:/gaia

Ecrit un fichier JSON sous ``<DATA_DIR>/manifests/<release>/`` et une copie
``latest.json``. Aucun fichier de donnees n'est modifie, deplace ou supprime.

Code de sortie : 0 si tous les controles structurels passent, 1 sinon.
"""

import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config.releases import get_release
from config.settings import DATA_DIR
from src.observability.manifest import build_manifest, write_manifest


def build_parser():
    parser = argparse.ArgumentParser(
        description="Manifeste non destructif du catalogue et du cache Gaia."
    )
    parser.add_argument("--release", default="DR4", choices=["DR3", "DR4"])
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Racine de stockage (defaut : configuration du projet)"
    )
    parser.add_argument(
        "--no-hash",
        action="store_true",
        help="Ne pas calculer les SHA-256 (inventaire plus rapide)"
    )
    parser.add_argument(
        "--deep",
        action="store_true",
        help=(
            "Comparer valeur par valeur les 37 colonnes du cache actif et du "
            "catalogue (lecture complete, plus lent)"
        )
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="N'affiche que le bilan"
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Imprime le manifeste complet sur la sortie standard"
    )
    return parser


def report(manifest, path, stream=sys.stdout):

    totals = manifest["totals"]
    tree = manifest["healpix_tree"]

    print("=== MANIFESTE ===", file=stream)
    print(f"Release : {manifest['release']['name']}", file=stream)
    print(f"Genere : {manifest['generated_utc']}", file=stream)
    print(f"Fichier : {path}", file=stream)
    print(f"Schema actif : {manifest['cache']['active_schema_tag']}", file=stream)
    print(f"Lignes de catalogue : {totals['catalogue_rows']}", file=stream)
    print(f"Octets de catalogue : {totals['catalogue_bytes']}", file=stream)
    print(f"Regions terminales : {totals['terminal_regions']}", file=stream)
    print(f"Regions initiales : {totals['initial_regions']}", file=stream)
    print(f"Niveau maximal : {totals['max_level']}", file=stream)
    print(
        f"Cache actif : {totals['active_cache_files']} fichiers, "
        f"{totals['active_cache_rows']} lignes",
        file=stream
    )
    print(
        f"Cache historique : {totals['historical_cache_files']} fichiers, "
        f"{totals['historical_cache_rows']} lignes",
        file=stream
    )

    failed = [check for check in manifest["checks"] if check["status"] == "failed"]

    print("\n=== CONTROLES ===", file=stream)

    for check in manifest["checks"]:
        print(
            f"[{check['status'].upper()}] {check['name']} : {check['detail']}",
            file=stream
        )

    print(
        f"\n{len(failed)} controle(s) en echec sur "
        f"{len(manifest['checks'])}",
        file=stream
    )

    if not tree["initial_regions_missing"]:
        print("Toutes les regions initiales sont couvertes.", file=stream)

    verification = manifest.get("value_verification") or {}

    if verification.get("performed"):
        print(
            "\nValeurs scientifiques : "
            f"{verification['columns_compared']} colonnes, "
            f"{len(verification['mismatched_columns'])} colonne(s) differente(s), "
            f"{len(verification['dtype_differences'])} ecart(s) de type",
            file=stream
        )
    else:
        print(
            "\nValeurs scientifiques : non verifiees "
            f"({verification.get('reason')})",
            file=stream
        )


def main(argv=None):

    args = build_parser().parse_args(argv)
    release = get_release(args.release)
    started = perf_counter()

    manifest = build_manifest(
        release,
        with_hash=not args.no_hash,
        data_dir=args.data_dir or DATA_DIR,
        deep=args.deep
    )

    path = write_manifest(manifest, data_dir=args.data_dir or DATA_DIR)
    elapsed = perf_counter() - started

    if args.json:
        print(json.dumps(manifest, ensure_ascii=False, indent=1))
    elif not args.quiet:
        report(manifest, path)
    else:
        print(f"{path} | {manifest['totals']} | {elapsed:.2f}s")

    if args.quiet:
        print(f"Duree : {elapsed:.2f}s")

    failed = [check for check in manifest["checks"] if check["status"] == "failed"]

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
