"""Sauvegarde hors ligne verifiable du projet et de ses donnees.

Copie le projet (code, documentation publique et interne, scripts prives,
historique Git) et la racine de donnees (catalogue Gaia DR3, cache HEALPix,
caches SIMBAD, rapports d'audit) dans un dossier horodate, puis ecrit un
manifeste `MANIFEST_SHA256.csv` et verifie toutes les empreintes.

Proprietes :
- la destination doit porter le fichier marqueur `GAIA_BACKUP_VOLUME`, ce qui
  interdit d'ecrire sur un volume quelconque par erreur ;
- la copie se fait dans un dossier `.partial` identifie, renomme seulement
  apres verification complete : une sauvegarde interrompue reste visible et
  n'est jamais presentee comme valide ;
- aucune sauvegarde precedente n'est ecrasee ni supprimee ;
- les liens symboliques et les jonctions de repertoire sont ignores ; les
  fichiers ordinaires d'un dossier synchronise (points d'analyse de fichier,
  contenu non encore telecharge) sont copies ;
- aucun acces reseau.

Format du manifeste (compatible avec les sauvegardes anterieures) : UTF-8 avec
BOM, en-tete `"Path","Size","SHA256"`, chemins relatifs a la racine de la
sauvegarde, separateur `\\`, empreintes en hexadecimal majuscule.

Usage :
    python -m tools.backup_snapshot --dest E:/Sauvegardes --dry-run
    python -m tools.backup_snapshot --dest E:/Sauvegardes
    python -m tools.backup_snapshot --verify E:/Sauvegardes/GAIA_Explorer_2026-12-07_120000

Codes de sortie : 0 succes, 1 verification echouee, 2 entree ou destination
invalide.
"""

import argparse
import csv
import hashlib
import itertools
import os
import shutil
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

SNAPSHOT_PREFIX = "GAIA_Explorer"

STAMP_FORMAT = "%Y-%m-%d_%H%M%S"

PARTIAL_PREFIX = "."

PARTIAL_SUFFIX = ".partial"

VOLUME_MARKER_NAME = "GAIA_BACKUP_VOLUME"

MANIFEST_NAME = "MANIFEST_SHA256.csv"

RESTORE_NOTICE_NAME = "RESTORE_NOTICE.txt"

VERIFICATION_REPORT_NAME = "VERIFICATION_REPORT.txt"

MANIFEST_HEADER = ("Path", "Size", "SHA256")

# Quatre formats de manifeste existent sur les volumes anciens. Les colonnes
# sont reconnues par leur nom ; aucune colonne n'est devinee.
MANIFEST_PATH_KEYS = ("Path", "Fichier", "RelativePath")
MANIFEST_SIZE_KEYS = ("Size", "Octets", "Taille_octets", "SizeBytes", "Bytes")
MANIFEST_HASH_KEYS = (
    "SHA256",
    "SHA256_Source",
    "SHA256_source",
    "SHA256_Sauvegarde"
)
MANIFEST_CATEGORY_KEYS = ("Categorie", "Category")

ROOT_FILES = frozenset({
    MANIFEST_NAME,
    RESTORE_NOTICE_NAME,
    VERIFICATION_REPORT_NAME
})

# Marge de securite exigeante en plus de la taille estimee.
FREE_SPACE_MARGIN_BYTES = 64 * 1024 * 1024

CHUNK_BYTES = 1024 * 1024

# Estimation du cout d'une entree de manifeste, pour la taille previsionnelle.
MANIFEST_ENTRY_BYTES = 140

EXCLUDED_DIRECTORIES = frozenset({
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".idea",
    ".freebuff",
    "htmlcov"
})

EXCLUDED_FILES = frozenset({
    ".DS_Store",
    "Thumbs.db",
    "Desktop.ini",
    ".coverage"
})

EXCLUDED_SUFFIXES = (
    ".pyc",
    ".pyo",
    ".tmp",
    ".bak",
    ".swp"
)

# Sous `data/`, seuls les journaux sont exclus : le verrou d'acquisition, les
# rapports d'audit et les caches restent sauvegardes.
DATA_EXCLUDED_TOP_LEVEL = frozenset({"logs"})

