"""Requetes TAP tracees pour la validation scientifique (DR4-02).

Chaque requete, sa duree, son statut HTTP, le nombre de lignes et la taille de
la reponse sont enregistres en JSON Lines sous ``validations/dr4_02/queries``,
afin que chaque chiffre du rapport soit reproductible et attribuable.

Regles de sobriete :
- une requete a la fois, jamais de parallelisme ;
- ``COUNT(*)`` sur un intervalle d'identifiants, sans transfert de donnees ;
- delai maximal explicite, et un depassement est enregistre comme tel : il
  n'est jamais presente comme un echec du catalogue valide ;
- aucune requete de masse : la validation n'acquisitionne pas le catalogue.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

import pandas as pd
import requests

from src.validation import QUERY_ROOT, TAP_URL

REQUEST_TIMEOUT = 120
MAX_RETRIES = 2
RETRY_DELAY = 5


def utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


class QueryLog:
    """Journal append-only des requetes de validation."""

    def __init__(self, path=None):
        self.path = Path(path or (QUERY_ROOT / "queries.jsonl"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.count = 0
        self.seconds = 0.0

    def record(self, **fields):

        payload = {"utc": utc_now(), "seq": self.count + 1}
        payload.update(fields)

        with self.path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")
            handle.flush()

        self.count += 1

        if fields.get("duration_s"):
            self.seconds += float(fields["duration_s"])

    def summary(self):
        return {
            "queries": self.count,
            "duration_s": round(self.seconds, 2),
            "path": str(self.path)
        }


def _run(adql, fmt, timeout, endpoint=None):
    started = time.perf_counter()
    response = requests.post(
        (endpoint or TAP_URL).rstrip("/") + "/sync",
        data={
            "REQUEST": "doQuery",
            "LANG": "ADQL",
            "FORMAT": fmt,
            "QUERY": adql
        },
        timeout=timeout
    )
    duration = time.perf_counter() - started
    response.raise_for_status()

    return response, duration


def count_query(adql, log, timeout=REQUEST_TIMEOUT, label=None,
                attempt_limit=MAX_RETRIES, endpoint=None):
    """``COUNT(*)`` avec un seul aller-retour et journalisation complete."""

    attempt = 0
    error = None

    while attempt < attempt_limit:

        attempt += 1

        try:

            response, duration = _run(adql, "json", timeout, endpoint)
            payload = response.json()
            value = int(payload["data"][0]["n"])

            log.record(
                kind="count",
                label=label,
                endpoint=endpoint or TAP_URL,
                adql=adql,
                attempt=attempt,
                http_status=response.status_code,
                duration_s=round(duration, 3),
                bytes=len(response.content),
                rows=1,
                count=value,
                outcome="ok"
            )

            return value, {"attempts": attempt, "duration_s": duration}

        except Exception as caught:

            error = caught
            timed_out = isinstance(caught, requests.exceptions.ReadTimeout)

            log.record(
                kind="count",
                label=label,
                adql=adql,
                attempt=attempt,
                duration_s=None,
                outcome="timeout" if timed_out else "error",
                error={"type": type(caught).__name__, "message": str(caught)[:300]}
            )

            if timed_out:
                # Un delai depasse n'est pas retente : on ne charge pas le serveur.
                break

            if attempt < attempt_limit:
                time.sleep(RETRY_DELAY * attempt)

    raise RuntimeError(
        f"Requete COUNT impossible ({label}) : {type(error).__name__}"
    ) from error


def rows_query(adql, log, timeout=REQUEST_TIMEOUT, label=None, endpoint=None):
    """Lecture d'un petit echantillon de lignes, journalisee."""

    response, duration = _run(adql, "json", timeout, endpoint)

    payload = response.json()
    names = [entry["name"] for entry in payload["metadata"]]
    frame = pd.DataFrame(payload["data"], columns=names)

    log.record(
        kind="rows",
        label=label,
        endpoint=endpoint or TAP_URL,
        adql=adql,
        attempt=1,
        http_status=response.status_code,
        duration_s=round(duration, 3),
        bytes=len(response.content),
        rows=len(frame),
        outcome="ok",
        digest=sha256(response.content).hexdigest()
    )

    return frame


def fetch_table(adql, log, label=None, timeout=300, endpoint=None):
    """Recupere une table externe complete et petite (Hipparcos)."""

    response, duration = _run(adql, "json", timeout, endpoint)

    payload = response.json()
    names = [entry["name"] for entry in payload["metadata"]]
    frame = pd.DataFrame(payload["data"], columns=names)

    log.record(
        kind="table",
        label=label,
        endpoint=endpoint or TAP_URL,
        adql=adql,
        attempt=1,
        http_status=response.status_code,
        duration_s=round(duration, 3),
        bytes=len(response.content),
        rows=len(frame),
        outcome="ok",
        digest=sha256(response.content).hexdigest()
    )

    return frame
