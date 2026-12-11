"""Tests des chemins relatifs des manifestes de sauvegarde.

Ces tests couvrent le defaut de normalisation decouvert le 11 decembre 2026 :
`lstrip("./")` retirait le point initial des noms caches, donc `.gitignore`
devenait `gitignore`. Aucun test ne touche un volume reel ni le reseau :
toutes les donnees sont synthetiques et vivent dans tmp_path.
"""

import csv
import hashlib
import io
from pathlib import Path

import pytest

from tools import backup_snapshot as backup


def _sink():

    return io.StringIO()


def make_volume(tmp_path):

    volume = tmp_path / "volume"
    volume.mkdir()
    (volume / backup.VOLUME_MARKER_NAME).write_text("volume\n", encoding="utf-8")

    return volume


def make_hidden_project(tmp_path):
    """Projet minimal avec fichiers et repertoires caches."""

    project = tmp_path / "projet_cache"

    (project / ".github" / "workflows").mkdir(parents=True)
    (project / ".github" / "workflows" / "ci.yml").write_text(
        "name: ci\n", encoding="utf-8"
    )
    (project / ".gitignore").write_text("*.pyc\n", encoding="utf-8")
    (project / ".env.example").write_text("GAIA_DATA_DIR=\n", encoding="utf-8")
    (project / ".config").mkdir()
    (project / ".config" / "settings.json").write_text("{}\n", encoding="utf-8")
    (project / "src").mkdir()
    (project / "src" / "app.py").write_text("print('ok')\n", encoding="utf-8")

    return project


def make_data(tmp_path):

    data = tmp_path / "donnees"
    (data / "audits").mkdir(parents=True)
    (data / "audits" / "rapport.json").write_text("{}\n", encoding="utf-8")

    return data


def write_manifest(directory, header, rows):

    with (Path(directory) / backup.MANIFEST_NAME).open(
        "w", encoding="utf-8-sig", newline=""
    ) as handle:

        writer = csv.writer(handle, quoting=csv.QUOTE_ALL)
        writer.writerow(header)

        for row in rows:
            writer.writerow(row)


def test_a_new_snapshot_keeps_hidden_files_and_directories(tmp_path):
    """Un manifeste courant garde les points initiaux, en ecriture."""

    volume = make_volume(tmp_path)
    project = make_hidden_project(tmp_path)
    data = make_data(tmp_path)

    result = backup.create_snapshot(
        volume,
        project,
        data,
        stamp="2030-01-01_120000",
        stream=_sink()
    )

    snapshot = Path(result["path"])

    assert (snapshot / "project" / ".gitignore").is_file()
    assert (snapshot / "project" / ".github" / "workflows" / "ci.yml").is_file()
    assert (snapshot / "project" / ".env.example").is_file()

    entries = backup.read_manifest(snapshot / backup.MANIFEST_NAME)
    relatives = [relative for relative, _, _ in entries]

    assert "project/.gitignore" in relatives
    assert "project/.github/workflows/ci.yml" in relatives
    assert "project/.env.example" in relatives
    assert "project/.config/settings.json" in relatives
    assert not any(
        relative.startswith(("project/git", "project/github", "project/env."))
        for relative in relatives
    )

    report = backup.verify_snapshot(snapshot)

    assert report["valid"] is True
    assert report["naming"] == []
    assert report["ambiguous"] == []


def test_normalisation_strips_only_the_dot_slash_prefix():
    """Le prefixe `./` part entier ; aucun autre point n'est retire."""

    assert backup._normalise_relative("./project/.gitignore") == (
        "project/.gitignore"
    )
    assert backup._normalise_relative("./.github/workflows/ci.yml") == (
        ".github/workflows/ci.yml"
    )
    assert backup._normalise_relative(".env.example") == ".env.example"
    assert backup._normalise_relative(".gitignore") == ".gitignore"
    assert backup._normalise_relative("project\\.gitignore") == (
        "project/.gitignore"
    )
    assert backup._normalise_relative(".\\project\\.gitignore") == (
        "project/.gitignore"
    )
    # Un `.` a l'interieur du chemin n'est pas un prefixe : il reste refuse.
    with pytest.raises(backup.ManifestError):

        backup._normalise_relative(".config/./settings.json")