# Catalogues : un seul repertoire par release.
CATALOGUE_DATA_DIRS = frozenset({"raw", "DR4/raw"})

# Copie critique : ce qui reconstruit le projet sans le catalogue. Tout le
# reste est reproductible a partir des catalogues, ou inutile.
CRITICAL_EXCLUDED_DATA_DIRS = CATALOGUE_DATA_DIRS | frozenset({
    "cache",
    "DR4/cache",
    "validations",
    "derived",
    "processed",
    "DR4/processed"
})

# IO_REPARSE_TAG_MOUNT_POINT : jonction de repertoire Windows.
JUNCTION_REPARSE_TAG = 0xA0000003


class SnapshotError(RuntimeError):
    """Erreur d'entree, de destination ou de format."""


class ManifestError(SnapshotError):
    """Manifeste absent, illisible ou invalide."""


class SnapshotIncomplete(SnapshotError):
    """Echec survenu apres le debut de la copie."""


@dataclass
class Entry:
    source: Path
    relative: str
    size: int
    sha256: str = ""
    source_size: int = 0
    source_mtime_ns: int = 0


@dataclass
class Inventory:
    entries: list
    skipped_links: list
    project_root: Path
    data_dir: Path
    excluded_data: list = field(default_factory=list)

    @property
    def total_bytes(self):
        return sum(entry.size for entry in self.entries)

    @property
    def estimated_bytes(self):
        return (
            self.total_bytes
            + len(self.entries) * MANIFEST_ENTRY_BYTES
        )


def sha256_file(path):

    digest = hashlib.sha256()

    with Path(path).open("rb") as handle:

        while True:

            chunk = handle.read(CHUNK_BYTES)

            if not chunk:
                break

            digest.update(chunk)

    return digest.hexdigest()


def free_bytes_at(path):

    return shutil.disk_usage(str(path)).free


def _reparse_tag(entry):

    try:
        return entry.stat(follow_symlinks=False).st_reparse_tag

    except (AttributeError, OSError):

        return 0


def _is_excluded_name(name, is_directory):

    if is_directory:
        return name in EXCLUDED_DIRECTORIES

    if name in EXCLUDED_FILES:
        return True

    if name.lower().endswith(EXCLUDED_SUFFIXES):
        return True

    if name.endswith(".log"):
        return True

    stem, dot, number = name.rpartition(".log.")

    return bool(dot) and number.isdigit()


def collect_entries(root, prefix, top_level_exclusions=(),
                    excluded_data_dirs=frozenset()):
    """Parcourt une racine sans suivre les liens et retourne ses fichiers."""

    root = Path(root)

    entries = []
    skipped = []
    catalogues = []

    stack = [(root, ())]

    while stack:

        current, relative_parts = stack.pop()

        try:
            scanned = list(os.scandir(current))

        except OSError as error:

            raise SnapshotError(
                f"Lecture impossible : {current} ({error})"
            ) from error

        for item in scanned:

            name = item.name

            parts = relative_parts + (name,)

            relative = "/".join((prefix,) + parts)

            if not relative_parts and name in top_level_exclusions:
                continue

            if item.is_symlink():

                skipped.append(relative)
                continue

            if item.is_dir(follow_symlinks=False):

                if _is_excluded_name(name, True):
                    continue

                # Une copie peut omettre des repertoires de donnees entiers :
                # catalogues, caches, sorties reproductibles. L'omission est
                # enregistree, jamais silencieuse.
                if (
                    prefix == "data"
                    and "/".join(parts) in excluded_data_dirs
                ):
                    catalogues.append(relative)
                    continue

                if _reparse_tag(item) == JUNCTION_REPARSE_TAG:

                    skipped.append(relative)
                    continue

                stack.append((Path(item.path), parts))
                continue

            if not item.is_file(follow_symlinks=False):
                continue

            if _is_excluded_name(name, False):
                continue

            try:
                size = item.stat(follow_symlinks=False).st_size

            except OSError as error:

                raise SnapshotError(
                    f"Taille illisible : {item.path} ({error})"
                ) from error

            entries.append(
                Entry(
                    source=Path(item.path),
                    relative=relative,
                    size=size
                )
            )

    entries.sort(key=lambda entry: entry.relative)

    return entries, skipped, catalogues


