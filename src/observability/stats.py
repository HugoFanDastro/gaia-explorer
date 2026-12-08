"""Statistiques d'acquisition locales et cartes de densite HEALPix (OBS01).

Les statistiques ne sont calculees que sur des faits disponibles : effectifs et
octets lus dans les fichiers, profondeur deduite de l'arbre, durees et debits
lus dans les journaux structures. Quand une mesure manque (acquisition
anterieure a la journalisation), le champ vaut ``None`` avec une raison
explicite : aucune duree n'est inventee, et aucune date de modification de
fichier n'est presentee comme une duree de telechargement.

Les percentiles suivent la regle du rang : tri croissant puis indice
``ceil(q * n) - 1`` borne a ``0 .. n-1``.
"""

from __future__ import annotations

import json
from math import ceil
from pathlib import Path

import pandas as pd

SKY_AREA_DEG2 = 41252.961


def region_area_deg2(level: int) -> float:
    return SKY_AREA_DEG2 / (12 * 4 ** level)


def percentile(values, quantile):
    """Percentile par rang, sans interpolation."""

    ordered = sorted(values)

    if not ordered:
        return None

    index = ceil(quantile * len(ordered)) - 1
    index = min(len(ordered) - 1, max(0, index))

    return ordered[index]


def describe(values) -> dict:
    """Resume d'une distribution, ou absence explicite."""

    values = [value for value in values if value is not None]

    if not values:
        return {
            "count": 0,
            "available": False,
            "reason": "aucune valeur disponible"
        }

    return {
        "count": len(values),
        "available": True,
        "min": min(values),
        "p10": percentile(values, 0.10),
        "p50": percentile(values, 0.50),
        "p90": percentile(values, 0.90),
        "max": max(values),
        "mean": sum(values) / len(values)
    }


def terminal_nodes(manifest) -> list:
    return [
        node
        for node in manifest["healpix_tree"]["nodes"]
        if node["status"] == "terminal"
    ]


def rows_by_region(manifest) -> dict:
    """Distribution des effectifs par region terminale."""

    rows = [node["rows"] for node in terminal_nodes(manifest)]

    return {
        "unit": "sources par region terminale",
        "distribution": describe(rows),
        "by_level": {
            str(level): describe(
                [
                    node["rows"]
                    for node in terminal_nodes(manifest)
                    if node["level"] == level
                ]
            )
            for level in sorted(
                {node["level"] for node in terminal_nodes(manifest)}
            )
        }
    }


def subdivision_depth(manifest) -> dict:
    """Profondeur atteinte et nombre de subdivisions par region initiale."""

    tree = manifest["healpix_tree"]
    initial = tree["initial_level"]

    revisions = {}

    for node in tree["nodes"]:
        region = node["initial_region"]
        revisions.setdefault(region, set()).add(node["level"])

    subdivisions = {
        region: len(levels) - 1
        for region, levels in revisions.items()
        if len(levels) > 1
    }

    return {
        "initial_level": initial,
        "max_level": tree["max_level"],
        "depth_histogram": tree["depth_histogram"],
        "subdivided_initial_regions": len(subdivisions),
        "subdivision_counts": describe(list(subdivisions.values())),
        "internal_regions": tree["internal_regions"]
    }


def build_density_map(manifest, target_level) -> pd.DataFrame:
    """Carte HEALPix a un niveau cible, avec couverture explicite.

    Une region terminale plus profonde que la cible est agregee a son ancetre.
    Une region terminale moins profonde que la cible ne peut pas etre repartie :
    ses sources sont comptees separement (``coarse_rows``), et la couverture de
    la cible n'inclut que la surface reellement connue.
    """

    area = region_area_deg2(target_level)
    buckets = {}

    for node in terminal_nodes(manifest):

        level = node["level"]
        pixel = node["pixel"]
        rows = node["rows"]

        if level >= target_level:

            ancestor = pixel >> (2 * (level - target_level))
            entry = buckets.setdefault(
                ancestor,
                {
                    "pixel": ancestor,
                    "level": target_level,
                    "rows": 0,
                    "coarse_rows": 0,
                    "covered_area_deg2": 0.0,
                    "max_level": level,
                    "regions": 0
                }
            )

            entry["rows"] += rows
            entry["covered_area_deg2"] += region_area_deg2(level)
            entry["max_level"] = max(entry["max_level"], level)
            entry["regions"] += 1

        else:

            span = 4 ** (target_level - level)

            for offset in range(span):

                ancestor = pixel * span + offset
                entry = buckets.setdefault(
                    ancestor,
                    {
                        "pixel": ancestor,
                        "level": target_level,
                        "rows": 0,
                        "coarse_rows": 0,
                        "covered_area_deg2": 0.0,
                        "max_level": level,
                        "regions": 0
                    }
                )

                entry["coarse_rows"] += rows // span
                entry["covered_area_deg2"] += region_area_deg2(level)
                entry["max_level"] = max(entry["max_level"], level)
                entry["regions"] += 1

    rows = []

    for pixel in sorted(buckets):

        entry = buckets[pixel]
        covered = entry["covered_area_deg2"]

        rows.append(
            {
                "pixel": entry["pixel"],
                "level": target_level,
                "rows": entry["rows"],
                "coarse_rows": entry["coarse_rows"],
                "covered_area_deg2": round(covered, 6),
                "coverage_fraction": round(min(1.0, covered / area), 6),
                "density_deg2": round(entry["rows"] / covered, 6) if covered else None,
                "max_level": entry["max_level"],
                "regions": entry["regions"]
            }
        )

    return pd.DataFrame(rows)


