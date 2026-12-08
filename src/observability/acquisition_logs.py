"""Archivage et extraction des journaux texte d'acquisition (OBS01-FINAL).

Les journaux du terminal sont la seule trace des sessions anterieures a la
journalisation structuree. Ils sont archives **octet pour octet**, hors du
depot, dans ``<release>/logs/archive/<UTC>/originals/``, avec leur SHA-256, et
analyses dans ``extracted/``.

Ce que l'extraction peut affirmer
---------------------------------
- les lignes de progression donnent l'index, le statut, les sources ajoutees,
  le total cumule, la duree de la region, l'estimation restante et le debit ;
- la ligne ``Telechargement niveau L, region P...`` qui precede une progression
  donne le niveau et le pixel de la region telechargee ;
- une ligne ``CACHE`` n'est precedee d'aucune annonce de region : son pixel est
  **inconnu**, et il est enregistre comme tel plutot que devine ;
- les subdivisions, les bilans et les tentatives HTTP sont lus tels quels.

Ce que l'extraction ne peut pas affirmer
----------------------------------------
Un journal texte ne contient ni les octets transferes, ni les erreurs TAP
detaillees, ni les retries qui n'ont pas imprime de ligne. L'absence d'une
information est declaree, jamais comblee. En particulier, l'absence de ligne de
timeout ne prouve pas l'absence de timeout.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from src.observability.journal import redact

HEADER_PATTERNS = {
    "release": re.compile(r"^Release : (?P<value>\S+) \((?P<table>[^)]+)\)$"),
    "storage_root": re.compile(r"^Stockage local : (?P<value>.+)$"),
    "mode": re.compile(r"^Mode : (?P<value>\S+)$"),
    "radius_cli": re.compile(r"^Rayon : (?P<value>[0-9.]+) pc$"),
    "offline": re.compile(r"^Hors ligne : (?P<value>\S+)$"),
    "radius_selection": re.compile(r"^Rayon de selection : (?P<value>[0-9.]+) pc$"),
    "healpix_level": re.compile(r"^Niveau HEALPix initial : (?P<value>\d+)$"),
    "regions_planned": re.compile(r"^Regions a traiter : (?P<value>\d+)$"),
    "full_sky": re.compile(r"^Ciel entier : (?P<value>True|False)$")
}

DOWNLOAD_RE = re.compile(
    r"^Telechargement niveau (?P<level>\d+), region (?P<pixel>\d+)\.\.\.$"
)

SUBDIVISION_RE = re.compile(
    r"^SUBDIVISION : niveau (?P<level>\d+), pixel (?P<pixel>\d+)"
    r" -> 4 sous-regions$"
)

SUBDIVISION_CACHE_RE = re.compile(
    r"^SUBDIVISION EN CACHE : niveau (?P<level>\d+), pixel (?P<pixel>\d+)$"
)

SUBDIVISION_RECOVERED_RE = re.compile(
    r"^SUBDIVISION RECUPEREE : niveau (?P<level>\d+), pixel (?P<pixel>\d+)"
    r" \| (?P<caches>\d+) caches$"
)

PROGRESS_RE = re.compile(
    r"^\[[#-]+\]\s+(?P<percent>[0-9.]+)% \| (?P<index>\d+)/(?P<total>\d+) \| "
    r"(?P<status>CACHE|TELECHARGE|MIXTE) \| \+(?P<added>\d+) sources \| "
    r"Total : (?P<cumulative>\d+) \| (?P<duration>[0-9.]+)s \| "
    r"Restant : (?P<eta>.+) \| Debit : (?P<rate>.+)$"
)

TOTAL_PATTERNS = {
    "sources": re.compile(r"^Sources : (?P<value>\d+)$"),
    "regions_initial": re.compile(r"^Regions initiales : (?P<value>\d+)$"),
    "regions_downloaded": re.compile(r"^Regions telechargees : (?P<value>\d+)$"),
    "regions_cached": re.compile(r"^Regions en cache : (?P<value>\d+)$"),
    "duration_s": re.compile(r"^Duree : (?P<value>[0-9.]+)s$"),
    "storage_mib": re.compile(r"^Stockage : (?P<value>[0-9.]+) Mio$"),
    "http_attempts": re.compile(r"^Tentatives HTTP : (?P<value>\d+)/(?P<budget>\d+)$"),
    "catalogue": re.compile(r"^Catalogue sauvegarde : (?P<value>.+)$")
}

ERROR_MARKERS = (
    "Delai reseau depasse",
    "Erreur reseau",
    "Erreur TAP",
    "Cache invalide",
    "Cache scientifiquement invalide",
    "Limite de stockage",
    "Espace disque libre insuffisant"
)


def utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def sha256_file(path, chunk=1024 * 1024) -> str:
    digest = sha256()

    with Path(path).open("rb") as handle:

        for block in iter(lambda: handle.read(chunk), b""):
            digest.update(block)

    return digest.hexdigest()


def parse_rate(text):
    """``N sources/s`` -> N ; ``N/A`` -> None."""

    match = re.match(r"^(?P<value>[0-9.]+) sources/s$", text.strip())

    return float(match.group("value")) if match else None


def parse_eta(text):
    """``~6min 12s`` -> 372.0 ; ``0s`` -> 0.0 ; ``Calcul en cours`` -> None."""

    text = text.strip()

    if text == "Calcul en cours":
        return None

    match = re.match(r"^~?(?:(?P<minutes>\d+)min )?(?P<seconds>\d+)s$", text)

    if not match:
        return None

    minutes = int(match.group("minutes") or 0)
    seconds = int(match.group("seconds") or 0)

    return float(minutes * 60 + seconds)


def extract_session(text, source_name=None):

    header = {}
    regions = []
    subdivisions = []
    totals = {}
    errors = []
    unparsed = 0
    announced = None

    for index, raw in enumerate(text.splitlines(), start=1):

        line = raw.strip()

        if not line:
            continue

        matched = False

        for field, pattern in HEADER_PATTERNS.items():

            match = pattern.match(line)

            if match:

                groups = match.groupdict()
                value = groups["value"]

                if field in ("radius_cli", "radius_selection"):
                    value = float(value)
                elif field in ("healpix_level", "regions_planned"):
                    value = int(value)
                elif field == "full_sky":
                    value = value == "True"
                elif field == "storage_root":
                    value = redact(value)
                elif field in ("release", "table"):
                    pass

                header[field] = value

                if "table" in groups:
                    header["source_table"] = groups["table"]

                matched = True
                break

        if matched:
            continue

        match = DOWNLOAD_RE.match(line)

        if match:
            announced = {
                "level": int(match.group("level")),
                "pixel": int(match.group("pixel"))
            }
            continue

        match = PROGRESS_RE.match(line)

        if match:
            groups = match.groupdict()
            status = groups["status"]

            known = announced if status != "CACHE" else None

            regions.append(
                {
                    "index": int(groups["index"]),
                    "total": int(groups["total"]),
                    "percent": float(groups["percent"]),
                    "status": status,
                    "sources_added": int(groups["added"]),
                    "cumulative_sources": int(groups["cumulative"]),
                    "duration_s": float(groups["duration"]),
                    "eta_s": parse_eta(groups["eta"]),
                    "rate_sources_s": parse_rate(groups["rate"]),
                    "level": known["level"] if known else None,
                    "pixel": known["pixel"] if known else None,
                    "region_known": known is not None
                }
            )

            announced = None
            continue

        match = SUBDIVISION_RE.match(line)

        if match:
            subdivisions.append(
                {
                    "level": int(match.group("level")),
                    "pixel": int(match.group("pixel")),
                    "kind": "overflow",
                    "cached_regions": None
                }
            )
            continue

        match = SUBDIVISION_CACHE_RE.match(line)

        if match:
            subdivisions.append(
                {
                    "level": int(match.group("level")),
                    "pixel": int(match.group("pixel")),
                    "kind": "cached",
                    "cached_regions": None
                }
            )
            continue

        match = SUBDIVISION_RECOVERED_RE.match(line)

        if match:
            subdivisions.append(
                {
                    "level": int(match.group("level")),
                    "pixel": int(match.group("pixel")),
                    "kind": "recovered",
                    "cached_regions": int(match.group("caches"))
                }
            )
            continue

        matched_total = False

        for field, pattern in TOTAL_PATTERNS.items():

            match = pattern.match(line)

            if not match:
                continue

            groups = match.groupdict()
            value = groups["value"]

            if field in ("sources", "regions_initial", "regions_downloaded",
                         "regions_cached", "http_attempts"):
                value = int(value)
            elif field in ("duration_s", "storage_mib"):
                value = float(value)
            elif field == "catalogue":
                value = redact(value)

            totals[field] = value

            if field == "http_attempts":
                totals["http_budget"] = int(groups["budget"])

            matched_total = True
            break

        if matched_total:
            continue

        if any(marker in line for marker in ERROR_MARKERS):
            errors.append({"line": index, "text": redact(line)})
            continue

        if line.startswith("=== "):
            continue

        unparsed += 1

    return {
        "source": source_name,
        "header": header,
        "regions": regions,
        "subdivisions": subdivisions,
        "errors": errors,
        "totals": totals,
        "unparsed_lines": unparsed
    }


def summarise(session):
    """Statistiques derivees, cache et telechargement separes."""

    regions = session["regions"]

    def subset(statuses):
        return [region for region in regions if region["status"] in statuses]

    def durations(entries):
        return [entry["duration_s"] for entry in entries]

    downloads = subset({"TELECHARGE", "MIXTE"})
    cached = subset({"CACHE"})

    download_seconds = sum(durations(downloads))
    cached_seconds = sum(durations(cached))
    download_sources = sum(region["sources_added"] for region in downloads)

    rates = [
        region["rate_sources_s"]
        for region in downloads
        if region["rate_sources_s"] is not None
    ]

    etas = [
        region["eta_s"]
        for region in regions
        if region["eta_s"] is not None
    ]

    return {
        "progress_lines": len(regions),
        "downloaded_regions": len(downloads),
        "cached_regions": len(cached),
        "download_seconds": download_seconds,
        "cached_seconds": cached_seconds,
        "download_sources": download_sources,
        "cumulative_sources": (
            regions[-1]["cumulative_sources"] if regions else None
        ),
        "mean_download_s": (
            download_seconds / len(downloads) if downloads else None
        ),
        "throughput_sources_s": (
            download_sources / download_seconds if download_seconds else None
        ),
        "rate_reported_min": min(rates) if rates else None,
        "rate_reported_max": max(rates) if rates else None,
        "eta_first_s": etas[0] if etas else None,
        "eta_last_s": etas[-1] if etas else None,
        "regions_with_unknown_pixel": sum(
            1 for region in regions if not region["region_known"]
        ),
        "totals": session["totals"],
        "subdivisions": len(session["subdivisions"]),
        "errors_logged": len(session["errors"])
    }


def archive_logs(paths, data_dir, release="DR4", output_root=None):
    """Copie les journaux, les hache et ecrit l'extraction, sans modification."""

    archived_utc = utc_now()
    # Nom de dossier sans deux-points : interdit sous Windows.
    stamp = (
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    )
    root = Path(output_root or Path(data_dir) / "logs" / "archive") / stamp

    originals = root / "originals"
    extracted = root / "extracted"
    originals.mkdir(parents=True, exist_ok=True)
    extracted.mkdir(parents=True, exist_ok=True)

    entries = []

    for path in paths:

        path = Path(path)
        payload = path.read_bytes()
        digest = sha256(payload).hexdigest()

        target = originals / path.name
        counter = 1

        while target.exists():
            target = originals / f"{path.stem}_{counter}{path.suffix}"
            counter += 1

        target.write_bytes(payload)

        text = payload.decode("utf-8", errors="replace")
        session = extract_session(text, source_name=path.name)
        session["summary"] = summarise(session)
        session["sha256"] = digest
        session["bytes"] = len(payload)
        session["archived_as"] = target.name

        (extracted / f"{target.stem}.json").write_text(
            json.dumps(session, ensure_ascii=False, indent=1),
            encoding="utf-8"
        )

        entries.append(
            {
                "original_name": path.name,
                "archived_as": target.name,
                "bytes": len(payload),
                "sha256": digest,
                "extracted_as": f"{target.stem}.json",
                "summary": session["summary"]
            }
        )

    manifest = {
        "archive_version": 1,
        "release": release,
        "archived_utc": archived_utc,
        "originals_modified": False,
        "entries": entries
    }

    (root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1),
        encoding="utf-8"
    )

    return {"root": root, "manifest": manifest}