def collect_inventory(project_root, data_dir, excluded_data_dirs=frozenset()):
    """Inventaire complet du perimetre de sauvegarde."""

    project_root = Path(project_root).resolve()
    data_dir = Path(data_dir).resolve()

    if not project_root.is_dir():

        raise SnapshotError(
            f"Projet introuvable : {project_root}"
        )

    if not data_dir.is_dir():

        raise SnapshotError(
            f"Racine de donnees introuvable : {data_dir}"
        )

    project_entries, project_skipped, _ = collect_entries(
        project_root,
        "project"
    )

    data_entries, data_skipped, catalogues = collect_entries(
        data_dir,
        "data",
        DATA_EXCLUDED_TOP_LEVEL,
        excluded_data_dirs=excluded_data_dirs
    )

    return Inventory(
        entries=project_entries + data_entries,
        skipped_links=project_skipped + data_skipped,
        project_root=project_root,
        data_dir=data_dir,
        excluded_data=catalogues
    )


def validate_destination(dest, project_root, data_dir):

    dest = Path(dest).expanduser()

    if not dest.is_dir():

        raise SnapshotError(
            f"Destination introuvable : {dest}"
        )

    marker = dest / VOLUME_MARKER_NAME

    if not marker.is_file():

        raise SnapshotError(
            "Destination non autorisee : le fichier marqueur "
            f"`{VOLUME_MARKER_NAME}` est absent de {dest}"
        )

    resolved = dest.resolve()

    forbidden = [Path(project_root).resolve(), Path(data_dir).resolve()]

    for root in forbidden:

        if resolved == root or root in resolved.parents:

            raise SnapshotError(
                "Destination non autorisee : elle est situee dans "
                f"{root}"
            )

    return resolved


def manifest_path(snapshot_dir):

    return Path(snapshot_dir) / MANIFEST_NAME


def _normalise_relative(relative):
    """Normalise un chemin relatif sans retirer de point initial.

    `lstrip("./")` retirait tout point et tout separateur de tete : il
    transformait `.gitignore` en `gitignore`, `.github/x.yml` en
    `github/x.yml` et `.env.example` en `env.example`. Le prefixe `./` est
    desormais retire comme un tout ; aucun autre caractere n'est touche.
    """

    if relative is None:

        raise ManifestError("chemin vide")

    candidate = str(relative).replace("\\", "/")

    while candidate.startswith("./"):
        candidate = candidate[2:]

    return _validate_relative(candidate)


def _validate_relative(relative):

    if not relative:

        raise ManifestError("chemin vide")

    if "\x00" in relative:

        raise ManifestError(f"chemin invalide : {relative!r}")

    candidate = relative.replace("\\", "/")

    if candidate.startswith("/") or candidate.startswith("//"):

        raise ManifestError(f"chemin absolu refuse : {relative!r}")

    if ":" in candidate:

        raise ManifestError(
            f"lettre de volume refusee : {relative!r}"
        )

    parts = candidate.split("/")

    for part in parts:

        if part in ("", ".", ".."):

            raise ManifestError(
                f"composant de chemin refuse : {relative!r}"
            )

    return "/".join(parts)


def write_manifest(entries, path):

    path = Path(path)

    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8-sig", newline="") as handle:

        writer = csv.writer(handle, quoting=csv.QUOTE_ALL)

        writer.writerow(MANIFEST_HEADER)

        for entry in entries:

            # Un chemin relatif invalide ne doit jamais entrer dans un
            # manifeste : il serait refuse a la relecture, ou pire, ecrit
            # hors du dossier de restauration.
            relative = _validate_relative(entry.relative)

            writer.writerow([
                relative.replace("/", "\\"),
                entry.size,
                entry.sha256.upper()
            ])

    return path


def manifest_header_kind(header):
    """Reconnait un en-tete historique et rend le nom de son format."""

    names = [str(name).strip() for name in header]

    if tuple(names) == MANIFEST_HEADER:
        return "courant"

    known_path = any(name in MANIFEST_PATH_KEYS for name in names)
    known_size = any(name in MANIFEST_SIZE_KEYS for name in names)
    known_hash = any(name in MANIFEST_HASH_KEYS for name in names)

    if known_path and known_size and known_hash:
        return "historique"

    return None


