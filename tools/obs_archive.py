"""Archive les journaux d'acquisition et en extrait les faits mesurables.

Les journaux sont copies octet pour octet hors du depot, sous
``<release>/logs/archive/<UTC>/originals/``, avec leur SHA-256 ; l'extraction
structuree est ecrite dans ``extracted/``. Aucun fichier source n'est modifie,
deplace ou supprime.

Usage :
    python -m tools.obs_archive --release DR4 session1.txt session2.txt
    python -m tools.obs_archive --release DR4 --compare session1.txt
"""

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config.releases import get_release
from config.settings import DATA_DIR
from src.observability.acquisition_logs import (
    archive_logs,
    compare_with_manifest
)
from src.observability.manifest import load_manifest


def build_parser():
    parser = argparse.ArgumentParser(
        description="Archivage et extraction des journaux d'acquisition Gaia."
    )
    parser.add_argument("logs", nargs="+", help="Journaux texte a archiver")
    parser.add_argument("--release", default="DR4", choices=["DR3", "DR4"])
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--output", default=None)
    parser.add_argument(
        "--compare",
        action="store_true",
        help="Comparer les totaux extraits au manifeste verifie"
    )
    return parser


def main(argv=None):

    args = build_parser().parse_args(argv)
    release = get_release(args.release)
    data_dir = Path(args.data_dir or release.data_dir)

    paths = [Path(path) for path in args.logs]
    missing = [path for path in paths if not path.is_file()]

    if missing:
        for path in missing:
            print(f"Journal introuvable : {path}", file=sys.stderr)
        return 2

    result = archive_logs(
        paths,
        data_dir=data_dir,
        release=release.name,
        output_root=args.output
    )

    print("=== ARCHIVE ===")
    print(f"Dossier : {result['root']}")

    for entry in result["manifest"]["entries"]:
        summary = entry["summary"]

        print(f"\n{entry['original_name']} -> {entry['archived_as']}")
        print(f"  sha256 : {entry['sha256']}")
        print(f"  octets : {entry['bytes']}")
        print(f"  lignes de progression : {summary['progress_lines']}")
        print(
            f"  regions telechargees / en cache : "
            f"{summary['downloaded_regions']} / {summary['cached_regions']}"
        )
        print(
            f"  duree des telechargements : "
            f"{summary['download_seconds']:.2f} s"
        )

        if summary["mean_download_s"] is not None:
            print(
                f"  duree moyenne par region telechargee : "
                f"{summary['mean_download_s']:.2f} s"
            )

        if summary["throughput_sources_s"] is not None:
            print(
                f"  debit moyen : "
                f"{summary['throughput_sources_s']:.2f} sources/s"
            )

        print(f"  subdivisions vues : {summary['subdivisions']}")
        print(f"  erreurs journalisees : {summary['errors_logged']}")
        print(
            f"  regions a pixel inconnu (lignes CACHE) : "
            f"{summary['regions_with_unknown_pixel']}"
        )

        totals = summary["totals"]

        if totals:
            print(
                "  bilan : "
                + ", ".join(
                    f"{key}={value}" for key, value in totals.items()
                )
            )

    if args.compare:

        manifest_path = data_dir / "manifests" / release.name.lower() / "latest.json"

        if not manifest_path.is_file():
            print(
                f"\nManifeste absent ({manifest_path}) : comparaison ignoree.",
                file=sys.stderr
            )
            return 1

        manifest = load_manifest(manifest_path)

        import json

        sessions = [
            json.loads(
                (result["root"] / "extracted" / entry["extracted_as"])
                .read_text(encoding="utf-8")
            )
            for entry in result["manifest"]["entries"]
        ]

        print("\n=== COMPARAISON AU MANIFESTE ===")

        for finding in compare_with_manifest(sessions, manifest):
            print(
                f"{finding['item']:32s} journal={finding['journal']!r:>12} "
                f"manifeste={finding['manifest']!r:>12} "
                f"egal={finding['equal']}"
            )

            if finding.get("note"):
                print(f"  note : {finding['note']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
