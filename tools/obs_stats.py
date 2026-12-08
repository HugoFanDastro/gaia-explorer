"""Statistiques d'acquisition et cartes HEALPix (lecture seule des donnees).

Les statistiques se calculent a partir du manifeste (effectifs, octets,
profondeur) et des journaux structures (durees, debits, retries, sessions).
Sans journal, les durees sont marquees indisponibles : elles ne sont jamais
deduites d'une date de modification de fichier.

Usage :
    python -m tools.obs_stats --release DR4
    python -m tools.obs_stats --manifest <DATA_DIR>/manifests/dr4/latest.json
    python -m tools.obs_stats --release DR4 --journal journal.jsonl
"""

import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config.settings import DATA_DIR
from src.observability.manifest import load_manifest
from src.observability.stats import (
    build_density_map,
    compute_statistics,
    write_maps,
    write_statistics
)


def discover_journals(data_dir, release_name):
    directory = Path(data_dir) / "logs" / "acquisition" / str(release_name)
    return sorted(directory.glob("*.jsonl")) if directory.is_dir() else []


def build_parser():
    parser = argparse.ArgumentParser(
        description="Statistiques locales d'acquisition Gaia."
    )
    parser.add_argument("--release", default="DR4", choices=["DR3", "DR4"])
    parser.add_argument("--manifest", default=None)
    parser.add_argument(
        "--journal",
        action="append",
        default=None,
        help="Journal JSON Lines a utiliser (plusieurs fois possible)"
    )
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv=None):

    args = build_parser().parse_args(argv)
    data_dir = Path(args.data_dir or DATA_DIR)
    release_name = args.release

    manifest_path = (
        Path(args.manifest)
        if args.manifest
        else data_dir / "manifests" / release_name.lower() / "latest.json"
    )

    if not manifest_path.is_file():
        print(
            f"Manifeste introuvable : {manifest_path}\n"
            "Lancez d'abord : python -m tools.obs_manifest --release "
            f"{release_name}",
            file=sys.stderr
        )
        return 2

    manifest = load_manifest(manifest_path)

    journals = (
        [Path(path) for path in args.journal]
        if args.journal
        else discover_journals(data_dir, release_name)
    )

    statistics = compute_statistics(manifest, journal_paths=journals)
    paths = write_statistics(statistics, data_dir, release_name)
    maps = write_maps(manifest, data_dir, release_name)

    if args.json:
        print(json.dumps(statistics, ensure_ascii=False, indent=1, default=str))
        return 0

    if args.quiet:
        print(paths["summary"])
        return 0

    print("=== STATISTIQUES ===")
    print(f"Manifeste : {manifest_path}")
    print(f"Journaux : {len(journals)}")
    print(f"Resume : {paths['summary']}")
    print(f"Cartes : {', '.join(str(path.name) for path in maps.values())}")

    distribution = statistics["rows_by_region"]["distribution"]
    print(
        "\nEffectifs par region terminale : "
        f"min {distribution['min']}, median {distribution['p50']}, "
        f"max {distribution['max']}"
    )

    subdivision = statistics["subdivision"]
    print(
        f"Profondeur : niveau {subdivision['initial_level']} initial, "
        f"niveau {subdivision['max_level']} maximal, "
        f"{subdivision['subdivided_initial_regions']} regions initiales "
        "subdivisees"
    )

    journal = statistics["journal"]

    if journal["available"]:
        totals = journal.get("totals", {})
        print(
            "Journal : "
            f"{totals.get('requests_completed')} requetes, "
            f"{totals.get('bytes_transferred')} octets, "
            f"{totals.get('throughput_bytes_s')} o/s"
        )
    else:
        print(f"Journal : indisponible ({journal['reason']})")

    for entry in statistics["remarkable_regions"]["focus"]:
        print(
            f"Region initiale {entry['initial_region']} : "
            f"{entry['rows']} sources, "
            f"{entry['terminal_regions']} regions terminales, "
            f"niveau max {entry['max_level']}"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
