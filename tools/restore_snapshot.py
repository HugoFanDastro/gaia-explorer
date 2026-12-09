"""Restauration verifiee d'une sauvegarde GAIA Explorer.

Restaure un dossier de sauvegarde dans un dossier cible neuf, verifie
integralement le manifeste, controle l'historique Git, puis — sur demande —
reconstruit les dependances et valide l'application sur un port local distinct.

Le projet d'origine et la racine `GAIA_DATA_DIR` du poste ne sont jamais
modifies : la cible doit etre un dossier independant, vide ou inexistant.

Proprietes :
- chaque entree du manifeste est validee avant ecriture (pas de chemin
  absolu, pas de `..`, pas de lettre de volume) puis confinee a la cible ;
- chaque fichier copie est rehache et compare au manifeste ;
- aucune donnee n'est supprimee ; une restauration interrompue laisse la cible
  partielle, clairement signalee ;
- l'application, si elle est demarree, l'est sur un port verifie libre, et seul
  le processus cree ici est arrete ensuite ;
- aucune requete Gaia ni SIMBAD n'est emise par les controles.

Usage :
    python -m tools.restore_snapshot --snapshot E:/S/GAIA_Explorer_2026-12-07_120000 --target D:/tmp/restauration
    python -m tools.restore_snapshot --snapshot ... --target ... --with-dependencies
    python -m tools.restore_snapshot --snapshot ... --target ... --with-application-check

Codes de sortie : 0 succes, 1 verification echouee, 2 entree invalide.
"""

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.backup_snapshot import (
    MANIFEST_NAME,
    RESTORE_NOTICE_NAME,
    VERIFICATION_REPORT_NAME,
    ManifestError,
    SnapshotError,
    _validate_relative,
    read_manifest,
    sha256_file,
    verify_snapshot
)

PROJECT_DIRECTORY = "project"

DATA_DIRECTORY = "data"

CATALOGUE_RELATIVE = (
    "data/raw/gaia_dr3_full_sky_100pc.parquet"
)

EXPECTED_SOURCE_COUNT = 372226

HTTP_TIMEOUT_SECONDS = 30

STARTUP_TIMEOUT_SECONDS = 180

STOP_TIMEOUT_SECONDS = 20

HEAD_PATTERN = re.compile(r"^HEAD Git : ([0-9a-f]{40})$", re.MULTILINE)


class RestoreError(RuntimeError):
    """Entree invalide ou restauration impossible."""


def _resolved(path):

    return Path(path).expanduser().resolve()


def _is_within(candidate, root):

    candidate = str(candidate)
    root = str(root)

    return candidate == root or candidate.startswith(
        root.rstrip(os.sep) + os.sep
    )


def validate_target(target, project_root, data_dir, snapshot):

    target = Path(target).expanduser()

    if not str(target).strip():

        raise RestoreError("Dossier cible vide")

    resolved = _resolved(target)

    for label, root in (
        ("projet d'origine", _resolved(project_root)),
        ("racine de donnees", _resolved(data_dir)),
        ("sauvegarde", _resolved(snapshot))
    ):

        if _is_within(resolved, root):

            raise RestoreError(
                f"La cible est situee dans le {label} : {resolved}"
            )

    if resolved.exists():

        if not resolved.is_dir():

            raise RestoreError(
                f"La cible existe et n'est pas un dossier : {resolved}"
            )

        if any(resolved.iterdir()):

            raise RestoreError(
                f"La cible n'est pas vide : {resolved}"
            )

    return resolved


def read_recorded_head(snapshot):

    report = Path(snapshot) / VERIFICATION_REPORT_NAME

    if not report.is_file():

        return None

    try:

        text = report.read_text(encoding="utf-8", errors="replace")

    except OSError:

        return None

    match = HEAD_PATTERN.search(text)

    return match.group(1) if match else None


