"""Validation scientifique du catalogue Gaia DR4 (mission DR4-02).

Etapes independantes, executables separement :

    python -m tools.validate_dr4 --step plan
    python -m tools.validate_dr4 --step completeness
    python -m tools.validate_dr4 --step covariance
    python -m tools.validate_dr4 --step regions
    python -m tools.validate_dr4 --step profiles
    python -m tools.validate_dr4 --step references
    python -m tools.validate_dr4 --step report

Aucune etape ne modifie le catalogue, les caches, ni l'interface graphique.
Les resultats sont ecrits hors du depot, sous ``<DATA_DIR>/validations/dr4_02``.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone

from src.validation import PRIORITY_REGIONS, ensure_directories
from src.validation.tap_query import QueryLog


def step_plan():
    from src.validation.completeness import build_plan, load_terminal_nodes

    plan = build_plan(load_terminal_nodes(), PRIORITY_REGIONS)

    print(f"{len(plan)} requetes prevues")
    print(f"  terminaux : {sum(1 for e in plan if e['kind'] == 'terminal')}")
    print(f"  parents   : {sum(1 for e in plan if e['kind'] == 'parent')}")

    for entry in plan:
        print(f"  {entry['kind']:8s} L{entry['level']} P{entry['pixel']}")

    return 0


def step_completeness():
    from src.validation.completeness import run

    log = QueryLog()
    run(log, PRIORITY_REGIONS)

    return 0


def step_values():
    from src.validation.completeness import rerun_values

    rerun_values(QueryLog())

    return 0


def step_covariance():
    from src.validation.covariance import run

    run()

    return 0


def step_regions():
    from src.validation.regions import run

    run(PRIORITY_REGIONS)

    return 0


def step_profiles():
    from src.validation.quality import run

    run(PRIORITY_REGIONS)

    return 0


def step_references():
    from src.validation.references import run

    run()

    return 0


def step_report():
    from src.validation.report import run

    run()

    return 0


STEPS = {
    "plan": step_plan,
    "completeness": step_completeness,
    "values": step_values,
    "covariance": step_covariance,
    "regions": step_regions,
    "profiles": step_profiles,
    "references": step_references,
    "report": step_report
}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--step",
        choices=tuple(STEPS) + ("all",),
        default="plan"
    )

    options = parser.parse_args(argv)

    ensure_directories()

    started = datetime.now(timezone.utc)

    if options.step == "all":

        for name in ("completeness", "covariance", "regions", "profiles",
                     "references", "report"):

            print(f"=== {name} ===", flush=True)
            status = STEPS[name]()

            if status:
                return status

    else:
        status = STEPS[options.step]()

        if status:
            return status

    elapsed = (datetime.now(timezone.utc) - started).total_seconds()

    print(f"duree etape : {elapsed:.1f} s")

    return 0


if __name__ == "__main__":

    sys.exit(main())
