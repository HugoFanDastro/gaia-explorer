"""Migration des sauvegardes : detection, manifestes, copie verifiee."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from tools import migrate_backups as migration


def write_snapshot(root, name, files, manifest_header=None, manifest_rows=None):

    directory = Path(root) / name
    (directory / "project").mkdir(parents=True)

    for relative, content in files.items():

        path = directory / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    if manifest_header is not None:

        with (directory / "MANIFEST_SHA256.csv").open(
            "w", encoding="utf-8-sig", newline=""
        ) as handle:

            writer = csv.writer(handle)
            writer.writerow(manifest_header)

            for relative in manifest_rows or files:

                path = directory / relative
                values = [
                    relative,
                    path.stat().st_size,
                    migration.sha256_file(path).upper()
                ]

                # Les anciens formats ajoutent une colonne de categorie.
                if manifest_header[0] not in migration.PATH_KEYS:
                    values = ["code"] + values

                writer.writerow(values)

    return directory


FILES = {
    "project/main.py": "print('ok')\n",
    "project/src/module.py": "value = 1\n"
}


def test_snapshots_are_detected_by_manifest_or_by_root(tmp_path):

    write_snapshot(tmp_path, "GAIA_Explorer_a", FILES, ["Path", "Size", "SHA256"])
    write_snapshot(tmp_path, "GAIA_Explorer_b", FILES)

    (tmp_path / "System Volume Information").mkdir()
    (tmp_path / "notes").mkdir()

    names = [path.name for path in migration.snapshot_directories(tmp_path)]

    assert names == ["GAIA_Explorer_a", "GAIA_Explorer_b"]


def test_the_four_manifest_formats_are_read(tmp_path):

    formats = [
        ["Path", "Size", "SHA256"],
        ["Fichier", "Octets", "SHA256_Source", "SHA256_Sauvegarde"],
        ["Categorie", "Fichier", "Taille_octets", "SHA256_source"],
        ["Category", "RelativePath", "SizeBytes", "SHA256"]
    ]

    for index, header in enumerate(formats):

        directory = write_snapshot(
            tmp_path, f"snap_{index}", FILES, header
        )

        rows = migration.read_manifest(directory)

        # Une colonne de categorie fait partie du chemin.
        prefix = "code/" if header[0] not in migration.PATH_KEYS else ""

        assert set(rows) == {prefix + name for name in FILES}
        assert rows[prefix + "project/main.py"]["sha256"] == (
            migration.sha256_file(directory / "project/main.py").upper()
        )


def test_a_category_column_is_part_of_the_path(tmp_path):

    directory = tmp_path / "snap"
    (directory / "project").mkdir(parents=True)

    target = directory / "project/main.py"
    target.write_text("x", encoding="utf-8")

    (directory / "MANIFEST_SHA256.csv").write_text(
        '"Categorie","Fichier","Taille_octets","SHA256_source"\n'
        f'"project","main.py","{target.stat().st_size}","'
        + migration.sha256_file(target).upper()
        + '"\n',
        encoding="utf-8-sig"
    )

    rows = migration.read_manifest(directory)

    assert list(rows) == ["project/main.py"]
    assert migration.inventory(directory)["verified"] is True


def test_an_inventory_verifies_the_manifest(tmp_path):

    directory = write_snapshot(
        tmp_path, "snap", FILES, ["Path", "Size", "SHA256"]
    )

    entry = migration.inventory(directory)

    # Le manifeste lui-meme est compte : il fait partie de la copie.
    assert entry["files"] == 3
    assert entry["verified"] is True
    assert entry["corrupt"] == []


def test_a_modified_file_is_reported(tmp_path):

    directory = write_snapshot(
        tmp_path, "snap", FILES, ["Path", "Size", "SHA256"]
    )

    (directory / "project/main.py").write_text("tampered\n", encoding="utf-8")

    entry = migration.inventory(directory)

    assert entry["verified"] is False
    assert entry["corrupt"] == ["project/main.py"]


def test_an_unreadable_manifest_is_not_a_proof(tmp_path):

    directory = write_snapshot(tmp_path, "snap", FILES)

    (directory / "MANIFEST_SHA256.csv").write_text(
        "a,b\n1,2\n", encoding="utf-8"
    )

    entry = migration.inventory(directory)

    assert entry["manifest_comparable"] is False
    assert entry["verified"] is True


def test_a_copy_is_verified_and_never_overwritten(tmp_path):

    source = write_snapshot(
        tmp_path / "source", "snap", FILES, ["Path", "Size", "SHA256"]
    )
    destination = tmp_path / "dest"
    destination.mkdir()

    entry = migration.inventory(source)
    first = migration.copy_snapshot(source, destination / "snap", entry)

    assert first == {"copied": True, "verified": True, "reason": "copie verifiee"}
    assert (destination / "snap" / "project/main.py").is_file()

    again = migration.copy_snapshot(source, destination / "snap", entry)

    assert again["copied"] is False
    assert again["verified"] is True

    (destination / "snap" / "project/main.py").write_text(
        "different\n", encoding="utf-8"
    )

    conflict = migration.copy_snapshot(source, destination / "snap", entry)

    assert conflict["copied"] is False
    assert conflict["verified"] is False
    assert (destination / "snap" / "project/main.py").read_text(
        encoding="utf-8"
    ) == "different\n"


def test_the_run_refuses_a_destination_without_marker(tmp_path, capsys):

    source = tmp_path / "source"
    source.mkdir()
    write_snapshot(source, "snap", FILES, ["Path", "Size", "SHA256"])

    destination = tmp_path / "dest"
    destination.mkdir()

    assert migration.run(
        type("Args", (), {
            "source": str(source), "dest": str(destination), "dry_run": False
        })()
    ) == 2

    assert "Marqueur" in capsys.readouterr().out


def test_a_dry_run_writes_nothing(tmp_path):

    source = tmp_path / "source"
    source.mkdir()
    write_snapshot(source, "snap", FILES, ["Path", "Size", "SHA256"])

    destination = tmp_path / "dest"
    destination.mkdir()
    (destination / migration.MARKER).write_text("", encoding="utf-8")

    code = migration.run(
        type("Args", (), {
            "source": str(source), "dest": str(destination), "dry_run": True
        })()
    )

    assert code == 0
    assert not (destination / "snap").exists()
    assert not (destination / f"{migration.REPORT}.json").exists()


def test_a_real_run_copies_and_writes_the_report(tmp_path):

    source = tmp_path / "source"
    source.mkdir()
    write_snapshot(source, "snap", FILES, ["Path", "Size", "SHA256"])

    destination = tmp_path / "dest"
    destination.mkdir()
    (destination / migration.MARKER).write_text("", encoding="utf-8")

    code = migration.run(
        type("Args", (), {
            "source": str(source), "dest": str(destination), "dry_run": False
        })()
    )

    assert code == 0
    assert (destination / "snap" / "project/main.py").is_file()

    report = json.loads(
        (destination / f"{migration.REPORT}.json").read_text(encoding="utf-8")
    )

    assert report["failures"] == 0
    assert report["snapshots"][0]["migration"]["verified"] is True
    assert (destination / f"{migration.REPORT}.txt").is_file()