def extract_snapshot(snapshot, target, stream=sys.stdout):

    """Copie les fichiers du manifeste dans la cible, en verifiant chacun."""

    snapshot = Path(snapshot)
    target = Path(target)

    try:

        entries = read_manifest(snapshot / MANIFEST_NAME)

    except ManifestError:

        raise

    root = to_root(target)

    copied = 0

    for relative, size, digest in entries:

        safe = _validate_relative(relative)

        parts = safe.split("/")

        source = snapshot.joinpath(*parts)
        destination = target.joinpath(*parts)

        if source.is_symlink():

            raise RestoreError(
                f"Lien symbolique refuse dans la sauvegarde : {relative}"
            )

        if not source.is_file():

            raise RestoreError(
                f"Fichier manquant dans la sauvegarde : {relative}"
            )

        if not _is_within(destination.resolve(), root):

            raise RestoreError(
                f"Chemin hors de la cible : {relative}"
            )

        destination.parent.mkdir(parents=True, exist_ok=True)

        try:

            with source.open("rb") as reader, destination.open(
                "wb"
            ) as writer:

                while True:

                    chunk = reader.read(1024 * 1024)

                    if not chunk:
                        break

                    writer.write(chunk)

        except OSError as error:

            raise RestoreError(
                f"Ecriture impossible : {relative} ({error})"
            ) from error

        written = destination.stat().st_size

        if written != size or sha256_file(destination).upper() != digest:

            raise RestoreError(
                f"Fichier restaure different du manifeste : {relative}"
            )

        copied += 1

    if copied == 0:

        raise RestoreError("Manifeste vide : rien n'a ete restaure")

    print(
        f"Fichiers restaures et verifies : {copied}",
        file=stream
    )

    return copied


def to_root(path):

    resolved = Path(path).resolve()

    resolved.mkdir(parents=True, exist_ok=True)

    return resolved