def _first(row, keys):

    for key in keys:

        if key in row and row[key] not in (None, ""):
            return row[key]

    return None


def _read_historical_manifest(path, rows):
    """Lit un manifeste d'ancien format, categorie et chemin separes."""

    header = [str(name).strip() for name in rows[0]]

    entries = []
    seen = set()

    for index, row in enumerate(rows[1:], start=2):

        if not row or all(value in (None, "") for value in row):
            continue

        record = dict(zip(header, row))

        name = _first(record, MANIFEST_PATH_KEYS)
        size = _first(record, MANIFEST_SIZE_KEYS)
        digest = _first(record, MANIFEST_HASH_KEYS)

        if name is None or size is None or digest is None:

            raise ManifestError(
                f"Ligne {index} : colonnes de chemin, taille ou empreinte "
                "manquantes"
            )

        category = _first(record, MANIFEST_CATEGORY_KEYS)
        relative = _normalise_relative(name)

        if category:

            prefix = _normalise_relative(category)

            if relative != prefix and not relative.startswith(prefix + "/"):
                relative = f"{prefix}/{relative}"

        if relative in seen:

            raise ManifestError(
                f"Ligne {index} : chemin repete dans le manifeste : {relative!r}"
            )

        seen.add(relative)

        try:
            octets = int(size)
        except (TypeError, ValueError) as error:

            raise ManifestError(
                f"Ligne {index} : taille invalide : {size!r}"
            ) from error

        entries.append((relative, octets, str(digest).strip().upper()))

    entries.sort(key=lambda entry: entry[0])

    return entries


def read_manifest(path):

    """Lit un manifeste, courant ou historique.

    Quatre formats existent sur les volumes de sauvegarde. Le format est
    reconnu par ses en-têtes, jamais deviné : un manifeste qui ne se lit pas
    lève une erreur explicite.
    """

    path = Path(path)

    if not path.is_file():

        raise ManifestError(
            "Integrite historique non demontrable : manifeste absent "
            f"({path})"
        )

    try:

        with path.open(
            "r",
            encoding="utf-8-sig",
            newline=""
        ) as handle:

            rows = list(csv.reader(handle))

    except (OSError, UnicodeDecodeError) as error:

        raise ManifestError(
            f"Manifeste illisible : {path} ({error})"
        ) from error

    if not rows:

        raise ManifestError("Manifeste vide")

    kind = manifest_header_kind(rows[0])

    if kind is None:

        raise ManifestError(
            f"En-tete inattendu : {rows[0]!r}"
        )

    if kind == "historique":

        return _read_historical_manifest(path, rows)

    entries = []
    seen = set()

    for index, row in enumerate(rows[1:], start=2):

        if not row:
            continue

        if len(row) != 3:

            raise ManifestError(
                f"Ligne {index} : 3 colonnes attendues, "
                f"{len(row)} trouvees"
            )

        relative, size, digest = row

        relative = _validate_relative(relative)

        if relative in seen:

            raise ManifestError(
                f"Ligne {index} : chemin en double {relative!r}"
            )

        seen.add(relative)

        try:

            size = int(size)

        except ValueError as error:

            raise ManifestError(
                f"Ligne {index} : taille invalide {size!r}"
            ) from error

        if size < 0:

            raise ManifestError(
                f"Ligne {index} : taille negative"
            )

        digest = digest.strip().upper()

        if len(digest) != 64 or any(
            character not in "0123456789ABCDEF"
            for character in digest
        ):

            raise ManifestError(
                f"Ligne {index} : empreinte SHA-256 invalide"
            )

        entries.append((relative, size, digest))

    return entries


