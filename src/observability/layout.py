"""Architecture de stockage et capacite (OBS01).

Les chemins existants ne bougent pas : DR3 reste a la racine de ``DATA_DIR``
(``raw/``, ``cache/gaia_dr3/...``), DR4 dans ``DATA_DIR/DR4``. Les espaces
d'observabilite s'ajoutent a la racine, communs aux releases :

```
<DATA_DIR>/raw/                 catalogues bruts DR3 (inchange)
<DATA_DIR>/cache/               caches DR3 (inchange)
<DATA_DIR>/logs/                journaux serveur + acquisition/<release>/*.jsonl
<DATA_DIR>/audits/              rapports d'audit existants
<DATA_DIR>/manifests/           inventaires verifies par release
<DATA_DIR>/stats/               statistiques et cartes HEALPix par release
<DATA_DIR>/validations/         rapports de validation scientifique
<DATA_DIR>/derived/             produits derives reproductibles
<DATA_DIR>/benchmarks/          mesures de performance (JSON Lines)
<DATA_DIR>/DR4/                 release DR4 : raw/, processed/, cache/, verrou
```

Aucune migration destructive : ``ensure_layout`` ne cree que les repertoires
absents. Les donnees volumineuses restent hors de Git, sans exception.

Reproductible contre irremplacable
----------------------------------
Un cache est reproductible : il se re-obtient par requete, au prix du reseau.
Un catalogue brut ne l'est pas exactement : la selection ``TOP n`` sans
``ORDER BY`` fait qu'une nouvelle requete peut rendre un sous-ensemble
different. La sauvegarde prioritaire est donc le catalogue brut et les
manifestes qui l'attestent, pas le cache.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from config.settings import DATA_DIR, MAX_STORAGE_BYTES, MIN_FREE_BYTES

SPACES = {
    "raw": "raw",
    "cache": "cache",
    "processed": "processed",
    "derived": "derived",
    "manifests": "manifests",
    "stats": "stats",
    "validations": "validations",
    "logs": "logs",
    "benchmarks": "benchmarks",
    "audits": "audits"
}

# Espaces dont le contenu ne peut pas etre regenere a l'identique.
IRREPLACEABLE = ("raw", "manifests", "stats", "validations")
REPRODUCIBLE = ("cache", "derived", "processed")
SMALL = ("logs", "benchmarks", "audits")


def ensure_layout(data_dir=None) -> dict:
    """Cree les repertoires manquants, sans jamais en supprimer ni deplacer."""

    root = Path(data_dir or DATA_DIR)
    created = []

    for name, relative in SPACES.items():

        path = root / relative

        if not path.exists():
            path.mkdir(parents=True, exist_ok=True)
            created.append(str(path))

    return {"root": str(root), "created": created, "spaces": SPACES}


def measure(path) -> dict:
    """Octets et nombre de fichiers d'un sous-arbre."""

    path = Path(path)
    total = 0
    files = 0

    if not path.exists():
        return {"bytes": 0, "files": 0, "exists": False}

    for entry in path.rglob("*"):

        if entry.is_file():
            total += entry.stat().st_size
            files += 1

    return {"bytes": total, "files": files, "exists": True}


def space_report(data_dir=None) -> dict:
    root = Path(data_dir or DATA_DIR)

    return {
        name: {"path": str(root / relative), **measure(root / relative)}
        for name, relative in SPACES.items()
    }


def release_report(release) -> dict:
    """Empreinte disque d'une release, catalogue et cache separes."""

    raw = measure(release.raw_dir)
    cache = measure(release.cache_dir)

    return {
        "release": release.name,
        "raw": raw,
        "cache": cache,
        "total_bytes": raw["bytes"] + cache["bytes"]
    }


def capacity_report(data_dir=None) -> dict:
    """Capacite disponible et marge avant les seuils du projet."""

    root = Path(data_dir or DATA_DIR)
    usage = shutil.disk_usage(root)
    used = sum(space["bytes"] for space in space_report(root).values())

    free = usage.free

    return {
        "root": str(root),
        "data_bytes": used,
        "data_limit_bytes": MAX_STORAGE_BYTES,
        "data_headroom_bytes": MAX_STORAGE_BYTES - used,
        "disk_total_bytes": usage.total,
        "disk_used_bytes": usage.used,
        "disk_free_bytes": free,
        "min_free_bytes": MIN_FREE_BYTES,
        "free_headroom_bytes": free - MIN_FREE_BYTES,
        "saturated": used >= MAX_STORAGE_BYTES or free <= MIN_FREE_BYTES
    }


def backup_estimate(data_dir=None) -> dict:
    """Besoin de sauvegarde, separe par nature de donnee."""

    root = Path(data_dir or DATA_DIR)
    report = space_report(root)

    def total(names):
        return sum(report[name]["bytes"] for name in names if name in report)

    releases = {}

    for release_dir in sorted(root.iterdir()) if root.is_dir() else []:

        if not release_dir.is_dir() or release_dir.name in SPACES.values():
            continue

        releases[release_dir.name] = {
            "raw_bytes": measure(release_dir / "raw")["bytes"],
            "cache_bytes": measure(release_dir / "cache")["bytes"]
        }

    irreplaceable = total(IRREPLACEABLE) + sum(
        entry["raw_bytes"] for entry in releases.values()
    )
    reproducible = total(REPRODUCIBLE) + sum(
        entry["cache_bytes"] for entry in releases.values()
    )
    small = total(SMALL)

    return {
        "irreplaceable_bytes": irreplaceable,
        "reproducible_bytes": reproducible,
        "small_bytes": small,
        "total_bytes": irreplaceable + reproducible + small,
        "releases": releases,
        "note": (
            "Les caches sont reproductibles par requete ; les catalogues bruts "
            "ne le sont pas a l'identique (TOP n sans ORDER BY). Priorite de "
            "sauvegarde : raw/ + manifests/."
        )
    }
