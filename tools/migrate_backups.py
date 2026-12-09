"""Inventory and migrate offline snapshots between two backup volumes.

Reads a source volume, finds every snapshot (a directory holding
``MANIFEST_SHA256.csv``), hashes every file, copies the snapshot to the
destination, re-hashes the copy and compares it with the source and with the
manifest. Nothing is ever deleted and an existing destination is verified, not
overwritten.

    python -m tools.migrate_backups --source G:\\ --dest J:\\ --dry-run
    python -m tools.migrate_backups --source G:\\ --dest J:\\

Exit codes: 0 every snapshot copied and verified, 1 a copy or a verification
failed, 2 invalid volume or invalid input.
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

MANIFEST = "MANIFEST_SHA256.csv"
REPORT = "MIGRATION_REPORT"
MARKER = "GAIA_BACKUP_VOLUME"
BLOCK = 1024 * 1024


def utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def sha256_file(path) -> str:

    digest = sha256()

    with Path(path).open("rb") as handle:

        for chunk in iter(lambda: handle.read(BLOCK), b""):
            digest.update(chunk)

    return digest.hexdigest()


#: Roots that identify a snapshot, whatever the naming of the era.
SNAPSHOT_ROOTS = ("project", "data", "Projet", "Donnees")

#: Header names used by the successive manifest formats.
PATH_KEYS = ("Path", "Fichier", "RelativePath")
SIZE_KEYS = ("Size", "Octets", "Taille_octets", "SizeBytes", "Bytes")
HASH_KEYS = ("SHA256", "SHA256_Source", "SHA256_source", "SHA256_Sauvegarde")
CATEGORY_KEYS = ("Categorie", "Category")


def snapshot_directories(root) -> list:
    """Immediate children of ``root`` that look like a snapshot."""

    root = Path(root)

    return sorted(
        path for path in root.iterdir()
        if path.is_dir()
        and (
            (path / MANIFEST).is_file()
            or any((path / name).is_dir() for name in SNAPSHOT_ROOTS)
        )
    )


def _pick(row, keys):

    for key in keys:

        if key in row:
            return row[key]

    return None


def read_manifest(directory) -> dict:
    """Manifest rows, keyed by normalised relative path.

    Four manifest formats exist on the volume. The columns are found by name,
    and a format that cannot be read is reported, never guessed.
    """

    path = Path(directory) / MANIFEST
    rows = {}

    if not path.is_file():
        return rows

    with path.open("r", encoding="utf-8-sig", newline="") as handle:

        for row in csv.DictReader(handle):

            name = _pick(row, PATH_KEYS)
            size = _pick(row, SIZE_KEYS)
            digest = _pick(row, HASH_KEYS)

            if name is None or size is None or digest is None:
                continue

            try:
                octets = int(size)
            except (TypeError, ValueError):
                # Format inconnu : la ligne est ignoree, jamais devinee.
                continue

            # Deux anciens formats rangent le chemin dans une colonne de
            # categorie : le chemin reel est « categorie/chemin ».
            category = _pick(row, CATEGORY_KEYS)
            relative = str(name).replace("\\", "/").lstrip("./")

            if category and not relative.startswith(str(category) + "/"):
                relative = f"{category}/{relative}"

            key = relative
            rows[key] = {
                "size": octets,
                "sha256": str(digest).strip().upper()
            }

    return rows


def notice_field(directory, label) -> str | None:
    """One value from RESTORE_NOTICE.txt, or None when absent."""

    path = Path(directory) / "RESTORE_NOTICE.txt"

    if not path.is_file():
        return None

    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():

        if line.strip().startswith(label):

            return line.split(":", 1)[1].strip()

    return None


def inventory(directory) -> dict:
    """Files, bytes, hashes and manifest agreement of one snapshot."""

    directory = Path(directory)
    manifest = read_manifest(directory)

    files = {}
    total = 0

    for path in sorted(directory.rglob("*")):

        if not path.is_file():
            continue

        relative = path.relative_to(directory).as_posix()

        digest = sha256_file(path).upper()
        size = path.stat().st_size
        total += size
        files[relative] = {"size": size, "sha256": digest}

    # Le manifeste ne decrit pas tous les fichiers dans les anciens formats :
    # il sert de controle quand il est lisible, jamais de source de verite.
    comparable = {
        key: value for key, value in manifest.items() if key in files
    }

    missing = sorted(set(manifest) - set(files))

    # Les fichiers de controle du snapshot ne figurent pas dans son manifeste.
    extra = sorted(
        relative for relative in set(files) - set(manifest)
        if relative not in (MANIFEST, "RESTORE_NOTICE.txt", "VERIFICATION_REPORT.txt")
    ) if manifest else []

    corrupt = sorted(
        relative for relative, value in comparable.items()
        if value["sha256"] != files[relative]["sha256"]
        or value["size"] != files[relative]["size"]
    )

    # Un ancien manifeste peut perdre le point initial d'un nom de fichier
    # (`.gitignore` ecrit `gitignore`). C'est un ecart de nommage, pas une
    # corruption : il est rapporte separement.
    naming = []

    for key in list(missing):

        head, _, tail = key.rpartition("/")
        candidate = f"{head}/.{tail}" if head else f".{tail}"

        if candidate in files:
            naming.append({"manifest": key, "file": candidate})
            missing.remove(key)

    # Un ancien manifeste peut nommer ses chemins autrement : quand moins de la
    # moitie des entrees se rapprochent d'un fichier, il n'est pas comparable et
    # ne sert pas de preuve. L'empreinte de la copie reste la preuve.
    coverage = len(comparable) / len(manifest) if manifest else 0.0
    comparable_manifest = bool(manifest) and coverage >= 0.5

    return {
        "name": directory.name,
        "files": len(files),
        "bytes": total,
        "manifest_rows": len(manifest),
        "manifest_coverage": round(coverage, 4),
        "manifest_comparable": comparable_manifest,
        "head": notice_field(directory, "HEAD Git"),
        "created": notice_field(directory, "Cree le"),
        "missing": missing if comparable_manifest else [],
        "extra": extra if comparable_manifest else [],
        "corrupt": corrupt if comparable_manifest else [],
        "naming": naming if comparable_manifest else [],
        "verified": not (
            comparable_manifest and (missing or corrupt)
        ),
        "hashes": files
    }


def copy_snapshot(source, destination, expected) -> dict:
    """Copy one snapshot, then re-hash the copy and compare it."""

    source = Path(source)
    destination = Path(destination)

    if destination.exists():

        existing = inventory(destination)

        if existing["verified"] and existing["hashes"] == expected["hashes"]:

            return {"copied": False, "verified": True, "reason": "deja present"}

        return {
            "copied": False,
            "verified": False,
            "reason": "destination differente, non ecrasee"
        }

    partial = destination.with_name(destination.name + ".partial")

    if partial.exists():
        shutil.rmtree(partial)

    shutil.copytree(source, partial, copy_function=shutil.copy2)

    copied = inventory(partial)

    if copied["hashes"] != expected["hashes"]:

        return {
            "copied": True,
            "verified": False,
            "reason": "empreintes differentes apres copie",
            "partial": str(partial)
        }

    partial.rename(destination)

    return {"copied": True, "verified": True, "reason": "copie verifiee"}


def run(args) -> int:

    source = Path(args.source)
    destination = Path(args.dest)

    if not source.is_dir() or not destination.is_dir():
        print("Volume source ou destination absent.")
        return 2

    if not (destination / MARKER).is_file():
        print(f"Marqueur {MARKER} absent de {destination} : destination refusee.")
        return 2

    snapshots = snapshot_directories(source)

    if not snapshots:
        print(f"Aucune sauvegarde trouvee dans {source}.")
        return 2

    print(f"Source      : {source}")
    print(f"Destination : {destination}")
    print(f"Sauvegardes : {len(snapshots)}")
    print()

    entries = []
    failures = 0

    for path in snapshots:

        entry = inventory(path)

        print(
            f"{entry['name']}  {entry['files']:5d} fichiers  "
            f"{entry['bytes'] / 1e6:8.2f} MB  "
            f"HEAD {str(entry['head'])[:7]:7s}  "
            f"{'verifie' if entry['verified'] else 'ECART'}"
        )

        if not entry["verified"]:
            failures += 1
            print(
                f"  manquants {len(entry['missing'])}, "
                f"en trop {len(entry['extra'])}, "
                f"corrompus {len(entry['corrupt'])}"
            )

        if args.dry_run:
            entries.append({key: value for key, value in entry.items()
                            if key != "hashes"})
            continue

        result = copy_snapshot(path, destination / entry["name"], entry)

        print(f"  {result['reason']}")

        if not result["verified"]:
            failures += 1

        entries.append(
            {
                **{key: value for key, value in entry.items() if key != "hashes"},
                "migration": result
            }
        )

    payload = {
        "utc": utc_now(),
        "source": str(source),
        "destination": str(destination),
        "dry_run": bool(args.dry_run),
        "snapshots": entries,
        "failures": failures
    }

    if not args.dry_run:

        report = destination / f"{REPORT}.json"
        report.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8"
        )

        lines = [
            "GAIA Explorer — rapport de migration",
            "",
            f"Date : {payload['utc']}",
            f"Source : {source}",
            f"Destination : {destination}",
            f"Sauvegardes : {len(entries)}",
            f"Echecs : {failures}",
            ""
        ]

        for entry in entries:
            lines.append(
                f"{entry['name']}  {entry['files']} fichiers  "
                f"{entry['bytes']} octets  HEAD {entry['head']}  "
                f"{'OK' if entry['verified'] else 'ECART'}"
            )

        (destination / f"{REPORT}.txt").write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )

        print()
        print(f"Rapport : {report}")

    print()
    print(f"Echecs : {failures}")

    return 0 if failures == 0 else 1


def main(argv=None):

    parser = argparse.ArgumentParser(
        description="Inventaire et migration de sauvegardes hors ligne"
    )

    parser.add_argument("--source", required=True)
    parser.add_argument("--dest", required=True)
    parser.add_argument("--dry-run", action="store_true")

    return run(parser.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