def _scan_snapshot(snapshot_dir):

    """Fichiers reellement presents, hors fichiers de racine du manifeste."""

    found = {}

    root = Path(snapshot_dir)

    stack = [root]

    while stack:

        current = stack.pop()

        for item in os.scandir(current):

            relative = os.path.relpath(
                item.path,
                str(root)
            ).replace(os.sep, "/")

            if item.is_symlink():

                found[relative] = None
                continue

            if item.is_dir(follow_symlinks=False):

                stack.append(Path(item.path))
                continue

            if item.is_file(follow_symlinks=False):

                found[relative] = item.stat(
                    follow_symlinks=False
                ).st_size

    for name in ROOT_FILES:
        found.pop(name, None)

    return found


# Un manifeste ancien a perdu le point initial de certains noms de fichier.
# La resolution tente de le remettre, jamais en aveugle : elle exige une seule
# correspondance, l'empreinte reste verifiee, et l'ecart est rapporte. Deux
# fichiers possibles signifient une ambiguite, pas un choix.
LOST_DOT_MAX_SEGMENTS = 3

LOST_DOT_MAX_VARIANTS = 128


def _lost_dot_candidates(relative):
    """Chemins voisins ou un point de tete a ete perdu sur 1 a 3 segments."""

    parts = relative.split("/")

    positions = [
        index for index, part in enumerate(parts)
        if part and not part.startswith(".")
    ]

    if not positions:

        return []

    variants = []
    limit = min(LOST_DOT_MAX_SEGMENTS, len(positions))

    for count in range(1, limit + 1):

        for combination in itertools.combinations(positions, count):

            candidate = list(parts)

            for index in combination:
                candidate[index] = "." + candidate[index]

            variants.append("/".join(candidate))

            if len(variants) >= LOST_DOT_MAX_VARIANTS:
                return variants

    return variants


def _resolve_lost_dots(expected, found):
    """Remet un point initial perdu, seulement si la correspondance est unique."""

    naming = []
    ambiguous = []

    for relative in sorted(set(expected) - set(found)):

        matches = [
            candidate
            for candidate in _lost_dot_candidates(relative)
            if candidate in found and candidate not in expected
        ]

        if not matches:

            continue

        if len(matches) > 1:

            ambiguous.append({
                "manifest": relative,
                "files": sorted(matches)
            })
            continue

        candidate = matches[0]

        expected[candidate] = expected.pop(relative)

        naming.append({"manifest": relative, "file": candidate})

    return naming, ambiguous


def verify_snapshot(snapshot_dir, stream=None):

    """Verifie un dossier de sauvegarde contre son manifeste."""

    snapshot_dir = Path(snapshot_dir)

    if not snapshot_dir.is_dir():

        raise ManifestError(f"Dossier absent : {snapshot_dir}")

    manifest_file = manifest_path(snapshot_dir)
    manifest = read_manifest(manifest_file)

    with manifest_file.open("r", encoding="utf-8-sig", newline="") as handle:
        header = next(csv.reader(handle), [])

    expected = {
        relative: (size, digest)
        for relative, size, digest in manifest
    }

    found = _scan_snapshot(snapshot_dir)

    # Certains anciens manifestes ont perdu le point initial d'un nom de
    # fichier (`.gitignore` ecrit `gitignore`). L'appariement est explicite,
    # l'empreinte reste verifiee, et l'ecart est rapporte.
    naming, ambiguous = _resolve_lost_dots(expected, found)

    missing = sorted(set(expected) - set(found))

    extra = sorted(
        relative
        for relative in set(found) - set(expected)
    )

    links = sorted(
        relative
        for relative in set(found) & set(expected)
        if found[relative] is None
    )

    corrupt = []

    for relative in sorted(set(expected) & set(found)):

        if found[relative] is None:
            continue

        size, digest = expected[relative]

        path = snapshot_dir.joinpath(*relative.split("/"))

        if found[relative] != size:

            corrupt.append(relative)
            continue

        if sha256_file(path).upper() != digest:

            corrupt.append(relative)

    report = {
        "snapshot": str(snapshot_dir),
        "format": manifest_header_kind(header) or "inconnu",
        "files": len(expected),
        "missing": missing,
        "extra": extra,
        "corrupt": corrupt,
        "links": links,
        "naming": naming,
        "ambiguous": ambiguous,
        "valid": not (missing or extra or corrupt or links or ambiguous)
    }

    if stream is not None:
        report_verification(report, stream)

    return report


