"""Magasin de benchmarks : enregistrement et lecture (hors depot).

Une mesure est refusee si elle ne declare pas son unite et sa methode : une
valeur sans protocole n'est pas une mesure. Les methodes reconnues distinguent
notamment la cadence des callbacks ``requestAnimationFrame`` des images
effectivement presentees, et le temps GPU mesure du temps entre images.

Aucun benchmark graphique n'est lance par cet outil : il n'enregistre que ce
que l'appelant a mesure.

Usage :
    python -m tools.obs_benchmark --list
    python -m tools.obs_benchmark --file mesure.json
    python -m tools.obs_benchmark --kind acquisition --file mesure.json

Format du fichier d'entree :
    {
      "protocol": {"name": "...", "description": "...", "repetitions": 3},
      "dataset": {"release": "DR4", "rows": 1864797},
      "measurements": {
        "wall_clock_s": {"value": 4.27, "unit": "s", "method": "monotonic"}
      },
      "notes": "..."
    }
"""

import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config.settings import DATA_DIR
from src.observability.benchmarks import (
    METHODS,
    read_benchmarks,
    record_benchmark
)


def build_parser():
    parser = argparse.ArgumentParser(
        description="Magasin de benchmarks GAIA Explorer."
    )
    parser.add_argument("--kind", default=None)
    parser.add_argument("--file", default=None)
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--methods", action="store_true")
    return parser


def main(argv=None):

    args = build_parser().parse_args(argv)

    if args.methods:
        for name, description in METHODS.items():
            print(f"{name:14s} {description}")
        return 0

    if args.list:

        records = read_benchmarks(args.kind, data_dir=args.data_dir)

        if not records:
            print("Aucune mesure enregistree.")
            return 0

        for record in records:
            machine = record.get("environment", {}).get("machine_id")
            protocol = (record.get("protocol") or {}).get("name")
            print(
                f"{record['recorded_utc']} | {record['kind']:16s} | "
                f"machine {machine} | protocole {protocol} | "
                f"{len(record['measurements'])} mesures"
            )

        return 0

    if not args.file or not args.kind:
        print(
            "Indiquer --kind et --file, ou --list.",
            file=sys.stderr
        )
        return 2

    payload = json.loads(Path(args.file).read_text(encoding="utf-8"))

    path = record_benchmark(
        args.kind,
        payload["measurements"],
        protocol=payload.get("protocol"),
        dataset=payload.get("dataset"),
        notes=payload.get("notes"),
        data_dir=args.data_dir or DATA_DIR
    )

    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
