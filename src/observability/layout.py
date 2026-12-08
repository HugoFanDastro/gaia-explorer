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

Regenerable contre irremplacable
-------------------------------
Un cache peut etre re-obtenu par requete, au prix du reseau ; il n'est pas
pour autant demontre reproductible a l'octet pres : la selection ``TOP n`` sans
``ORDER BY`` peut rendre un autre sous-ensemble, et aucune comparaison octet
pour octet n'a ete faite entre une acquisition et sa re-execution. Un
catalogue brut n'est pas davantage reproductible. La sauvegarde prioritaire est
donc le catalogue brut et les manifestes qui l'attestent, pas le cache.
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
# Espaces regenerables par requete, mais non demontres identiques a l'octet.
REGENERABLE = ("cache", "derived", "processed")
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


def release_directories(root) -> list:
    """Sous-arbres de release (``DR4``) : hors des espaces communs."""

    root = Path(root)

    if not root.is_dir():
        return []

    return [
        path
        for path in sorted(root.iterdir())
        if path.is_dir()
        and path.name not in SPACES.values()
        and not path.name.startswith(".")
    ]


def data_measure(root) -> dict:
    """Octets de toutes les donnees : espaces communs **et** releases."""

    root = Path(root)
    bytes_total = 0
    files_total = 0

    for space in space_report(root).values():
        bytes_total += space["bytes"]
        files_total += space["files"]

    for directory in release_directories(root):

        measured = measure(directory)
        bytes_total += measured["bytes"]
        files_total += measured["files"]

    return {"bytes": bytes_total, "files": files_total}


def capacity_report(data_dir=None) -> dict:
    """Capacite disponible et marge avant les seuils du projet."""

    root = Path(data_dir or DATA_DIR)
    usage = shutil.disk_usage(root)
    used = data_measure(root)["bytes"]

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
    regenerable = total(REGENERABLE) + sum(
        entry["cache_bytes"] for entry in releases.values()
    )
    small = total(SMALL)

    return {
        "irreplaceable_bytes": irreplaceable,
        "regenerable_bytes": regenerable,
        "small_bytes": small,
        "total_bytes": irreplaceable + regenerable + small,
        "releases": releases,
        "note": (
            "Les caches sont regenerables par requete, mais aucune comparaison "
            "octet pour octet n'a demontre qu'ils sont reproductibles ; les "
            "catalogues bruts ne le sont pas non plus (TOP n sans ORDER BY). "
            "Priorite de sauvegarde : raw/ + manifests/."
        )
    }


def backup_plan(project_dir=None, data_dir=None) -> dict:
    """Volume d'une sauvegarde complete, et ce qu'exigerait une incrementale.

    Une sauvegarde incrementale verifiable suppose une reference : le manifeste
    SHA-256 d'une sauvegarde anterieure. Sans reference, aucun volume
    incremental ne peut etre affirme ; ce qui est mesurable maintenant, c'est le
    volume complet, le nombre de fichiers et le cout de lecture necessaire a la
    verification.
    """

    import subprocess

    project = Path(project_dir or Path(__file__).resolve().parents[2])
    root = Path(data_dir or DATA_DIR)

    tracked_files = 0
    tracked_bytes = 0

    try:

        listing = subprocess.run(
            ["git", "ls-files"],
            cwd=project,
            capture_output=True,
            text=True,
            check=False,
            timeout=30
        )

        if listing.returncode == 0:

            for line in listing.stdout.splitlines():

                path = project / line.strip()

                if path.is_file():
                    tracked_files += 1
                    tracked_bytes += path.stat().st_size

    except Exception:
        pass

    history = measure(project / ".git")
    venv = measure(project / ".venv")
    spaces = space_report(root)
    measured_data = data_measure(root)

    data_bytes = measured_data["bytes"]
    data_files = measured_data["files"]

    full_bytes = tracked_bytes + history["bytes"] + data_bytes

    digest_manifest_bytes = 80 * (tracked_files + history["files"] + data_files)

    return {
        "project": {
            "path": str(project),
            "tracked_files": tracked_files,
            "tracked_bytes": tracked_bytes,
            "git_history_bytes": history["bytes"],
            "git_history_files": history["files"],
            "venv_bytes_excluded": venv["bytes"],
            "venv_policy": (
                "environnement virtuel exclu : recreable depuis "
                "requirements-lock.txt"
            )
        },
        "data": {
            "path": str(root),
            "bytes": data_bytes,
            "files": data_files,
            "spaces": spaces
        },
        "full_bytes": full_bytes,
        "full_files": tracked_files + history["files"] + data_files,
        "verification_read_bytes": full_bytes,
        "incremental": {
            "baseline": "manifeste SHA-256 d'une sauvegarde anterieure",
            "available": False,
            "reason": (
                "aucune sauvegarde de reference n'existe sur ce poste : le "
                "volume incremental est la somme des fichiers dont le SHA-256 "
                "differe de celui de la reference, et il ne peut pas etre "
                "calcule sans elle"
            ),
            "digest_manifest_bytes_estimate": digest_manifest_bytes,
            "verification_cost": (
                "la verification relit tous les octets sauvegardes : "
                f"{full_bytes} octets a hacher"
            )
        }
    }