def report_verification(report, stream=sys.stdout):

    print("\n=== VERIFICATION DE LA SAUVEGARDE ===", file=stream)

    print(f"Dossier : {report['snapshot']}", file=stream)
    print(f"Format du manifeste : {report.get('format', 'inconnu')}", file=stream)

    for entry in report.get("naming", []):

        print(
            f"Ecart de nommage : {entry['manifest']} -> {entry['file']}",
            file=stream
        )

    for entry in report.get("ambiguous", []):

        print(
            "Ambiguite de nommage, non resolue : "
            f"{entry['manifest']} -> {', '.join(entry['files'])}",
            file=stream
        )

    print(f"Fichiers au manifeste : {report['files']}", file=stream)
    print(f"Absents : {len(report['missing'])}", file=stream)
    print(f"Supplementaires : {len(report['extra'])}", file=stream)
    print(f"Corrompus : {len(report['corrupt'])}", file=stream)
    print(f"Liens : {len(report['links'])}", file=stream)
    print(f"Ambiguites : {len(report.get('ambiguous', []))}", file=stream)

    for label, key in (
        ("ABSENTS", "missing"),
        ("SUPPLEMENTAIRES", "extra"),
        ("CORROMPUS", "corrupt"),
        ("LIENS", "links")
    ):

        if report[key]:

            print(f"\n=== {label} ===", file=stream)

            for relative in report[key]:
                print(relative, file=stream)

    if report["valid"]:

        print("\n=== SAUVEGARDE VERIFIEE ===", file=stream)

    else:

        print("\n=== SAUVEGARDE INCOMPLETE OU CORROMPUE ===", file=stream)


def _copy_one(entry, partial_root):

    destination = partial_root.joinpath(*entry.relative.split("/"))

    destination.parent.mkdir(parents=True, exist_ok=True)

    digest = hashlib.sha256()

    size = 0

    source_stat = entry.source.stat(follow_symlinks=False)

    with entry.source.open("rb") as source, destination.open(
        "wb"
    ) as target:

        while True:

            chunk = source.read(CHUNK_BYTES)

            if not chunk:
                break

            digest.update(chunk)
            target.write(chunk)
            size += len(chunk)

    copy_digest = sha256_file(destination)

    if size != source_stat.st_size:

        raise SnapshotError(
            f"Taille lue differente de la taille annoncee : {entry.relative}"
        )

    if copy_digest != digest.hexdigest():

        raise SnapshotError(
            f"Copie corrompue : {entry.relative}"
        )

    entry.size = size
    entry.sha256 = copy_digest
    entry.source_size = source_stat.st_size
    entry.source_mtime_ns = source_stat.st_mtime_ns

    return entry


def _check_sources_unchanged(entries):

    changed = []

    for entry in entries:

        try:
            stat = entry.source.stat(follow_symlinks=False)

        except OSError:

            changed.append(entry.relative)
            continue

        if (
            stat.st_size != entry.source_size
            or stat.st_mtime_ns != entry.source_mtime_ns
        ):

            changed.append(entry.relative)

    return changed


def _git_head(project_root):

    try:

        from subprocess import run, PIPE

        result = run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(project_root),
            stdout=PIPE,
            stderr=PIPE,
            text=True,
            timeout=30
        )

    except Exception:

        return None

    if result.returncode != 0:

        return None

    return result.stdout.strip() or None


def _write_notice(path, name, inventory, head):

    lines = [
        "GAIA Explorer — sauvegarde hors ligne",
        "",
        f"Dossier : {name}",
        f"Cree le : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"HEAD Git : {head or 'inconnu'}",
        "",
        f"Fichiers : {len(inventory.entries)}",
        f"Octets : {inventory.total_bytes}",
        "",
        "Verification :",
        f"  python -m tools.backup_snapshot --verify <ce dossier>",
        "",
        "Restauration dans un dossier temporaire :",
        "  python -m tools.restore_snapshot --snapshot <ce dossier> "
        "--target <dossier vide>",
        "",
        "Les donnees Gaia sont distribuees par l'ESA sous licence",
        "CC BY-NC 3.0 IGO : cette copie est privee, elle ne doit etre",
        "ni publiee ni redistribuee.",
        ""
    ]

    if inventory.excluded_data:

        lines.extend(
            [
                "Repertoires de donnees volontairement exclus :",
                *(
                    f"  {relative}"
                    for relative in inventory.excluded_data
                ),
                "Ces donnees sont reproductibles ou presentes sur le volume",
                "local. Leur empreinte SHA-256 est dans le manifeste des",
                "donnees.",
                ""
            ]
        )

    Path(path).write_text("\n".join(lines), encoding="utf-8")