def read_journal_file(path) -> pd.DataFrame:
    """Lit un journal JSON Lines en tolerant une derniere ligne tronquee."""

    records = []

    with Path(path).open("r", encoding="utf-8") as handle:

        for line in handle:

            line = line.strip()

            if not line:
                continue

            try:
                records.append(json.loads(line))

            except json.JSONDecodeError:
                # Ligne interrompue par une coupure brutale : ignoree, jamais
                # inventee.
                continue

    return pd.DataFrame(records)


def load_journals(paths) -> pd.DataFrame:
    frames = [
        read_journal_file(path)
        for path in paths
        if Path(path).is_file()
    ]

    frames = [frame for frame in frames if not frame.empty]

    if not frames:
        return pd.DataFrame()

    return pd.concat(frames, ignore_index=True)


def journal_statistics(events: pd.DataFrame) -> dict:
    """Durees, debits, retries et sessions lus dans les journaux."""

    if events.empty:
        return {
            "available": False,
            "reason": "aucun journal structure disponible pour cette acquisition",
            "source": "unavailable"
        }

    statistics = {"available": True, "source": "journal", "sessions": []}

    ends = events[events["event"] == "region_end"] if "event" in events else pd.DataFrame()
    requests = events[events["event"] == "request_end"] if "event" in events else pd.DataFrame()
    starts = events[events["event"] == "request_start"] if "event" in events else pd.DataFrame()
    retries = events[events["event"] == "retry"] if "event" in events else pd.DataFrame()

    if not ends.empty and "status" in ends:

        downloads = ends[ends["status"].isin(["downloaded", "mixed"])]

        statistics["region_duration_s"] = describe(
            [
                float(value)
                for value in ends.get("duration_s", pd.Series(dtype=float)).dropna()
            ]
        )
        statistics["download_duration_s"] = describe(
            [
                float(value)
                for value in downloads.get("duration_s", pd.Series(dtype=float)).dropna()
            ]
        )
        statistics["region_sources"] = describe(
            [int(value) for value in ends.get("rows", pd.Series(dtype=float)).dropna()]
        )

        statuses = ends["status"].value_counts()

        statistics["region_status"] = {
            str(key): int(value) for key, value in statuses.items()
        }

        total = int(statuses.sum()) or 1
        statistics["cache_share"] = round(
            int(statuses.get("cache", 0)) / total, 4
        )

    if not requests.empty:

        transferred = [
            int(value)
            for value in requests.get("bytes_transferred", pd.Series(dtype=float)).dropna()
        ]
        network = [
            float(value)
            for value in requests.get("network_s", pd.Series(dtype=float)).dropna()
        ]
        rows = [
            int(value)
            for value in requests.get("rows", pd.Series(dtype=float)).dropna()
        ]

        statistics["request_bytes"] = describe(transferred)
        statistics["request_network_s"] = describe(network)
        statistics["request_rows"] = describe(rows)

        total_bytes = sum(transferred)
        total_network = sum(network)
        total_transfer = sum(
            float(value)
            for value in requests.get("transfer_s", pd.Series(dtype=float)).dropna()
        )
        total_decode = sum(
            float(value)
            for value in requests.get("decode_s", pd.Series(dtype=float)).dropna()
        )

        statistics["totals"] = {
            "requests_completed": int(len(requests)),
            "requests_started": int(len(starts)),
            "bytes_transferred": total_bytes,
            "network_s": round(total_network, 3),
            "transfer_s": round(total_transfer, 3),
            "decode_s": round(total_decode, 3),
            "sources": int(sum(rows))
        }

        if total_network > 0:
            statistics["totals"]["throughput_bytes_s"] = round(
                total_bytes / total_network, 1
            )

        if total_bytes > 0:
            statistics["totals"]["throughput_sources_s"] = round(
                sum(rows) / max(total_network, 1e-9), 3
            )

    if not starts.empty:

        failed = 0

        if "outcome" in requests:
            failed = int((requests["outcome"] != "ok").sum())

        statistics["retry"] = {
            "requests_started": int(len(starts)),
            "requests_completed": int(len(requests)),
            "failed_requests": failed,
            "retries": int(len(retries)),
            "retry_rate": round(len(retries) / max(len(starts), 1), 4)
        }

    if "session" in events:

        for session, group in events.groupby("session"):

            session_ends = group[group["event"] == "session_end"]
            session_starts = group[group["event"] == "session_start"]

            statistics["sessions"].append(
                {
                    "session": session,
                    "release": (
                        session_starts.iloc[0].get("release")
                        if not session_starts.empty
                        else None
                    ),
                    "started_utc": (
                        session_starts.iloc[0]["utc"]
                        if not session_starts.empty
                        else None
                    ),
                    "finished_utc": (
                        session_ends.iloc[0]["utc"]
                        if not session_ends.empty
                        else None
                    ),
                    "duration_s": (
                        session_ends.iloc[0].get("duration_s")
                        if not session_ends.empty
                        else None
                    ),
                    "regions": int((group["event"] == "region_end").sum()),
                    "sources": (
                        int(session_ends.iloc[0].get("sources", 0))
                        if not session_ends.empty
                        else None
                    ),
                    "http_attempts": (
                        int(session_ends.iloc[0].get("http_attempts", 0))
                        if not session_ends.empty
                        else None
                    )
                }
            )

    return statistics