def compare_with_manifest(sessions, manifest):
    """Compare les totaux des journaux au manifeste verifie."""

    totals = manifest["totals"]
    tree = manifest["healpix_tree"]
    findings = []

    for session in sessions:

        summary = session["summary"]
        logged = summary["totals"]

        if logged.get("sources") is not None:
            findings.append(
                {
                    "item": "sources",
                    "journal": logged["sources"],
                    "manifest": totals["catalogue_rows"],
                    "equal": logged["sources"] == totals["catalogue_rows"]
                }
            )

        regions = None

        if (
            logged.get("regions_downloaded") is not None
            and logged.get("regions_cached") is not None
        ):
            regions = logged["regions_downloaded"] + logged["regions_cached"]

        findings.append(
            {
                "item": "regions_finales",
                "journal": regions,
                "manifest": tree["terminal_regions"],
                "equal": regions == tree["terminal_regions"] if regions else None
            }
        )

        findings.append(
            {
                "item": "regions_initiales",
                "journal": logged.get("regions_initial"),
                "manifest": tree["initial_regions_expected"],
                "equal": (
                    logged.get("regions_initial") == tree["initial_regions_expected"]
                    if logged.get("regions_initial") is not None
                    else None
                )
            }
        )

        findings.append(
            {
                "item": "subdivisions_vues_dans_le_texte",
                "journal": summary["subdivisions"],
                "manifest": tree["internal_regions"],
                "equal": None,
                "note": (
                    "un journal texte ne voit que les subdivisions imprimees ; "
                    "l'ecart n'est pas une incoherence"
                )
            }
        )

    return findings