def _write_report(path, name, inventory, elapsed, head):

    lines = [
        "GAIA Explorer — rapport de verification",
        "",
        f"Dossier : {name}",
        f"HEAD Git : {head or 'inconnu'}",
        f"Fichiers : {len(inventory.entries)}",
        f"Octets copies : {inventory.total_bytes}",
        f"Duree de copie : {elapsed:.2f} s",
        f"Liens ignores : {len(inventory.skipped_links)}",
        "",
        "Empreintes : toutes les copies revalidees apres ecriture,",
        "sources recontrolees apres la copie (taille et date).",
        "Etat : COMPLET.",
        ""
    ]

    Path(path).write_text("\n".join(lines), encoding="utf-8")


def create_snapshot(
    dest,
    project_root,
    data_dir,
    dry_run=False,
    stamp=None,
    stream=sys.stdout,
    skip_catalogues=False,
    critical_only=False
):

    """Cree une sauvegarde verifiee, ou affiche le plan en simulation."""

    destination = validate_destination(dest, project_root, data_dir)

    excluded = set()

    if skip_catalogues:
        excluded |= CATALOGUE_DATA_DIRS

    if critical_only:
        excluded |= CRITICAL_EXCLUDED_DATA_DIRS

    inventory = collect_inventory(
        project_root, data_dir, excluded_data_dirs=frozenset(excluded)
    )

    estimated = inventory.estimated_bytes

    free = free_bytes_at(destination)

    required = estimated + FREE_SPACE_MARGIN_BYTES

    stamp = stamp or datetime.now().strftime(STAMP_FORMAT)

    name = f"{SNAPSHOT_PREFIX}_{stamp}"

    final_dir = destination / name

    partial_dir = destination / (
        f"{PARTIAL_PREFIX}{name}{PARTIAL_SUFFIX}"
    )

    project_count = sum(
        1 for entry in inventory.entries
        if entry.relative.startswith("project/")
    )

    print("\n=== PLAN DE SAUVEGARDE ===", file=stream)
    print(f"Destination : {destination}", file=stream)
    print(f"Dossier cree : {name}", file=stream)
    print(f"Fichiers projet : {project_count}", file=stream)
    print(
        f"Fichiers donnees : {len(inventory.entries) - project_count}",
        file=stream
    )
    print(f"Taille estimee : {estimated} octets", file=stream)
    print(f"Espace libre : {free} octets", file=stream)
    print(
        f"Marge exigee : {FREE_SPACE_MARGIN_BYTES} octets",
        file=stream
    )
    print(
        f"Liens ignores : {len(inventory.skipped_links)}",
        file=stream
    )

    if inventory.excluded_data:

        print(
            "Repertoires de donnees exclus : "
            + ", ".join(inventory.excluded_data),
            file=stream
        )

    if final_dir.exists() or partial_dir.exists():

        raise SnapshotError(
            f"Collision de nom : {final_dir} existe deja"
        )

    if free < required:

        raise SnapshotError(
            "Espace insuffisant : "
            f"{free} octets libres, {required} requis"
        )

    if dry_run:

        print(
            "\n=== SIMULATION : aucune ecriture effectuee ===",
            file=stream
        )

        return {
            "dry_run": True,
            "name": name,
            "files": len(inventory.entries),
            "bytes": estimated,
            "destination": str(destination)
        }

    started = time.perf_counter()

    partial_dir.mkdir()

    try:

        for index, entry in enumerate(inventory.entries, start=1):

            _copy_one(entry, partial_dir)

            if index % 200 == 0:

                print(
                    f"Copies : {index}/{len(inventory.entries)}",
                    file=stream,
                    flush=True
                )

        changed = _check_sources_unchanged(inventory.entries)

        if changed:

            raise SnapshotIncomplete(
                "Sources modifiees pendant la copie : "
                + ", ".join(changed[:5])
            )

        head = _git_head(inventory.project_root)

        _write_notice(
            partial_dir / RESTORE_NOTICE_NAME,
            name,
            inventory,
            head
        )

        write_manifest(inventory.entries, manifest_path(partial_dir))

        report = verify_snapshot(partial_dir, stream=stream)

        if not report["valid"]:

            raise SnapshotIncomplete(
                "Verification du dossier partiel echouee"
            )

        _write_report(
            partial_dir / VERIFICATION_REPORT_NAME,
            name,
            inventory,
            time.perf_counter() - started,
            head
        )

        os.replace(partial_dir, final_dir)

    except Exception as error:

        print(
            "\n=== SAUVEGARDE INCOMPLETE ===",
            file=stream
        )
        print(f"Dossier partiel conserve : {partial_dir}", file=stream)
        print(f"Cause : {error}", file=stream)

        raise

    print("\n=== SAUVEGARDE COMPLETE ===", file=stream)
    print(f"Dossier : {final_dir}", file=stream)
    print(f"Fichiers : {len(inventory.entries)}", file=stream)
    print(f"Octets : {inventory.total_bytes}", file=stream)

    return {
        "dry_run": False,
        "name": name,
        "path": str(final_dir),
        "files": len(inventory.entries),
        "bytes": inventory.total_bytes,
        "head": head
    }