def check_git(target, recorded_head=None, stream=sys.stdout):

    """Verifie le depot restaure : fsck et HEAD attendu."""

    project = Path(target) / PROJECT_DIRECTORY

    git_dir = project / ".git"

    if not git_dir.is_dir():

        print("Depot Git absent de la sauvegarde", file=stream)

        return {"status": "absent", "head": None}

    try:

        fsck = subprocess.run(
            [
                "git",
                f"--git-dir={git_dir}",
                f"--work-tree={project}",
                "fsck",
                "--full",
                "--strict"
            ],
            capture_output=True,
            text=True,
            timeout=600
        )

    except (OSError, subprocess.SubprocessError) as error:

        raise RestoreError(
            f"git fsck impossible : {error}"
        ) from error

    if fsck.returncode != 0:

        raise RestoreError(
            "git fsck a signale une erreur : "
            + (fsck.stderr.strip() or fsck.stdout.strip())
        )

    head = subprocess.run(
        ["git", f"--git-dir={git_dir}", "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        timeout=60
    )

    if head.returncode != 0:

        raise RestoreError("HEAD illisible dans le depot restaure")

    head_value = head.stdout.strip()

    print(f"git fsck : OK — HEAD {head_value}", file=stream)

    if recorded_head and recorded_head != head_value:

        raise RestoreError(
            "HEAD restaure different de la sauvegarde : "
            f"{head_value} != {recorded_head}"
        )

    return {"status": "ok", "head": head_value}


def venv_python(project):

    project = Path(project)

    windows = project / ".venv" / "Scripts" / "python.exe"
    posix = project / ".venv" / "bin" / "python"

    for candidate in (windows, posix):

        if candidate.is_file():

            return candidate

    return None


def rebuild_dependencies(target, stream=sys.stdout):

    """Reconstruit le venv et `node_modules`. Necessite Internet."""

    project = Path(target) / PROJECT_DIRECTORY

    if not (project / "requirements-lock.txt").is_file():

        raise RestoreError(
            "requirements-lock.txt absent de la restauration"
        )

    print(
        "Reconstruction des dependances (acces reseau requis)",
        file=stream
    )

    _run(
        [sys.executable, "-m", "venv", str(project / ".venv")],
        project,
        stream
    )

    python = venv_python(project)

    if python is None:

        raise RestoreError("Environnement virtuel non cree")

    _run(
        [
            str(python),
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "-r",
            "requirements-lock.txt"
        ],
        project,
        stream
    )

    npm = "npm.cmd" if os.name == "nt" else "npm"

    _run([npm, "ci"], project / "web", stream)

    return {"venv": str(python)}


def _run(command, cwd, stream):

    print(f"$ {' '.join(command)}", file=stream, flush=True)

    result = subprocess.run(
        command,
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True
    )

    if result.returncode != 0:

        print(result.stdout[-4000:], file=stream)

        raise RestoreError(
            f"Echec de la commande : {command[0]} "
            f"(code {result.returncode})"
        )

    return result


def free_port():

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:

        probe.bind(("127.0.0.1", 0))

        return probe.getsockname()[1]


def port_is_free(port):

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:

        probe.settimeout(0.5)

        return probe.connect_ex(("127.0.0.1", int(port))) != 0


def fetch_json(url):

    with urllib.request.urlopen(url, timeout=HTTP_TIMEOUT_SECONDS) as answer:

        return json.loads(answer.read().decode("utf-8"))


def fetch_status(url):
    """Code HTTP d'une route, y compris une erreur 4xx ou 5xx.

    ``urlopen`` leve sur une erreur HTTP : sans cette capture, une route
    absente produirait une trace et masquerait le vrai message.
    """

    try:

        with urllib.request.urlopen(
            url, timeout=HTTP_TIMEOUT_SECONDS
        ) as answer:

            return answer.status

    except urllib.error.HTTPError as error:

        return error.code


def wait_for_server(base_url, stream=sys.stdout):

    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS

    last_error = None

    while time.monotonic() < deadline:

        try:

            if fetch_status(base_url + "/api/metadata") == 200:
                return

        except (urllib.error.URLError, OSError) as error:

            last_error = error

        time.sleep(1.0)

    raise RestoreError(
        "Le serveur restaure n'a pas repondu : "
        f"{last_error}"
    )


def check_application(
    target,
    port=None,
    expected_count=EXPECTED_SOURCE_COUNT,
    stream=sys.stdout
):

    """Demarre le serveur restaure, verifie les routes, puis l'arrete seul."""

    target = Path(target)

    project = target / PROJECT_DIRECTORY

    data = target / DATA_DIRECTORY

    catalogue = target.joinpath(*CATALOGUE_RELATIVE.split("/"))

    if not catalogue.is_file():

        raise RestoreError(
            "Catalogue absent de la restauration : "
            f"{CATALOGUE_RELATIVE}"
        )

    python = venv_python(project)

    if python is None:

        python = Path(sys.executable)

        print(
            "Avertissement : environnement restaure absent, "
            "l'interpreteur courant est utilise",
            file=stream
        )

    if port is None:

        port = free_port()

    elif not port_is_free(port):

        raise RestoreError(f"Port deja utilise : {port}")

    environment = os.environ.copy()
    environment["GAIA_DATA_DIR"] = str(data)
    environment["PYTHONUNBUFFERED"] = "1"

    command = [
        str(python),
        "-m",
        "uvicorn",
        "src.api.server:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--no-server-header"
    ]

    print(
        f"Demarrage du serveur restaure sur 127.0.0.1:{port}",
        file=stream
    )

    process = subprocess.Popen(
        command,
        cwd=str(project),
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True
    )

    base_url = f"http://127.0.0.1:{port}"

    try:

        wait_for_server(base_url, stream)

        metadata = fetch_json(base_url + "/api/metadata")

        count = metadata.get("source_count")

        if count != expected_count:

            raise RestoreError(
                f"Nombre de sources inattendu : {count} "
                f"(attendu {expected_count})"
            )

        if fetch_status(base_url + "/explorer/") != 200:

            raise RestoreError("Page /explorer/ indisponible")

        positions = fetch_status(base_url + "/api/positions")

        if positions != 200:

            raise RestoreError("Buffer /api/positions indisponible")

        three = fetch_status(
            base_url + "/vendor/three/build/three.module.js"
        )

        if three != 200:

            raise RestoreError("Asset Three.js indisponible")

        source = fetch_json(base_url + "/api/source/0")

        identifier = source.get("source_id")

        if not identifier or not str(identifier).isdigit():

            raise RestoreError(
                f"Identifiant Gaia illisible : {identifier!r}"
            )

        found = fetch_json(
            base_url + "/api/search?q=" + str(identifier)
        )

        if str(found.get("source_id")) != str(identifier):

            raise RestoreError(
                "Recherche de l'identifiant restaure incoherente : "
                f"{identifier} -> {found.get('source_id')!r}"
            )

        print(
            f"Application : {count} sources, source 0 = {identifier}, "
            "assets et buffers OK",
            file=stream
        )

    finally:

        stop_process(process, stream)

    return {
        "port": port,
        "source_count": count,
        "gaia_id": str(identifier)
    }


def stop_process(process, stream=sys.stdout):

    if process.poll() is not None:

        return

    process.terminate()

    try:

        process.wait(timeout=STOP_TIMEOUT_SECONDS)

    except subprocess.TimeoutExpired:

        process.kill()
        process.wait(timeout=STOP_TIMEOUT_SECONDS)

    print("Serveur restaure arrete", file=stream)


def restore(
    snapshot,
    target,
    project_root=None,
    data_dir=None,
    with_dependencies=False,
    with_application_check=False,
    port=None,
    expected_count=EXPECTED_SOURCE_COUNT,
    dry_run=False,
    stream=sys.stdout
):

    snapshot = Path(snapshot).expanduser()

    if not snapshot.is_dir():

        raise RestoreError(f"Sauvegarde introuvable : {snapshot}")

    if project_root is None:

        project_root = Path(__file__).resolve().parents[1]

    if data_dir is None:

        from config.settings import DATA_DIR

        data_dir = Path(DATA_DIR)

    resolved_target = validate_target(
        target,
        project_root,
        data_dir,
        snapshot
    )

    print("\n=== RESTAURATION ===", file=stream)
    print(f"Sauvegarde : {snapshot}", file=stream)
    print(f"Cible : {resolved_target}", file=stream)

    report = verify_snapshot(snapshot, stream=stream)

    if not report["valid"]:

        raise RestoreError(
            "Sauvegarde invalide : restauration refusee"
        )

    if dry_run:

        print(
            "Simulation : sauvegarde valide, aucune ecriture",
            file=stream
        )

        return {"dry_run": True, "files": report["files"]}

    head = read_recorded_head(snapshot)

    try:

        restored = extract_snapshot(snapshot, resolved_target, stream)

    except OSError as error:

        raise RestoreError(
            f"Echec pendant la restauration : {error}"
        ) from error

    git = check_git(resolved_target, head, stream)

    result = {
        "dry_run": False,
        "target": str(resolved_target),
        "files": restored,
        "head": git["head"]
    }

    if with_dependencies:

        rebuild_dependencies(resolved_target, stream)

    if with_application_check:

        result["application"] = check_application(
            resolved_target,
            port=port,
            expected_count=expected_count,
            stream=stream
        )

    print("\n=== RESTAURATION VERIFIEE ===", file=stream)

    return result


def build_parser():

    parser = argparse.ArgumentParser(
        description=(
            "Restaure une sauvegarde verifiee dans un dossier cible "
            "independant, avec controles d'integrite et de securite."
        )
    )

    parser.add_argument(
        "--snapshot",
        required=True,
        help="Dossier de sauvegarde a restaurer"
    )

    parser.add_argument(
        "--target",
        required=True,
        help="Dossier cible, vide ou inexistant, hors du projet"
    )

    parser.add_argument(
        "--project",
        default=None,
        help="Projet d'origine, interdit comme cible (defaut : depot)"
    )

    parser.add_argument(
        "--data-dir",
        default=None,
        help="Racine de donnees d'origine, interdite comme cible"
    )

    parser.add_argument(
        "--with-dependencies",
        action="store_true",
        help="Reconstruit le venv et node_modules (reseau requis)"
    )

    parser.add_argument(
        "--with-application-check",
        action="store_true",
        help="Demarre le serveur restaure sur un port libre et verifie"
    )

    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Port local verifie libre (defaut : port ephemere)"
    )

    parser.add_argument(
        "--expected-count",
        type=int,
        default=EXPECTED_SOURCE_COUNT,
        help="Nombre de sources attendu (defaut : 372226)"
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Verifie la sauvegarde sans ecrire dans la cible"
    )

    return parser


def main(argv=None):

    args = build_parser().parse_args(argv)

    try:

        restore(
            args.snapshot,
            args.target,
            project_root=args.project,
            data_dir=args.data_dir,
            with_dependencies=args.with_dependencies,
            with_application_check=args.with_application_check,
            port=args.port,
            expected_count=args.expected_count,
            dry_run=args.dry_run
        )

    except ManifestError as error:

        print(f"Manifeste invalide : {error}", file=sys.stderr)
        return 2

    except SnapshotError as error:

        print(f"Sauvegarde invalide : {error}", file=sys.stderr)
        return 2

    except RestoreError as error:

        print(f"Restauration refusee ou echouee : {error}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
