"""ACQ02 — acquisition des colonnes astrometriques manquantes, par identifiant.

Le catalogue local n'est jamais modifie : l'enrichissement est ecrit dans un
repertoire separe, un fichier par lot, puis assemble en une table jointe par
``source_id``.

    python -m tools.enrich_dr4 --dry-run          # inventaire, aucune requete
    python -m tools.enrich_dr4                    # acquisition complete
    python -m tools.enrich_dr4 --verify           # relit et revalide tout
    python -m tools.enrich_dr4 --limit 3          # sonde de trois lots

Codes de sortie : 0 tout est acquis et verifie, 1 acquisition incomplete ou
verification en echec, 2 argument ou catalogue invalide.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from config.settings import DATA_DIR, GAIA_TAP_URL
from src.catalogs.enrichment import (
    COLUMNS,
    DEFAULT_BATCH_SIZE,
    SOURCE_TABLE,
    EnrichmentError,
    Progress,
    batch_name,
    build_query,
    catalogue_ids,
    existing_batches,
    merge_batches,
    parse_batch,
    plan_batches,
    read_batch,
    sha256_file,
    utc_now,
    write_batch,
    write_manifest,
    write_table
)
from src.storage.acquisition_lock import acquisition_lock

CATALOGUE = Path(DATA_DIR) / "DR4" / "raw" / "gaia_dr4_full_sky_100pc.parquet"
DEST = Path(DATA_DIR) / "DR4" / "enrichment" / "acq02"
MERGED = "gaia_dr4_astrometry_origin.parquet"

# Reference connue du catalogue local : une empreinte differente est signalee,
# pas corrigee.
EXPECTED_ROWS = 1_864_797

# Sobriete imposee : une requete a la fois, retrait progressif.
TIMEOUT = 60
RETRIES = 3
BACKOFF = 5.0
MAX_BACKOFF = 120.0


def fetch_batch(ids, retries=RETRIES, timeout=TIMEOUT, endpoint=GAIA_TAP_URL):

    """Une requete, plusieurs tentatives, jamais deux en parallele."""

    query = build_query(ids)
    url = endpoint.rstrip("/") + "/sync"
    last = None

    for attempt in range(1, retries + 1):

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

            if response.status_code == 429:

                wait = min(
                    float(response.headers.get("Retry-After", BACKOFF * attempt)),
                    MAX_BACKOFF
                )

                print(f"  429 sur ce lot, pause {wait:.0f} s")
                time.sleep(wait)
                last = RuntimeError("429")
                continue

            response.raise_for_status()

            payload = response.json()

            names = [entry["name"] for entry in payload["metadata"]]
            frame = pd.DataFrame(payload["data"], columns=names)

            return frame, {
                "seconds": time.perf_counter() - started,
                "bytes": len(response.content),
                "attempts": attempt
            }

        except Exception as caught:

            last = caught
            wait = min(BACKOFF * (2 ** (attempt - 1)), MAX_BACKOFF)

            print(
                f"  tentative {attempt}/{retries} en echec "
                f"({type(caught).__name__})"
            )

            if attempt < retries:
                print(f"  nouvelle tentative dans {wait:.0f} s")
                time.sleep(wait)

    raise EnrichmentError(
        f"lot abandonne apres {retries} tentatives : {type(last).__name__}"
    )


def verify_directory(directory, catalogue) -> dict:
    """Relit chaque lot et verifie schema, unicite et appartenance."""

    directory = Path(directory)
    batches = existing_batches(directory)

    problems = []
    rows = 0

    for name, path in batches.items():

        try:
            frame = read_batch(path)

        except Exception as caught:

            problems.append({"file": name, "problem": f"illisible: {caught}"})
            continue

        if frame["source_id"].duplicated().any():
            problems.append({"file": name, "problem": "identifiants en doublon"})

        rows += len(frame)

    return {
        "batches": len(batches),
        "rows": rows,
        "problems": problems
    }


def run(args) -> int:

    catalogue = Path(args.catalogue)

    if not catalogue.is_file():
        print(f"Catalogue introuvable : {catalogue}")
        return 2

    ids = catalogue_ids(catalogue)

    if args.expected_rows and len(ids) != args.expected_rows:
        print(
            f"Attention : {len(ids)} lignes, {args.expected_rows} attendues"
        )

    batches = plan_batches(ids, args.batch_size)

    if args.limit:
        batches = batches[: args.limit]

    directory = Path(args.dest)
    merged = directory / MERGED

    print(f"Catalogue   : {catalogue}")
    print(f"Empreinte   : {sha256_file(catalogue)}")
    print(f"Sources     : {len(ids)}")
    print(f"Lots        : {len(batches)} de {args.batch_size}")
    print(f"Destination : {directory}")
    print(f"Colonnes    : {', '.join(COLUMNS)}")
    print(f"Requete     : SELECT ... FROM {SOURCE_TABLE} WHERE source_id IN (...)")

    if args.dry_run:

        print("Mode inventaire : aucune requete, aucun fichier ecrit.")

        return 0

    if args.verify:

        report = verify_directory(directory, catalogue)

        print(f"Lots relus   : {report['batches']}")
        print(f"Lignes       : {report['rows']}")

        for problem in report["problems"]:
            print(f"  PROBLEME {problem['file']} : {problem['problem']}")

        if not report["problems"]:

            _, coverage = merge_batches(directory, ids)

            print(f"Couverture   : {coverage['rows']}/{coverage['expected']}")
            print(f"Manquants    : {coverage['missing']}")

            return 0 if coverage["complete"] else 1

        return 1

    directory.mkdir(parents=True, exist_ok=True)

    failures = directory / "failures.jsonl"

    progress = Progress(len(batches), len(ids))

    started = time.perf_counter()

    with acquisition_lock():

        for index, batch in enumerate(batches, start=1):

            name = batch_name(batch)
            path = directory / name

            if path.exists():

                try:
                    frame = read_batch(path)

                except Exception as caught:

                    print(f"[{index}] {name} illisible ({caught}), reprise")
                    path.unlink()
                    continue

                if not np.isin(frame["source_id"].to_numpy(), batch).all():

                    print(f"[{index}] {name} ne correspond pas au lot, reprise")
                    path.unlink()
                    continue

                progress.add(len(frame), path.stat().st_size, resumed=True)
                print(progress.line())
                continue

            try:

                raw, meta = fetch_batch(batch, retries=args.retries)

                frame, report = parse_batch(raw, batch)

                if report["missing"]:
                    raise EnrichmentError(
                        f"{report['missing']} source(s) sans reponse"
                    )

                record = write_batch(path, frame)

            except Exception as error:

                # Un lot qui echoue ne doit jamais arreter un passage d'une
                # heure : il est enregistre et le suivant continue.
                progress.fail()

                with failures.open("a", encoding="utf-8") as handle:
                    handle.write(
                        json.dumps(
                            {
                                "utc": utc_now(),
                                "batch": name,
                                "first_id": int(batch[0]),
                                "size": int(len(batch)),
                                "error": str(error)
                            },
                            ensure_ascii=False
                        ) + "\n"
                    )

                print(f"[{index}] {name} ECHEC : {error}")
                continue

            progress.add(len(frame), record["bytes"] + meta["bytes"])

            print(
                progress.line()
                + f" {meta['seconds']:.2f} s"
                + f" {' + '.join(report['origins'])}"
            )

    elapsed = time.perf_counter() - started

    print()
    print(progress.line())
    print(f"Duree reelle : {elapsed:.1f} s")
    print(f"Debit        : {progress.rate():.1f} lignes/s")

    if progress.failed:
        print(f"Lots echoues : {progress.failed} (voir {failures.name})")

    payload = {
        "acquisition": "ACQ02",
        "utc": utc_now(),
        "catalogue": str(catalogue),
        "catalogue_sha256": sha256_file(catalogue),
        "catalogue_rows": int(len(ids)),
        "table": SOURCE_TABLE,
        "endpoint": GAIA_TAP_URL,
        "columns": COLUMNS,
        "batch_size": args.batch_size,
        "batches_planned": len(batches),
        "batches_done": progress.done - progress.failed,
        "batches_failed": progress.failed,
        "batches_resumed": progress.resumed,
        "rows_validated": progress.rows,
        "bytes_received": progress.bytes,
        "duration_s": round(elapsed, 1),
        "rows_per_second": round(progress.rate(), 1)
    }

    if args.no_merge:

        write_manifest(directory / "acquisition.json", payload)
        print("Assemblage non demande (--no-merge).")

        return 0 if progress.failed == 0 else 1

    try:

        frame, coverage = merge_batches(directory, ids)

    except EnrichmentError as error:

        print(f"Assemblage refuse : {error}")
        payload["merged"] = None
        write_manifest(directory / "acquisition.json", payload)

        return 1

    record = write_table(merged, frame)

    origins = (
        frame["astrometry_origin"].value_counts().sort_index().to_dict()
    )

    payload.update(
        {
            "merged": {**record, "path": str(merged)},
            "coverage": coverage,
            "origins": {str(key): int(value) for key, value in origins.items()}
        }
    )

    write_manifest(directory / "acquisition.json", payload)

    print(f"Table assemblee : {merged}")
    print(f"Lignes          : {record['rows']}")
    print(f"Empreinte       : {record['sha256']}")
    print(f"Couverture      : {coverage['rows']}/{coverage['expected']}")
    print(f"Manquants       : {coverage['missing']}")

    for origin, count in payload["origins"].items():
        print(f"  {origin:32s} {count:>10d}")

    if not coverage["complete"]:
        print("Acquisition incomplete : relancer la meme commande reprend les lots.")
        return 1

    print("Acquisition complete et verifiee.")

    return 0 if progress.failed == 0 else 1


def main(argv=None):

    parser = argparse.ArgumentParser(
        description="Enrichissement astrometrique DR4 par identifiant"
    )

    parser.add_argument("--catalogue", default=str(CATALOGUE))
    parser.add_argument("--dest", default=str(DEST))
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--retries", type=int, default=RETRIES)
    parser.add_argument("--expected-rows", type=int, default=EXPECTED_ROWS)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--no-merge", action="store_true")

    args = parser.parse_args(argv)

    try:
        return run(args)

    except KeyboardInterrupt:

        print("Interrompu : les lots deja ecrits sont conserves.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