def build_parser():

    parser = argparse.ArgumentParser(
        description=(
            "Sauvegarde hors ligne du projet et des donnees, avec "
            "manifeste SHA-256 et verification."
        )
    )

    parser.add_argument(
        "--dest",
        default=None,
        help=(
            "Racine du volume de sauvegarde, qui doit contenir "
            f"`{VOLUME_MARKER_NAME}`"
        )
    )

    parser.add_argument(
        "--project",
        default=None,
        help="Racine du projet (defaut : dossier du depot)"
    )

    parser.add_argument(
        "--data-dir",
        default=None,
        help=(
            "Racine de donnees (defaut : configuration du projet, "
            "GAIA_DATA_DIR ou l'emplacement historique)"
        )
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Affiche le plan sans rien ecrire sur la destination"
    )

    parser.add_argument(
        "--verify",
        default=None,
        metavar="DOSSIER",
        help="Verifie un dossier de sauvegarde existant"
    )

    parser.add_argument(
        "--without-catalogues",
        action="store_true",
        help=(
            "Omet les catalogues sous data/raw et data/DR4/raw"
        )
    )

    parser.add_argument(
        "--critical-only",
        action="store_true",
        help=(
            "Copie critique : omet catalogues, caches, validations, donnees "
            "derivees et journaux de donnees. Les exclusions sont enregistrees"
        )
    )

    return parser


def main(argv=None):

    args = build_parser().parse_args(argv)

    if args.verify is not None:

        try:
            report = verify_snapshot(
                Path(args.verify),
                stream=sys.stdout
            )

        except ManifestError as error:

            print(f"Manifeste invalide : {error}", file=sys.stderr)
            return 2

        return 0 if report["valid"] else 1

    if args.dest is None:

        print("--dest est obligatoire", file=sys.stderr)
        return 2

    project_root = (
        Path(args.project)
        if args.project is not None
        else Path(__file__).resolve().parents[1]
    )

    if args.data_dir is not None:

        data_dir = Path(args.data_dir)

    else:

        from config.settings import DATA_DIR

        data_dir = Path(DATA_DIR)

    try:

        create_snapshot(
            args.dest,
            project_root,
            data_dir,
            dry_run=args.dry_run,
            skip_catalogues=args.without_catalogues,
            critical_only=args.critical_only
        )

    except SnapshotIncomplete as error:

        print(f"Sauvegarde incomplete : {error}", file=sys.stderr)
        return 1

    except SnapshotError as error:

        print(f"Erreur : {error}", file=sys.stderr)
        return 2

    except OSError as error:

        print(f"Echec de copie : {error}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