def remarkable_regions(manifest, limit=10, focus_pixels=()) -> dict:
    """Surdensites, presentees sans interpretation astrophysique."""

    nodes = [
        {
            "level": node["level"],
            "pixel": node["pixel"],
            "rows": node["rows"],
            "initial_region": node["initial_region"],
            "area_deg2": round(region_area_deg2(node["level"]), 6)
        }
        for node in terminal_nodes(manifest)
    ]

    nodes.sort(key=lambda node: node["rows"], reverse=True)

    total = sum(node["rows"] for node in nodes) or 1

    top = [
        {
            **node,
            "density_deg2": round(node["rows"] / node["area_deg2"], 3),
            "share_of_catalogue": round(node["rows"] / total, 5)
        }
        for node in nodes[:limit]
    ]

    focus = []

    for pixel in focus_pixels:

        matching = [
            node for node in nodes if node["initial_region"] == pixel
        ]

        focus.append(
            {
                "initial_region": pixel,
                "terminal_regions": len(matching),
                "rows": sum(node["rows"] for node in matching),
                "share_of_catalogue": round(
                    sum(node["rows"] for node in matching) / total, 5
                ),
                "max_level": max(
                    (node["level"] for node in matching), default=None
                ),
                "status": "requires_dedicated_validation"
            }
        )

    return {
        "top_terminal_regions": top,
        "focus": focus,
        "note": (
            "Les surdensites sont decrites, pas expliquees : leur origine "
            "(amas, contamination astrometrique, structure du disque) n'est "
            "pas determinee par ce manifeste."
        )
    }


def compute_statistics(manifest, journal_paths=(), focus_pixels=(112,)) -> dict:
    """Bloc de statistiques complet, pret a etre stocke."""

    events = load_journals(journal_paths)

    return {
        "statistics_version": 1,
        "release": manifest["release"]["name"],
        "generated_utc": manifest["generated_utc"],
        "manifest_generated_utc": manifest["generated_utc"],
        "catalogue_rows": manifest["totals"]["catalogue_rows"],
        "rows_by_region": rows_by_region(manifest),
        "subdivision": subdivision_depth(manifest),
        "remarkable_regions": remarkable_regions(
            manifest, focus_pixels=focus_pixels
        ),
        "journal": journal_statistics(events),
        "level2_map": build_density_map(manifest, 2).to_dict(orient="records"),
        "level3_map_coverage": {
            "pixels": int(len(build_density_map(manifest, 3))),
            "note": (
                "carte partielle : seules les regions terminales au niveau 3 ou "
                "plus profond y contribuent"
            )
        }
    }


def write_statistics(statistics, data_dir, release_name) -> dict:
    """Ecrit le resume JSON et les cartes Parquet sous ``<DATA_DIR>/stats``."""

    directory = Path(data_dir) / "stats" / str(release_name).lower()
    directory.mkdir(parents=True, exist_ok=True)

    stamp = statistics["generated_utc"].replace(":", "").replace("-", "")

    # Les cartes completes ne sont pas dupliquees dans le JSON.
    summary = dict(statistics)
    summary.pop("level2_map", None)
    summary.pop("level3_map", None)

    json_path = directory / f"stats_{stamp}.json"
    json_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=1),
        encoding="utf-8"
    )
    (directory / "latest.json").write_text(
        json_path.read_text(encoding="utf-8"),
        encoding="utf-8"
    )

    return {"summary": json_path, "directory": directory}


def write_maps(manifest, data_dir, release_name) -> dict:
    """Ecrit les cartes de densite Parquet (niveaux 2 et 3)."""

    directory = Path(data_dir) / "stats" / str(release_name).lower()
    directory.mkdir(parents=True, exist_ok=True)

    paths = {}

    for level in (2, 3):

        frame = build_density_map(manifest, level)
        target = directory / f"healpix_level{level}_density.parquet"
        frame.to_parquet(target, index=False)
        paths[level] = target

    return paths