@pytest.mark.parametrize(
    "relative",
    [
        "",
        "/etc/passwd",
        "//serveur/partage/fichier",
        "C:\\Windows\\evil.txt",
        "..\\..\\evil.txt",
        "project/../../evil.txt",
        ".\\..\\evil.txt",
        "project/./",
        "a//b",
        "chemin\x00nul",
    ]
)
def test_normalisation_rejects_unsafe_paths(relative):

    with pytest.raises(backup.ManifestError):

        backup._normalise_relative(relative)


def test_the_historical_reader_keeps_the_dot_of_the_three_old_manifests(tmp_path):
    """182116, 192154 et 121810 ecrivaient `.gitignore` cote fichier."""

    digest = hashlib.sha256(b"").hexdigest().upper()

    cases = [
        (
            ["Categorie", "Fichier", "Taille_octets", "SHA256_source"],
            ["Projet", ".gitignore", 0, digest],
            "Projet/.gitignore"
        ),
        (
            ["Category", "RelativePath", "SizeBytes", "SHA256"],
            ["project", ".gitignore", 0, digest],
            "project/.gitignore"
        ),
        (
            ["Categorie", "Fichier", "Taille_octets", "SHA256_source"],
            ["Projet", ".github\\workflows\\ci.yml", 0, digest],
            "Projet/.github/workflows/ci.yml"
        )
    ]

    for index, (header, row, expected) in enumerate(cases):

        directory = tmp_path / f"manifeste_{index}"
        directory.mkdir()

        write_manifest(directory, header, [row])

        entries = backup.read_manifest(directory / backup.MANIFEST_NAME)

        assert [relative for relative, _, _ in entries] == [expected]


def test_a_lost_dot_in_a_directory_is_resolved_once(tmp_path):
    """Un point perdu sur un repertoire est remis, et signale."""

    directory = tmp_path / "snap"
    (directory / "project" / ".github" / "workflows").mkdir(parents=True)

    target = directory / "project" / ".github" / "workflows" / "ci.yml"
    target.write_text("name: ci\n", encoding="utf-8")

    write_manifest(
        directory,
        ["Path", "Size", "SHA256"],
        [[
            "project\\github\\workflows\\ci.yml",
            target.stat().st_size,
            backup.sha256_file(target).upper()
        ]]
    )

    report = backup.verify_snapshot(directory)

    assert report["valid"] is True
    assert report["naming"] == [
        {
            "manifest": "project/github/workflows/ci.yml",
            "file": "project/.github/workflows/ci.yml"
        }
    ]


def test_an_exact_match_wins_over_a_hidden_namesake(tmp_path):
    """`gitignore` et `.gitignore` ensemble : la correspondance exacte passe."""

    directory = tmp_path / "snap"
    (directory / "project").mkdir(parents=True)
    (directory / "project" / "gitignore").write_text("exact\n", encoding="utf-8")
    (directory / "project" / ".gitignore").write_text("cache\n", encoding="utf-8")

    target = directory / "project" / "gitignore"

    write_manifest(
        directory,
        ["Path", "Size", "SHA256"],
        [[
            "project\\gitignore",
            target.stat().st_size,
            backup.sha256_file(target).upper()
        ]]
    )

    report = backup.verify_snapshot(directory)

    assert report["naming"] == []
    assert report["missing"] == []
    assert report["extra"] == ["project/.gitignore"]
    assert report["valid"] is False


