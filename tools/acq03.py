"""ACQ03 — pilotes et acquisition des enrichissements DR4 ACQ03a / ACQ03b.

    python -m tools.acq03 pilot --part a|b
    python -m tools.acq03 acquire --part a|b [--batch-size 5000]
    python -m tools.acq03 verify --part a|b

Le catalogue brut et ACQ02 ne sont jamais modifies. Les lots et les tables
sont ecrits sous ``<DATA_DIR>/DR4/enrichment/acq03a`` et ``acq03b``.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import requests

from config.settings import DATA_DIR
from config.profiles import get_profile
from src.catalogs.acq03 import (
    A_COLUMNS,
    arrow_schema,
    A_MISSING,
    B_COLUMNS,
    B_SOURCE_COLUMNS,
    B_MISSING,
    DEFAULT_BATCH_SIZE,
    ENVIRONMENT_TABLE,
    SOURCE_TABLE,
    ACQ03Error,
    batch_name,
    build_environment_query,
    build_key_query,
    build_query,
    catalogue_ids,
    columns,
    existing_batches,
    merge_batches,
    parse_batch,
    parse_environment_payload,
    parse_key_payload,
    plan_batches,
    read_batch,
    sha256_file,
    utc_now,
    validate_manifest_file,
    write_batch,
    write_json,
    write_table
)
from src.storage.acquisition_lock import acquisition_lock

CATALOGUE = Path(DATA_DIR) / "DR4" / "raw" / "gaia_dr4_full_sky_100pc.parquet"
ACQ02 = (
    Path(DATA_DIR) / "DR4" / "enrichment" / "acq02"
    / "gaia_dr4_astrometry_origin.parquet"
)
CONCENTRATIONS = (
    Path(DATA_DIR) / "audits" / "dr4_10b" / "concentration_sources"
)
ENRICHMENT_ROOT = Path(DATA_DIR) / "DR4" / "enrichment"
DESTINATIONS = {
    "a": ENRICHMENT_ROOT / "acq03a",
    "b": ENRICHMENT_ROOT / "acq03b"
}
MERGED_NAMES = {
    "a": "gaia_dr4_astrometric_diagnostics.parquet",
    "b": "gaia_dr4_source_environment_relations.parquet"
}

EXPECTED_ROWS = {"a": 1_864_797, "b": 1_061_587}
EXPECTED_CATALOGUE_SHA = (
    "537637d4da6442273adf2b5f2ce2ff848e76e0cb777844955e8c6f2dc16fc768"
)
EXPECTED_ACQ02_SHA = (
    "049c3f431ba869703241814bb3db18ada364051491b1408305145eaa7ed63290"
)

TAP_ENDPOINT = "https://gea.esac.esa.int/tap-server/tap"

SEED_PILOT = 20270102
PILOT_TARGET = 5000

TIMEOUT = 120
RETRIES = 6
BACKOFF = 5.0
MAX_BACKOFF = 120.0

TRANSIENT_STATUS = (429, 500, 502, 503, 504)


def _sha_or_none(path):
    path = Path(path)
    return sha256_file(path) if path.is_file() else None


def _tap_query(
    query,
    endpoint=TAP_ENDPOINT,
    retries=RETRIES,
    timeout=TIMEOUT,
    backoff=BACKOFF,
    max_backoff=MAX_BACKOFF
):
    """Une requete TAP synchrone, tentatives transitoires, aucune ecriture."""

    url = endpoint.rstrip("/") + "/sync"
    last = None
    attempts = 0

    for attempt in range(1, retries + 1):
        attempts = attempt
        started = time.perf_counter()
        try:
            response = requests.post(
                url,
                data={
                    "REQUEST": "doQuery",
                    "LANG": "ADQL",
                    "FORMAT": "json",
                    "QUERY": query
                },
                timeout=timeout
            )
        except requests.RequestException as caught:
            last = f"{type(caught).__name__}"
            if attempt < retries:
                time.sleep(min(backoff * (2 ** (attempt - 1)), max_backoff))
            continue

        if response.status_code == 200:
            try:
                payload = response.json()
            except ValueError as caught:
                raise ACQ03Error(
                    f"reponse 200 non JSON : {type(caught).__name__}"
                ) from caught
            if not isinstance(payload, dict) or "data" not in payload:
                raise ACQ03Error("reponse TAP sans data (VOTable ou HTML ?)")
            return payload, {
                "seconds": time.perf_counter() - started,
                "bytes": len(response.content),
                "attempts": attempts,
                "status": 200
            }

        if response.status_code in TRANSIENT_STATUS:
            last = f"HTTP {response.status_code}"
            if attempt < retries:
                header = response.headers.get("Retry-After")
                try:
                    wait = float(header) if header is not None else None
                except ValueError:
                    wait = None
                if wait is None:
                    wait = backoff * (2 ** (attempt - 1))
                time.sleep(min(wait, max_backoff))
            continue

        raise ACQ03Error(
            f"TAP HTTP {response.status_code} : {response.text[:240]}"
        )

    raise ACQ03Error(
        f"lot abandonne apres {retries} tentatives ({last})"
    )


def fetch_batch(
    part,
    ids,
    endpoint=TAP_ENDPOINT,
    retries=RETRIES,
    timeout=TIMEOUT,
    backoff=BACKOFF,
    max_backoff=MAX_BACKOFF
):
    """Une requete pour ACQ03a ; deux requetes indexees pour ACQ03b.

    La jointure SQL LEFT JOIN sur gaia_source/gaia_source_environment coute
    ~60 s par lot de 5 000 ids sur TAP ESA. ACQ03b interroge donc separement
    le pont officiel (gaia_source.winning_source_id_astro) puis la table SE
    par identifiants exacts, et reconstitue la relation cote client.
    """

    kwargs = {
        "endpoint": endpoint,
        "retries": retries,
        "timeout": timeout,
        "backoff": backoff,
        "max_backoff": max_backoff
    }
    if part == "a":
        return _tap_query(build_query("a", ids), **kwargs)
    if part != "b":
        raise ACQ03Error(f"partie inconnue : {part}")

    key_payload, key_meta = _tap_query(build_key_query(ids), **kwargs)
    key_frame = parse_key_payload(key_payload, ids)
    winning = np.unique(
        key_frame["winning_source_id_astro"].to_numpy(dtype="int64")
    )
    env_payload, env_meta = _tap_query(
        build_environment_query(winning), **kwargs
    )
    env_frame, _ = parse_environment_payload(env_payload, winning)
    env_by_id = {}
    for record in env_frame.itertuples(index=False, name=None):
        env_by_id[int(record[0])] = (
            int(record[0]),
            None if pd.isna(record[1]) else int(record[1]),
            None if pd.isna(record[2]) else int(record[2]),
            None if pd.isna(record[3]) else int(record[3])
        )

    rows = []
    se_unmatched = 0
    for local_id, winning_id in zip(
        key_frame["source_id"].tolist(),
        key_frame["winning_source_id_astro"].tolist()
    ):
        local_id = int(local_id)
        winning_id = int(winning_id)
        linked = env_by_id.get(winning_id)
        if linked is None:
            se_unmatched += 1
            rows.append([local_id, winning_id, None, None, None, None])
        else:
            rows.append([
                local_id, winning_id, linked[0], linked[1], linked[2], linked[3]
            ])

    payload = {
        "metadata": [{"name": name} for name in B_SOURCE_COLUMNS],
        "data": rows
    }
    meta = {
        "seconds": key_meta["seconds"] + env_meta["seconds"],
        "bytes": key_meta["bytes"] + env_meta["bytes"],
        "attempts": key_meta["attempts"] + env_meta["attempts"],
        "status": 200,
        "queries": 2,
        "se_unmatched": int(se_unmatched)
    }
    return payload, meta


def _record_failure(path, part, name, ids, error):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {
                    "utc": utc_now(),
                    "part": part,
                    "batch": name,
                    "first_id": int(min(ids)),
                    "size": int(len(ids)),
                    "error": str(error)
                },
                ensure_ascii=False
            ) + "\n"
        )


def _batch_is_valid_cached(path, batch, part):
    frame = read_batch(path, part)
    ids = frame["source_id"].to_numpy(dtype="int64")
    expected = np.sort(np.asarray(batch, dtype="int64"))
    if len(ids) != len(expected):
        return False
    return bool(np.array_equal(np.sort(ids), expected))


def _schema_payload(part):
    if part == "a":
        return {
            "acquisition": "ACQ03a",
            "table": SOURCE_TABLE,
            "endpoint": TAP_ENDPOINT,
            "columns": [
                {"name": "source_id", "type": "int64", "unit": None},
                {"name": "tentative_parallax_bias", "type": "double", "unit": "mas"},
                {"name": "astrometric_n_obs_al", "type": "int16", "unit": "count"},
                {"name": "astrometric_n_obs_ac", "type": "int16", "unit": "count"},
                {"name": "astrometric_matched_transits", "type": "int16", "unit": "count"},
                {"name": "blended", "type": "int16", "unit": "code"},
                {"name": "unreliable_astrometry", "type": "boolean", "unit": "flag"}
            ],
            "candidate_fields_absent": A_MISSING,
            "join": "source_id = source_id (exact int64)"
        }
    return {
        "acquisition": "ACQ03b",
        "table": ENVIRONMENT_TABLE,
        "endpoint": TAP_ENDPOINT,
        "columns": [
            {"name": "source_id", "type": "int64", "unit": None},
            {"name": "winning_source_id_astro", "type": "int64", "unit": None},
            {"name": "parent_source_id", "type": "int64", "unit": None},
            {"name": "matched_to_parent", "type": "int16", "unit": "code"},
            {"name": "parent_env_flag", "type": "int16", "unit": "code"}
        ],
        "candidate_fields_absent": B_MISSING,
        "method": (
            "two indexed queries per batch: gaia_source bridge "
            "source_id -> winning_source_id_astro, then "
            "gaia_source_environment by exact winning ids; left relation "
            "rebuilt client-side"
        ),
        "join": (
            "local source_id = gaiadr4.gaia_source.source_id; "
            "gaia_source.winning_source_id_astro = "
            "gaia_source_environment.source_id"
        )
    }


def _progress_line(done, total, rows, started, failed, resumed, elapsed_network, bytes_received):
    elapsed = time.perf_counter() - started
    rate = rows / elapsed if elapsed > 0 else 0.0
    eta = elapsed / done * (total - done) if done else 0.0
    return (
        f"{done}/{total} lots {100.0 * done / total:5.2f} % "
        f"{rows} lignes {bytes_received / 1e6:8.2f} MB "
        f"{elapsed:7.0f} s {rate:7.0f} l/s ETA {eta:5.0f} s"
        f"{' ' + str(failed) + ' echec(s)' if failed else ''}"
        f"{' ' + str(resumed) + ' repris' if resumed else ''}"
    )


def run_batches(part, ids, destination, batch_size, retries=RETRIES,
                raise_on_failure=False, verbose=True, label=None):
    """Acquiert ou reprend les lots ; assemble seulement si complet."""

    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    batches = plan_batches(ids, batch_size)
    failures_path = destination / "failures.jsonl"
    started = time.perf_counter()
    failed = 0
    resumed = 0
    succeeded = 0
    rows = 0
    bytes_received = 0
    attempts_total = 0
    failures = []

    with acquisition_lock():
        for index, batch in enumerate(batches, start=1):
            name = batch_name(batch)
            path = destination / name

            if path.exists():
                try:
                    if not _batch_is_valid_cached(path, batch, part):
                        raise ACQ03Error("lot en cache non conforme au lot planifie")
                    frame = read_batch(path, part)
                except Exception as caught:
                    failed += 1
                    failures.append({"batch": name, "error": str(caught)})
                    _record_failure(failures_path, part, name, batch, caught)
                    if raise_on_failure:
                        raise
                    continue
                resumed += 1
                rows += len(frame)
                if verbose and (index == 1 or index % 10 == 0 or index == len(batches)):
                    print(_progress_line(index, len(batches), rows, started, failed, resumed, 0, bytes_received), flush=True)
                continue

            try:
                payload, meta = fetch_batch(part, batch, retries=retries)
                attempts_total += meta["attempts"]
                bytes_received += meta["bytes"]
                frame, report = parse_batch(payload, batch, part)
                if report["missing"]:
                    raise ACQ03Error(
                        f"{report['missing']} source(s) sans reponse"
                    )
                write_batch(path, frame, part)
            except Exception as error:
                failed += 1
                failures.append({"batch": name, "error": str(error)})
                _record_failure(failures_path, part, name, batch, error)
                if verbose:
                    print(f"[{index}] {name} ECHEC : {error}", flush=True)
                if raise_on_failure:
                    raise
                continue

            succeeded += 1
            rows += len(frame)
            if verbose and (index == 1 or index % 10 == 0 or index == len(batches)):
                print(_progress_line(index, len(batches), rows, started, failed, resumed, 0, bytes_received), flush=True)

    elapsed = time.perf_counter() - started
    done = succeeded + resumed
    payload = {
        "utc": utc_now(),
        "endpoint": TAP_ENDPOINT,
        "batch_size": int(batch_size),
        "batches_planned": len(batches),
        "batches_done": done,
        "batches_failed": failed,
        "batches_resumed": resumed,
        "attempts_total": attempts_total,
        "rows_validated": rows,
        "bytes_received": bytes_received,
        "duration_s": round(elapsed, 1),
        "rows_per_second": round(rows / elapsed, 1) if elapsed > 0 else 0.0,
        "failures": failures[:50]
    }
    return payload


def _load_local_frames(part):
    raw_cols = [
        "source_id", "phot_g_mean_mag", "parallax", "parallax_error",
        "parallax_over_error"
    ]
    raw = pd.read_parquet(CATALOGUE, columns=raw_cols)
    origin = pd.read_parquet(ACQ02, columns=["source_id", "astrometry_origin"])
    if len(raw) != EXPECTED_ROWS["a"] or raw["source_id"].nunique() != len(raw):
        raise ACQ03Error("catalogue local inattendu")
    if len(origin) != EXPECTED_ROWS["a"] or origin["source_id"].nunique() != len(origin):
        raise ACQ03Error("ACQ02 inattendu")
    if not np.array_equal(
        np.sort(raw["source_id"].to_numpy(dtype="int64")),
        np.sort(origin["source_id"].to_numpy(dtype="int64"))
    ):
        raise ACQ03Error("identifiants catalogue et ACQ02 differents")
    frame = raw.merge(origin, on="source_id", how="inner", validate="one_to_one")
    if part == "b":
        frame = frame[frame["astrometry_origin"] == "gaia_source_environment"].copy()
        if len(frame) != EXPECTED_ROWS["b"]:
            raise ACQ03Error("population Source Environment locale inattendue")
    frame = frame.sort_values("source_id").reset_index(drop=True)
    return frame


def _add_pilot_columns(frame):
    frame = frame.copy()
    frame["population"] = "control"
    membership = {}
    for name in ("C01", "C02", "C03") + tuple(f"R{n:02d}" for n in range(1, 13)):
        path = CONCENTRATIONS / f"DR4-L5-{name}.parquet"
        if not path.is_file():
            raise ACQ03Error(f"liste de population absente : {path}")
        ids = pq.read_table(path, columns=["source_id"]).column("source_id").to_numpy().astype("int64")
        mask = frame["source_id"].isin(ids)
        frame.loc[mask, "population"] = name
        membership[name] = int(mask.sum())
    frame["g_quintile"] = pd.qcut(
        frame["phot_g_mean_mag"], 5, labels=False, duplicates="drop"
    ).astype(int)
    frame["snr_class"] = pd.cut(
        frame["parallax_over_error"], bins=[-np.inf, 20.0, 50.0, np.inf],
        labels=["10-20", "20-50", "50+"], right=False
    ).astype(str)
    return frame, membership


def _largest_remainder(total, sizes):
    sizes = np.asarray(sizes, dtype=float)
    if total <= 0 or sizes.sum() <= 0:
        return np.zeros(len(sizes), dtype=int)
    raw = total * sizes / sizes.sum()
    base = np.floor(raw).astype(int)
    remainder = int(total - base.sum())
    if remainder > 0:
        order = np.argsort(-(raw - base), kind="stable")
        base[order[:remainder]] += 1
    return base


def select_ids(frame, fixed_quotas, fill_mask, fill_groups, target, seed):
    """Echantillon stratifie deterministe, identifiants tries et uniques."""

    rng = np.random.default_rng(seed)
    all_ids = frame["source_id"].to_numpy(dtype="int64")
    selected = set()
    quota_report = []

    def pick(candidates, count, label):
        arr = np.sort(np.asarray(candidates, dtype="int64"))
        if len(arr) <= count:
            chosen = arr
        else:
            chosen = rng.choice(arr, size=int(count), replace=False)
        selected.update(int(value) for value in chosen)
        quota_report.append({
            "stratum": label,
            "available": int(len(arr)),
            "selected": int(len(chosen))
        })

    for label, mask, count in fixed_quotas:
        candidates = np.array([
            int(identifier)
            for identifier in all_ids[mask & ~np.isin(all_ids, list(selected))]
            if identifier not in selected
        ], dtype="int64")
        pick(candidates, count, label)

    needed = target - len(selected)
    fill_selected = 0
    if needed > 0:
        fill_frame = frame[fill_mask & ~frame["source_id"].isin(selected)].copy()
        if len(fill_frame) > 0:
            groups = []
            for key, group in fill_frame.groupby(
                fill_groups, observed=True, sort=True
            ):
                groups.append((key, group["source_id"].to_numpy(dtype="int64")))
            sizes = [len(group_ids) for _, group_ids in groups]
            allocations = _largest_remainder(needed, sizes)
            for (key, group_ids), allocation in zip(groups, allocations):
                candidates = group_ids[~np.isin(group_ids, list(selected))]
                take = min(int(allocation), len(candidates))
                if take > 0:
                    pick(candidates, take, f"fill:{key}")
                    fill_selected += take
        still = target - len(selected)
        if still > 0:
            remaining = all_ids[~np.isin(all_ids, list(selected))]
            pick(remaining, min(still, len(remaining)), "fill:remaining")

    ordered = np.array(sorted(selected), dtype="int64")
    return ordered, quota_report


def select_pilot(part, seed=SEED_PILOT, target=PILOT_TARGET):
    frame = _load_local_frames(part)
    frame, membership = _add_pilot_columns(frame)
    ids = frame["source_id"].to_numpy(dtype="int64")
    origin = frame["astrometry_origin"].to_numpy()

    if part == "a":
        fixed = [
            ("origin:crowded_field_source", np.isin(origin, ["crowded_field_source"]), 11),
            ("origin:nss_vim_fl", np.isin(origin, ["nss_vim_fl"]), 1),
            ("origin:nss_multiple_orbits", np.isin(origin, ["nss_multiple_orbits"]), 250),
            ("origin:nss_two_body_orbit", np.isin(origin, ["nss_two_body_orbit"]), 400),
            ("population:C01", frame["population"].to_numpy() == "C01", 200),
            ("population:C02", frame["population"].to_numpy() == "C02", 200),
            ("population:C03", frame["population"].to_numpy() == "C03", 200)
        ]
        for number in range(1, 13):
            name = f"R{number:02d}"
            fixed.append((
                f"population:{name}",
                frame["population"].to_numpy() == name,
                100
            ))
        fill_mask = np.isin(origin, ["all_source_astrometry", "gaia_source_environment"])
        fill_groups = ["astrometry_origin", "g_quintile", "snr_class"]
        method = (
            "graine 20270102 ; toutes les origines rares disponibles pour "
            "crowded_field_source et nss_vim_fl ; quotas nss_multiple_orbits=250, "
            "nss_two_body_orbit=400 ; C01-C03=200 chacune ; R01-R12=100 chacune ; "
            "complement proportionnel par origine (AGIS/SE) x quintile de G x "
            "classe de SNR de parallaxe (10-20, 20-50, >=50), sans remise"
        )
    else:
        fixed = [
            ("population:C01", frame["population"].to_numpy() == "C01", 250),
            ("population:C02", frame["population"].to_numpy() == "C02", 250),
            ("population:C03", frame["population"].to_numpy() == "C03", 250)
        ]
        for number in range(1, 13):
            name = f"R{number:02d}"
            fixed.append((
                f"population:{name}",
                frame["population"].to_numpy() == name,
                150
            ))
        fill_mask = frame["population"].to_numpy() == "control"
        fill_groups = ["g_quintile"]
        method = (
            "graine 20270102 ; C01-C03=250 chacune ; R01-R12=150 chacune ; "
            "complement proportionnel par quintile de magnitude G parmi les "
            "sources SE hors concentrations et crete, sans remise"
        )

    selected, quota_report = select_ids(
        frame, fixed, fill_mask, fill_groups, target, seed
    )
    if len(selected) != target:
        raise ACQ03Error(f"echantillon pilote de {len(selected)} au lieu de {target}")
    selection_frame = frame[frame["source_id"].isin(selected)].copy()
    selection_frame = selection_frame.sort_values("source_id").reset_index(drop=True)
    return selection_frame, {
        "acquisition": "ACQ03a" if part == "a" else "ACQ03b",
        "utc": utc_now(),
        "seed": int(seed),
        "target": int(target),
        "method": method,
        "catalogue": str(CATALOGUE),
        "catalogue_sha256": sha256_file(CATALOGUE),
        "acq02": str(ACQ02),
        "acq02_sha256": sha256_file(ACQ02),
        "population_membership": membership,
        "quotas": quota_report,
        "selected_count": int(len(selected))
    }


def _as_builtin(value):
    if value is None:
        return None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return None if not np.isfinite(value) else float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    return value


def _describe_numeric(series):
    values = pd.to_numeric(series, errors="coerce")
    non_null = values.dropna()
    return {
        "non_null": int(non_null.size),
        "null": int(values.isna().sum()),
        "min": _as_builtin(non_null.min()) if len(non_null) else None,
        "median": _as_builtin(non_null.median()) if len(non_null) else None,
        "max": _as_builtin(non_null.max()) if len(non_null) else None,
        "zero": int((non_null == 0).sum())
    }


def summarize_pilot(part, frame, selection):
    summary = {
        "rows": int(len(frame)),
        "columns": list(frame.columns),
        "nulls": {name: int(frame[name].isna().sum()) for name in frame.columns},
        "distinct_ids": int(frame["source_id"].nunique()),
        "min_id": int(frame["source_id"].min()),
        "max_id": int(frame["source_id"].max())
    }
    merged = frame.merge(
        selection[["source_id", "astrometry_origin", "population", "g_quintile", "snr_class"]],
        on="source_id", how="left", validate="one_to_one"
    )
    summary["by_origin"] = {
        str(key): int(value)
        for key, value in merged["astrometry_origin"].value_counts().sort_index().items()
    }
    summary["by_population"] = {
        str(key): int(value)
        for key, value in merged["population"].value_counts().sort_index().items()
    }
    summary["by_g_quintile"] = {
        str(int(key)): int(value)
        for key, value in merged["g_quintile"].value_counts().sort_index().items()
    }
    if part == "a":
        summary["numeric"] = {
            name: _describe_numeric(merged[name])
            for name in A_COLUMNS if name != "source_id"
        }
        summary["value_counts"] = {
            "blended": {
                str(int(key)): int(value)
                for key, value in merged["blended"].value_counts(dropna=False).sort_index().items()
                if not pd.isna(key)
            },
            "blended_null": int(merged["blended"].isna().sum()),
            "unreliable_astrometry": {
                str(key): int(value)
                for key, value in merged["unreliable_astrometry"].value_counts(dropna=False).sort_index().items()
                if not pd.isna(key)
            },
            "unreliable_astrometry_null": int(merged["unreliable_astrometry"].isna().sum())
        }
        summary["by_origin_nulls"] = {}
        for origin in sorted(merged["astrometry_origin"].unique()):
            subset = merged[merged["astrometry_origin"] == origin]
            summary["by_origin_nulls"][origin] = {
                name: int(subset[name].isna().sum()) for name in A_COLUMNS if name != "source_id"
            }
    else:
        summary["numeric"] = {
            name: _describe_numeric(merged[name])
            for name in ("parent_source_id", "matched_to_parent", "parent_env_flag")
        }
        local_ids = set(selection["source_id"].astype("int64").tolist())
        parents = merged["parent_source_id"].dropna().astype("int64")
        summary["parent_in_local_pilot"] = int(parents.isin(local_ids).sum())
        summary["parent_not_in_local_pilot"] = int((~parents.isin(local_ids)).sum())
        summary["value_counts"] = {
            "matched_to_parent": {
                str(int(key)): int(value)
                for key, value in merged["matched_to_parent"].value_counts(dropna=False).sort_index().items()
                if not pd.isna(key)
            },
            "matched_to_parent_null": int(merged["matched_to_parent"].isna().sum()),
            "parent_env_flag": {
                str(int(key)): int(value)
                for key, value in merged["parent_env_flag"].value_counts(dropna=False).sort_index().items()
                if not pd.isna(key)
            },
            "parent_env_flag_null": int(merged["parent_env_flag"].isna().sum())
        }
        summary["winning_differs_from_local"] = int(
            (merged["winning_source_id_astro"].astype("int64")
             != merged["source_id"].astype("int64")).sum()
        )
    return summary


def run_pilot(part, destination=None, seed=SEED_PILOT, target=PILOT_TARGET,
              batch_size=DEFAULT_BATCH_SIZE, retries=RETRIES):
    destination = Path(destination or DESTINATIONS[part]) / "pilot"
    destination.mkdir(parents=True, exist_ok=True)
    selection, method = select_pilot(part, seed=seed, target=target)
    selection.to_parquet(destination / "selected_ids.parquet", index=False)
    write_json(destination / "pilot_selection.json", method)
    ids = selection["source_id"].to_numpy(dtype="int64")
    batches_dir = destination / "batches"
    run = run_batches(
        part, ids, batches_dir, batch_size=batch_size, retries=retries,
        verbose=True, label="pilot"
    )
    if run["batches_failed"]:
        write_json(destination / "pilot_report.json", {"run": run, "complete": False})
        return 1
    frame, coverage = merge_batches(batches_dir, ids, part)
    if not coverage["complete"]:
        write_json(destination / "pilot_report.json", {"run": run, "coverage": coverage, "complete": False})
        return 1
    record = write_table(destination / MERGED_NAMES[part], frame, part)
    summary = summarize_pilot(part, frame, selection)
    requested_total = EXPECTED_ROWS[part]
    planned_batches = int(np.ceil(requested_total / batch_size))
    observed_batches = max(run["batches_done"], 1)
    observed_seconds = max(run["duration_s"], 0.001)
    observed_rows = max(run["rows_validated"], 1)
    report = {
        "utc": utc_now(),
        "acquisition": "ACQ03a" if part == "a" else "ACQ03b",
        "endpoint": TAP_ENDPOINT,
        "complete": True,
        "seed": int(seed),
        "target": int(target),
        "batch_size": int(batch_size),
        "run": run,
        "coverage": coverage,
        "merged": record,
        "summary": summary,
        "cost_estimate": {
            "total_rows_target": requested_total,
            "planned_batches_full": planned_batches,
            "pilot_seconds_per_batch": round(observed_seconds / observed_batches, 2),
            "estimated_seconds_full": round(
                planned_batches * observed_seconds / observed_batches, 1
            ),
            "estimated_bytes_full": int(
                run["bytes_received"] / observed_rows * requested_total
            )
        }
    }
    write_json(destination / "pilot_report.json", report)
    write_json(destination / "schema.json", _schema_payload(part))
    print(json.dumps({
        "complete": True,
        "rows": summary["rows"],
        "batch_size": batch_size,
        "pilot": report["cost_estimate"],
        "nulls": summary["nulls"]
    }, indent=2))
    return 0


def run_acquire(part, batch_size=DEFAULT_BATCH_SIZE, retries=RETRIES,
                destination=None):
    destination = Path(destination or DESTINATIONS[part])
    destination.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    raw_sha = sha256_file(CATALOGUE)
    acq02_sha = sha256_file(ACQ02)
    if raw_sha != EXPECTED_CATALOGUE_SHA:
        raise ACQ03Error("empreinte du catalogue brut differente de l'attendu")
    if acq02_sha != EXPECTED_ACQ02_SHA:
        raise ACQ03Error("empreinte ACQ02 differente de l'attendu")
    ids = catalogue_ids(CATALOGUE)
    if len(ids) != EXPECTED_ROWS["a"]:
        raise ACQ03Error(f"catalogue : {len(ids)} lignes au lieu de {EXPECTED_ROWS['a']}")
    if part == "b":
        acq02 = pd.read_parquet(ACQ02, columns=["source_id", "astrometry_origin"])
        se_ids = np.sort(
            acq02.loc[
                acq02["astrometry_origin"] == "gaia_source_environment", "source_id"
            ].to_numpy(dtype="int64")
        )
        if len(se_ids) != EXPECTED_ROWS["b"]:
            raise ACQ03Error(
                f"population SE : {len(se_ids)} lignes au lieu de {EXPECTED_ROWS['b']}"
            )
        if not np.isin(se_ids, ids).all():
            raise ACQ03Error("identifiants SE absents du catalogue local")
        ids = se_ids
    print(f"ACQ03{part} : {len(ids)} identifiants, lots de {batch_size}", flush=True)
    run = run_batches(part, ids, destination, batch_size=batch_size, retries=retries)
    payload = {
        "acquisition": "ACQ03a" if part == "a" else "ACQ03b",
        "utc": utc_now(),
        "endpoint": TAP_ENDPOINT,
        "catalogue": str(CATALOGUE),
        "catalogue_sha256": raw_sha,
        "catalogue_rows": int(len(catalogue_ids(CATALOGUE))),
        "acq02": str(ACQ02),
        "acq02_sha256": acq02_sha,
        "columns": columns(part),
        "schema": _schema_payload(part),
        "duration_total_s": round(time.perf_counter() - started, 1),
        **run
    }
    write_json(destination / "schema.json", _schema_payload(part))
    if run["batches_failed"]:
        payload["merged"] = None
        write_json(destination / "acquisition.json", payload)
        print(f"Echecs : {run['batches_failed']}", flush=True)
        return 1
    try:
        frame, coverage = merge_batches(destination, ids, part)
    except ACQ03Error as error:
        payload["merged"] = None
        payload["merge_error"] = str(error)
        write_json(destination / "acquisition.json", payload)
        print(f"Assemblage refuse : {error}", flush=True)
        return 1
    if not coverage["complete"]:
        payload["merged"] = None
        payload["coverage"] = coverage
        write_json(destination / "acquisition.json", payload)
        print("Couverture incomplete", flush=True)
        return 1
    record = write_table(destination / MERGED_NAMES[part], frame, part)
    payload.update({
        "merged": {**record, "path": str(destination / MERGED_NAMES[part])},
        "coverage": coverage
    })
    write_json(destination / "acquisition.json", payload)
    validate = validate_part(part, destination, ids)
    write_json(destination / "validation.json", validate)
    print(
        f"Table assemblee : {MERGED_NAMES[part]} | {record['rows']} lignes | "
        f"{record['bytes']} octets | {record['sha256']}",
        flush=True
    )
    return 0 if validate["ok"] else 1


def validate_part(part, destination, ids):
    destination = Path(destination)
    problems = []
    batch_files = existing_batches(destination)
    # Verify each cached batch generally, independent of the current batch size.
    frames = []
    seen = set()
    for name, path in batch_files.items():
        try:
            frame = read_batch(path, part)
        except Exception as error:
            problems.append(f"{name}: illisible ({error})")
            continue
        if frame["source_id"].duplicated().any():
            problems.append(f"{name}: doublons")
        known = set(frame["source_id"].astype("int64").tolist())
        if seen & known:
            problems.append(f"{name}: identifiants deja presents dans un autre lot")
        seen |= known
        frames.append(frame)
    all_ids = np.sort(np.asarray(ids, dtype="int64"))
    missing = np.setdiff1d(all_ids, np.array(sorted(seen), dtype="int64"))
    unexpected = np.setdiff1d(np.array(sorted(seen), dtype="int64"), all_ids)
    if len(missing):
        problems.append(f"{len(missing)} identifiants absents des lots")
    if len(unexpected):
        problems.append(f"{len(unexpected)} identifiants inattendus dans les lots")
    merged_path = destination / MERGED_NAMES[part]
    manifest_path = destination / "acquisition.json"
    merged_info = {"exists": False}
    if not merged_path.is_file():
        problems.append("fichier assemble absent")
    elif not manifest_path.is_file():
        problems.append("manifeste acquisition.json absent")
    else:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        problems.extend(validate_manifest_file(merged_path, manifest, part))
        table = pq.read_table(merged_path)
        merged_ids = table.column("source_id").to_numpy().astype("int64")
        if len(np.unique(merged_ids)) != len(merged_ids):
            problems.append("identifiants en doublon dans la table assemblee")
        if not np.array_equal(np.sort(merged_ids), all_ids):
            problems.append("couverture de la table assemblee differente de la cible")
        merged_info = {
            "exists": True,
            "rows": int(table.num_rows),
            "bytes": merged_path.stat().st_size,
            "sha256": sha256_file(merged_path),
            "manifest_sha256": manifest.get("merged", {}).get("sha256"),
            "schema_ok": table.schema.equals(
                arrow_schema(part), check_metadata=False
            )
        }
    return {
        "utc": utc_now(),
        "acquisition": "ACQ03a" if part == "a" else "ACQ03b",
        "ok": not problems,
        "problems": problems,
        "batches": len(batch_files),
        "rows_in_batches": len(seen),
        "expected_rows": int(len(all_ids)),
        "missing": int(len(missing)),
        "unexpected": int(len(unexpected)),
        "merged": merged_info
    }


def run_verify(part, destination=None):
    destination = Path(destination or DESTINATIONS[part])
    ids = catalogue_ids(CATALOGUE)
    if part == "b":
        acq02 = pd.read_parquet(ACQ02, columns=["source_id", "astrometry_origin"])
        ids = np.sort(
            acq02.loc[
                acq02["astrometry_origin"] == "gaia_source_environment", "source_id"
            ].to_numpy(dtype="int64")
        )
    report = validate_part(part, destination, ids)
    write_json(destination / "validation.json", report)
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


def build_parser():
    parser = argparse.ArgumentParser(description="ACQ03 — enrichissements DR4")
    parser.add_argument("command", choices=["pilot", "acquire", "verify"])
    parser.add_argument("--part", choices=["a", "b"], required=True)
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    parser.add_argument("--retries", type=int, default=RETRIES)
    parser.add_argument("--dest", default=None)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.command == "pilot":
            return run_pilot(
                args.part, destination=args.dest,
                batch_size=args.batch_size, retries=args.retries
            )
        if args.command == "acquire":
            return run_acquire(
                args.part, batch_size=args.batch_size,
                retries=args.retries, destination=args.dest
            )
        return run_verify(args.part, destination=args.dest)
    except KeyboardInterrupt:
        print("Interrompu : les lots deja ecrits sont conserves.")
        return 1
    except ACQ03Error as error:
        print(f"ERREUR ACQ03 : {error}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
