"""Recensement independant et couverture verifiee (DR4-02, section 4).

Principe : le serveur TAP compte lui-meme, avec exactement la meme clause
scientifique que l'acquisition, les sources d'un intervalle d'identifiants
donne. L'effectif local de ce meme intervalle est calcule depuis les
identifiants du catalogue, et non depuis le manifeste : une coincidence des
deux comptages est donc une preuve, pas une recopie.

Sobriete : chaque verification est un ``COUNT(*)`` unique sur un intervalle
d'identifiants, sans transfert de lignes. Les regions denses de niveau 2 ne
sont pas comptees directement (mesure : delai depasse au-dela de 90 s) ; elles
sont couvertes par echantillonnage de leurs fichiers terminaux, et la
couverture obtenue est chiffree en fraction d'etoiles, jamais en nombre de
requetes.

Un delai depasse est enregistre comme tel : il ne constitue pas une preuve
d'erreur du catalogue et n'est jamais compte comme un succes.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

import numpy as np
import pandas as pd

from src.validation import CATALOGUE_PATH, MANIFEST_PATH, RESULTS_ROOT
from src.validation.tap_query import count_query, rows_query

LEVEL_NAMES = {2: "initial", 3: "intermediaire", 4: "intermediaire",
               5: "intermediaire", 6: "terminale", 7: "terminale"}

# Echantillonnage deterministe, pour que le plan soit reproductible.
SAMPLE_SPEC = (
    (7, 99),   # tous les fichiers de niveau 7
    (6, 8),
    (5, 6),
    (4, 4),
    (3, 2),
    (2, 2)
)

VALUE_SAMPLE_ROWS = 25

COUNT_TIMEOUT = 120
PARENT_TIMEOUT = 240


def _factor(level):
    return 2 ** (59 - 2 * level)


def id_range(level, pixel):
    factor = _factor(level)

    return pixel * factor, (pixel + 1) * factor


def build_scientific_clause():
    """Clause identique a celle de l'acquisition DR4 (100 pc)."""

    return "parallax >= 10 AND parallax_over_error >= 10"


def load_terminal_nodes(manifest_path=None):
    path = Path(manifest_path or MANIFEST_PATH)
    manifest = json.loads(path.read_text(encoding="utf-8"))

    return [
        node
        for node in manifest["healpix_tree"]["nodes"]
        if node["status"] == "terminal"
    ]