def test_two_possible_hidden_names_are_never_chosen(tmp_path):
    """Deux candidats possibles : ambiguite signalee, rien n'est devine."""

    directory = tmp_path / "snap"
    (directory / "project" / ".github" / "workflows").mkdir(parents=True)
    (directory / "project" / "github" / ".workflows").mkdir(parents=True)

    first = directory / "project" / ".github" / "workflows" / "ci.yml"
    first.write_text("a\n", encoding="utf-8")

    second = directory / "project" / "github" / ".workflows" / "ci.yml"
    second.write_text("b\n", encoding="utf-8")

    write_manifest(
        directory,
        ["Path", "Size", "SHA256"],
        [[
            "project\\github\\workflows\\ci.yml",
            first.stat().st_size,
            backup.sha256_file(first).upper()
        ]]
    )

    report = backup.verify_snapshot(directory)

    assert report["valid"] is False
    assert report["naming"] == []
    assert report["missing"] == ["project/github/workflows/ci.yml"]
    assert report["ambiguous"] == [
        {
            "manifest": "project/github/workflows/ci.yml",
            "files": [
                "project/.github/workflows/ci.yml",
                "project/github/.workflows/ci.yml"
            ]
        }
    ]


def test_a_resolved_dot_still_compares_the_digest(tmp_path):
    """Un point remis ne masque pas un contenu different."""

    directory = tmp_path / "snap"
    (directory / "project").mkdir(parents=True)

    target = directory / "project" / ".gitignore"
    target.write_text("contenu\n", encoding="utf-8")

    write_manifest(
        directory,
        ["Path", "Size", "SHA256"],
        [["project\\gitignore", target.stat().st_size, "0" * 64]]
    )

    report = backup.verify_snapshot(directory)

    assert report["valid"] is False
    assert report["corrupt"] == ["project/.gitignore"]
    assert report["naming"] == [
        {"manifest": "project/gitignore", "file": "project/.gitignore"}
    ]


def test_a_wrong_digest_in_a_current_manifest_is_corrupt(tmp_path):

    volume = make_volume(tmp_path)
    project = make_hidden_project(tmp_path)
    data = make_data(tmp_path)

    result = backup.create_snapshot(
        volume,
        project,
        data,
        stamp="2030-01-01_120000",
        stream=_sink()
    )

    snapshot = Path(result["path"])
    manifest = snapshot / backup.MANIFEST_NAME

    rows = list(csv.reader(manifest.open(encoding="utf-8-sig")))

    for row in rows[1:]:

        if row[0].endswith("app.py"):
            row[2] = "F" * 64

    with manifest.open("w", encoding="utf-8-sig", newline="") as handle:

        writer = csv.writer(handle, quoting=csv.QUOTE_ALL)
        writer.writerows(rows)

    report = backup.verify_snapshot(snapshot)

    assert report["valid"] is False
    assert report["corrupt"] == ["project/src/app.py"]


def test_the_writer_refuses_an_unsafe_relative_path(tmp_path):

    entry = backup.Entry(
        source=tmp_path / "x.txt",
        relative="../evil.txt",
        size=1,
        sha256="0" * 64
    )

    with pytest.raises(backup.ManifestError):

        backup.write_manifest([entry], tmp_path / "manifeste.csv")


def test_a_generated_manifest_is_verified_in_the_same_run(tmp_path):
    """Generation puis relecture : chemins, tailles et empreintes."""

    volume = make_volume(tmp_path)
    project = make_hidden_project(tmp_path)
    data = make_data(tmp_path)

    result = backup.create_snapshot(
        volume,
        project,
        data,
        stamp="2030-01-01_120000",
        stream=_sink()
    )

    snapshot = Path(result["path"])
    entries = backup.read_manifest(snapshot / backup.MANIFEST_NAME)

    assert entries
    assert len({relative for relative, _, _ in entries}) == len(entries)

    for relative, size, digest in entries:

        path = snapshot.joinpath(*relative.split("/"))

        assert path.is_file(), relative
        assert path.stat().st_size == size, relative
        assert backup.sha256_file(path).upper() == digest, relative

    assert backup.main(["--verify", str(snapshot)]) == 0
