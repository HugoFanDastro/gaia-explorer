"""Architecture de stockage, capacite et besoin de sauvegarde.

Aucune donnee n'est deplacee ni supprimee : ``--create`` ne cree que les
repertoires manquants sous la racine de donnees configuree.

Usage :
    python -m tools.obs_storage
    python -m tools.obs_storage --create
    python -m tools.obs_storage --json
"""

import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config.releases import get_release
from config.settings import DATA_DIR
from src.observability.layout import (
    backup_estimate,
    backup_plan,
    capacity_report,
    ensure_layout,
    release_report,
    space_report
)


def human(value):
    if value is None:
        return "n/a"

    for unit in ("o", "Kio", "Mio", "Gio", "Tio"):
        if abs(value) < 1024 or unit == "Tio":
            return f"{value:.2f} {unit}"
        value /= 1024


def build_parser():
    parser = argparse.ArgumentParser(
        description="Stockage GAIA Explorer : espaces, capacite, sauvegarde."
    )
    parser.add_argument("--data-dir", default=None)
    parser.add_argument(
        "--create",
        action="store_true",
        help="Creer les repertoires absents (jamais de suppression)"
    )
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--backup-plan",
        action="store_true",
        help="Volume d'une sauvegarde complete et prerequis de l'incrementale"
    )
    return parser


def main(argv=None):

    args = build_parser().parse_args(argv)
    data_dir = Path(args.data_dir or DATA_DIR)

    created = ensure_layout(data_dir)

    spaces = space_report(data_dir)
    capacity = capacity_report(data_dir)
    backup = backup_estimate(data_dir)
    releases = {
        name: release_report(get_release(name))
        for name in ("DR3", "DR4")
    }

    payload = {
        "created": created["created"],
        "spaces": spaces,
        "capacity": capacity,
        "backup": backup,
        "releases": releases
    }

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1, default=str))
        return 0

    if created["created"]:
        print("Repertoires crees :")
        for path in created["created"]:
            print(f"  {path}")

    print("\n=== ESPACES ===")

    for name, space in spaces.items():
        print(
            f"{name:12s} {human(space['bytes']):>12s} "
            f"{space['files']:>7d} fichiers  {space['path']}"
        )

    print("\n=== CAPACITE ===")
    print(f"Donnees GAIA : {human(capacity['data_bytes'])}")
    print(f"Plafond projet : {human(capacity['data_limit_bytes'])}")
    print(f"Marge projet : {human(capacity['data_headroom_bytes'])}")
    print(f"Disque libre : {human(capacity['disk_free_bytes'])}")
    print(f"Seuil libre : {human(capacity['min_free_bytes'])}")
    print(f"Saturation : {capacity['saturated']}")

    print("\n=== RELEASES ===")

    for name, report in releases.items():
        print(
            f"{name}: raw {human(report['raw']['bytes'])}, "
            f"cache {human(report['cache']['bytes'])}, "
            f"total {human(report['total_bytes'])}"
        )

    print("\n=== SAUVEGARDE ===")
    print(f"Irremplacable : {human(backup['irreplaceable_bytes'])}")
    print(f"Regenerable : {human(backup['regenerable_bytes'])}")
    print(f"Petits fichiers : {human(backup['small_bytes'])}")
    print(f"Total : {human(backup['total_bytes'])}")
    print(backup["note"])

    if args.backup_plan:

        plan = backup_plan(data_dir=data_dir)

        print("\n=== PLAN DE SAUVEGARDE ===")
        print(f"Projet suivi : {plan['project']['tracked_files']} fichiers, "
              f"{human(plan['project']['tracked_bytes'])}")
        print(f"Historique Git : {human(plan['project']['git_history_bytes'])}")
        print(f"Environnement exclu : "
              f"{human(plan['project']['venv_bytes_excluded'])}")
        print(f"Donnees : {plan['data']['files']} fichiers, "
              f"{human(plan['data']['bytes'])}")
        print(f"Sauvegarde complete : {human(plan['full_bytes'])} "
              f"({plan['full_files']} fichiers)")
        print(f"Verification : {human(plan['verification_read_bytes'])} "
              "a relire et hasher")
        print("Incrementale verifiable : "
              f"{plan['incremental']['reason']}")
        print(f"Manifeste d'empreintes estime : "
              f"{human(plan['incremental']['digest_manifest_bytes_estimate'])}")

    return 1 if capacity["saturated"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