def build_plan(terminal_nodes, priority_regions):
    """Construit le plan de requetes : echantillon stratifie + frontiere."""

    plan = []

    by_level = {}

    for node in terminal_nodes:

        by_level.setdefault(node["level"], []).append(node)

    for level, size in SAMPLE_SPEC:

        candidates = sorted(by_level.get(level, []), key=lambda n: n["pixel"])

        if not candidates:
            continue

        if size >= len(candidates):

            chosen = candidates

        else:

            stride = len(candidates) / size
            chosen = [candidates[int(index * stride)] for index in range(size)]

        for node in chosen:

            plan.append(
                {
                    "kind": "terminal",
                    "level": level,
                    "pixel": node["pixel"],
                    "manifest_rows": node["rows"],
                    "region": node.get("initial_region")
                }
            )

    # Les regions prioritaires denses : au moins quatre fichiers terminaux
    # chacune, pris a intervalle regulier dans les niveaux de subdivision.
    for region in priority_regions[:4]:

        candidates = sorted(
            (node for node in terminal_nodes if node.get("initial_region") == region),
            key=lambda n: (n["level"], n["pixel"])
        )

        if not candidates:
            continue

        stride = max(1, len(candidates) // 4)
        generator_sample = candidates[::stride][:4]

        for node in generator_sample:

            entry = {
                "kind": "terminal",
                "level": node["level"],
                "pixel": node["pixel"],
                "manifest_rows": node["rows"],
                "region": node.get("initial_region")
            }

            if entry not in plan:

                plan.append(entry)

    # Parents subdivises : le compte TAP du parent doit egaler la somme des
    # enfants locaux (frontiere des subdivisions, sans trou ni recouvrement).
    parent_levels = {}

    for node in terminal_nodes:

        for parent_level in range(3, node["level"]):

            key = (
                parent_level,
                node["pixel"] >> (2 * (node["level"] - parent_level))
            )

            parent_levels.setdefault(key, {
                "level": parent_level,
                "pixel": key[1]
            })

    ordered_parents = sorted(parent_levels.values(),
                             key=lambda entry: (entry["level"], entry["pixel"]))

    for entry in ordered_parents[:: max(1, len(ordered_parents) // 4)][:4]:

        if any(
            item["level"] == entry["level"] and item["pixel"] == entry["pixel"]
            for item in plan
        ):
            continue

        plan.append(
            {
                "kind": "parent",
                "level": entry["level"],
                "pixel": entry["pixel"],
                "manifest_rows": None,
                "region": None
            }
        )

    # La region initiale la plus dense est tentee une fois : si le serveur ne
    # repond pas dans le delai, la limite est documentee, pas contournee.
    plan.append(
        {
            "kind": "parent",
            "level": 2,
            "pixel": priority_regions[0],
            "manifest_rows": None,
            "region": priority_regions[0]
        }
    )

    return plan


def local_counts(levels, catalogue_path=None):
    """Effectifs locaux exacts par pixel, calcules depuis les identifiants."""

    import pyarrow.parquet as pq

    path = Path(catalogue_path or CATALOGUE_PATH)
    ids = pq.read_table(path, columns=["source_id"]).column("source_id").to_numpy()
    ids = ids.astype(np.int64)

    counts = {}

    for level in levels:

        counts[level] = np.bincount(ids >> (59 - 2 * level))

    return counts


def build_adql(level, pixel, clause=None):
    low, high = id_range(level, pixel)
    clause = clause or build_scientific_clause()

    return (
        f"SELECT COUNT(*) AS n FROM gaiadr4.gaia_source "
        f"WHERE source_id >= {low} AND source_id < {high} AND {clause}"
    )


def run_plan(plan, log, counts, max_queries=None):
    """Execute le plan et compare chaque compte independant a l'effectif local."""

    results = []

    limited = plan if max_queries is None else plan[:max_queries]

    for entry in limited:

        level, pixel = entry["level"], entry["pixel"]
        adql = build_adql(level, pixel)
        timeout = PARENT_TIMEOUT if entry["kind"] == "parent" else COUNT_TIMEOUT
        local = int(counts[level][pixel]) if pixel < len(counts[level]) else 0

        record = {
            "kind": entry["kind"],
            "level": level,
            "pixel": pixel,
            "region": entry.get("region"),
            "expected_local": local,
            "adql": adql
        }

        try:

            remote, meta = count_query(
                adql,
                log,
                timeout=timeout,
                label=f"{entry['kind']}-L{level}-P{pixel}"
            )

            record.update(
                {
                    "remote": remote,
                    "duration_s": round(meta["duration_s"], 3),
                    "outcome": "identical" if remote == local else "difference",
                    "delta": remote - local
                }
            )

        except Exception as caught:

            record.update(
                {
                    "remote": None,
                    "outcome": "unavailable",
                    "error": f"{type(caught).__name__}: {caught}"[:300]
                }
            )

        results.append(record)

        print(
            f"{entry['kind']:8s} L{level} P{pixel:<7d} local={local:<8d} "
            f"remote={record.get('remote')} {record['outcome']}",
            flush=True
        )

    return results


def summarise(results, total_rows):
    """Couverture en etoiles et en regions, jamais en nombre de requetes."""

    identical = [entry for entry in results if entry["outcome"] == "identical"]
    differences = [entry for entry in results if entry["outcome"] == "difference"]
    unavailable = [entry for entry in results if entry["outcome"] == "unavailable"]
    parents = [entry for entry in results if entry["kind"] == "parent"]
    terminals = [entry for entry in results if entry["kind"] == "terminal"]

    # Seuls les fichiers terminaux comptent dans la couverture : un parent
    # recouvre ses enfants et le compter doublerait les etoiles verifiees.
    covered_rows = sum(
        entry["expected_local"]
        for entry in identical + differences
        if entry["kind"] == "terminal"
    )

    return {
        "queries": len(results),
        "identical": len(identical),
        "differences": len(differences),
        "unavailable": len(unavailable),
        "terminal_checks": len(terminals),
        "parent_checks": len(parents),
        "rows_covered": covered_rows,
        "rows_total": total_rows,
        "coverage_fraction": round(covered_rows / total_rows, 6),
        "largest_delta": max(
            (abs(entry["delta"]) for entry in differences), default=0
        ),
        "unavailable_labels": [
            f"L{entry['level']}P{entry['pixel']}" for entry in unavailable
        ]
    }


def value_sample(plan_entries, log, catalogue_path=None, rows=VALUE_SAMPLE_ROWS):
    """Compare des valeurs scientifiques reelles a celles du serveur.

    Les identifiants sont tires localement, puis les colonnes sont redemandees
    au serveur et comparees valeur par valeur. Un identifiant absent, une
    valeur differente ou une valeur manquante d'un cote seulement est un echec
    explicite, jamais une tolerance silencieuse.
    """

    import pyarrow.parquet as pq

    columns = (
        "source_id",
        "ra",
        "dec",
        "parallax",
        "parallax_error",
        "pmra",
        "pmdec",
        "phot_g_mean_mag",
        "ruwe"
    )

    table = pq.read_table(Path(catalogue_path or CATALOGUE_PATH), columns=list(columns))

    frame = table.to_pandas()

    checks = []

    for entry in plan_entries:

        level, pixel = entry["level"], entry["pixel"]
        low, high = id_range(level, pixel)

        subset = frame[
            (frame["source_id"] >= low) & (frame["source_id"] < high)
        ]

        if subset.empty:
            checks.append({"level": level, "pixel": pixel, "rows": 0,
                           "outcome": "unavailable", "reason": "aucune source locale"})
            continue

        picked = subset.sample(
            n=min(rows, len(subset)), random_state=level * 1000 + pixel
        ).sort_values("source_id")

        ids = ",".join(str(int(value)) for value in picked["source_id"])

        adql = (
            f"SELECT {', '.join(columns)} FROM gaiadr4.gaia_source "
            f"WHERE source_id IN ({ids})"
        )

        remote = rows_query(adql, log, label=f"values-L{level}-P{pixel}")

        # Comparaison par dictionnaire d'entiers : un index flottant perd les
        # derniers chiffres d'un source_id de 19 chiffres et ferait croire a
        # une absence de la source.
        served_by_id = {
            int(identifier): row
            for identifier, row in zip(
                remote["source_id"].astype("int64"), remote.to_dict("records")
            )
        }

        mismatches = []
        compared = 0

        # ``iterrows`` convertit chaque ligne en Series de dtype commun : un
        # source_id de 19 chiffres y passe en float et perd ses derniers
        # chiffres, ce qui ferait croire a une source absente du serveur.
        records = picked.to_dict("records")

        for row in records:

            source = int(row["source_id"])

            if source not in served_by_id:
                mismatches.append({"source_id": source, "reason": "absent du serveur"})
                continue

            served = served_by_id[source]

            for column in columns[1:]:

                local_value = row[column]
                remote_value = served[column]
                compared += 1

                if pd.isna(local_value) and pd.isna(remote_value):
                    continue

                if pd.isna(local_value) or pd.isna(remote_value):
                    mismatches.append(
                        {"source_id": source, "column": column,
                         "reason": "valeur manquante d'un seul cote"}
                    )
                    continue

                tolerance = 1e-5 * max(1.0, abs(float(remote_value)))

                if abs(float(local_value) - float(remote_value)) > tolerance:
                    mismatches.append(
                        {
                            "source_id": source,
                            "column": column,
                            "local": float(local_value),
                            "remote": float(remote_value)
                        }
                    )

        checks.append(
            {
                "level": level,
                "pixel": pixel,
                "rows": len(records),
                "values_compared": compared,
                "mismatches": mismatches[:20],
                "mismatch_count": len(mismatches),
                "outcome": "identical" if not mismatches else "difference"
            }
        )

        print(
            f"valeurs  L{level} P{pixel:<7d} {len(records)} lignes, "
            f"{compared} valeurs, {len(mismatches)} ecart(s)",
            flush=True
        )

    return checks


def rerun_values(log, results_path=None):
    """Recalcule la comparaison de valeurs et met a jour les preuves.

    Utile quand la comparaison elle-meme est corrigee : le comptage reste la
    preuve inchangee, seule la lecture des valeurs est refaite.
    """

    path = Path(results_path or (RESULTS_ROOT / "completeness.json"))
    payload = json.loads(path.read_text(encoding="utf-8"))

    targets = [
        entry for entry in payload["counts"]
        if entry["kind"] == "terminal" and entry["outcome"] == "identical"
    ][:3]

    payload["value_checks"] = value_sample(targets, log)
    payload["value_mismatches"] = sum(
        entry.get("mismatch_count", 0) for entry in payload["value_checks"]
    )

    # Le decompte vient du journal complet, pas de la derniere execution :
    # une reprise ne doit pas effacer les requetes deja effectuees.
    records = [
        json.loads(line)
        for line in log.path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    payload["queries"] = {
        "queries": len(records),
        "duration_s": round(
            sum(float(entry.get("duration_s") or 0.0) for entry in records), 2
        ),
        "path": str(log.path),
        "counts": sum(1 for entry in records if entry.get("kind") == "count")
    }

    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    print(json.dumps(
        {
            "value_checks": payload["value_checks"],
            "mismatches": payload["value_mismatches"]
        },
        indent=2,
        ensure_ascii=False
    ))

    return payload


def run(log, priority_regions, max_queries=None, manifest_path=None):
    """Execute l'etape 4 complete et ecrit les preuves."""

    from src.validation import ensure_directories

    ensure_directories()

    nodes = load_terminal_nodes(manifest_path)
    plan = build_plan(nodes, priority_regions)

    levels = sorted({entry["level"] for entry in plan})
    counts = local_counts(levels, CATALOGUE_PATH)

    total_rows = int(counts[2].sum())

    results = run_plan(plan, log, counts, max_queries=max_queries)
    summary = summarise(results, total_rows)

    value_targets = [entry for entry in plan if entry["kind"] == "terminal"][:3]
    value_checks = value_sample(value_targets, log)

    payload = {
        "plan_size": len(plan),
        "counts": results,
        "summary": summary,
        "value_checks": value_checks,
        "value_mismatches": sum(entry.get("mismatch_count", 0) for entry in value_checks),
        "queries": log.summary()
    }

    output = RESULTS_ROOT / "completeness.json"
    output.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)
    print(f"preuves: {output}", flush=True)

    return payload
