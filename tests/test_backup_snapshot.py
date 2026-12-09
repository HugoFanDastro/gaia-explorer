"""Tests hors ligne des outils de sauvegarde et de restauration.

Aucun test ne lit le catalogue reel, n'ecrit dans C:\\GAIA_Data, ne touche un
volume de sauvegarde ni n'accede au reseau : toutes les donnees sont
synthetiques et vivent dans tmp_path.
"""

import csv
import hashlib
import shutil
from pathlib import Path

import pytest

from tools import backup_snapshot as backup
from tools import restore_snapshot as restore

# Le manifeste de reference utilise un separateur Windows : la chaine doit
# rester litterale, d'ou la chaine brute.
TRAVERSAL_ENTRY = "..\\..\\evil.txt"


def make_volume(tmp_path):

    volume = tmp_path / "volume"

    volume.mkdir()

    (volume / backup.VOLUME_MARKER_NAME).write_text(
        "volume autorise\n",
        encoding="utf-8"
    )

    return volume


def make_project(tmp_path):

    project = tmp_path / "projet"

    (project / "src").mkdir(parents=True)
    (project / "src" / "app.py").write_text(
        "print('ok')\n",
        encoding="utf-8"
    )
    (project / "README.md").write_text("documentation\n", encoding="utf-8")

    (project / "docs").mkdir()
    (project / "docs" / "science.md").write_text(
        "contenu\n",
        encoding="utf-8"
    )

    (project / ".venv" / "Lib").mkdir(parents=True)
    (project / ".venv" / "Lib" / "skip.py").write_text("x\n", encoding="utf-8")

    (project / "__pycache__").mkdir()
    (project / "__pycache__" / "skip.pyc").write_bytes(b"cache")

    (project / "web" / "node_modules" / "three").mkdir(parents=True)
    (project / "web" / "node_modules" / "three" / "index.js").write_text(
        "three\n",
        encoding="utf-8"
    )

    return project


def make_data(tmp_path):

    data = tmp_path / "donnees"

    (data / "raw").mkdir(parents=True)
    (data / "raw" / "gaia_dr3_full_sky_100pc.parquet").write_bytes(
        b"PARQUET" * 512
    )

    (data / "cache" / "simbad").mkdir(parents=True)
    (data / "cache" / "simbad" / "name_index.json").write_text(
        "{}",
        encoding="utf-8"
    )

    (data / "audits").mkdir()
    (data / "audits" / "rapport.json").write_text(
        "{}",
        encoding="utf-8"
    )

    (data / "logs").mkdir()
    (data / "logs" / "uvicorn.log").write_text(
        "journal\n",
        encoding="utf-8"
    )

    return data


def build(tmp_path, stamp="2030-01-01_120000"):

    volume = make_volume(tmp_path)
    project = make_project(tmp_path)
    data = make_data(tmp_path)

    result = backup.create_snapshot(
        volume,
        project,
        data,
        stamp=stamp,
        stream=_sink()
    )

    return volume, project, data, result


def _sink():

    import io

    return io.StringIO()


def snapshot_path(volume, stamp="2030-01-01_120000"):

    return volume / f"{backup.SNAPSHOT_PREFIX}_{stamp}"


def test_snapshot_copies_and_verifies(tmp_path):

    volume, project, data, result = build(tmp_path)

    snapshot = Path(result["path"])

    assert snapshot.is_dir()
    assert result["files"] == 6
    assert (snapshot / backup.MANIFEST_NAME).is_file()
    assert (snapshot / backup.RESTORE_NOTICE_NAME).is_file()
    assert (snapshot / backup.VERIFICATION_REPORT_NAME).is_file()

    assert (snapshot / "project" / "src" / "app.py").is_file()
    assert (snapshot / "project" / "docs" / "science.md").is_file()
    assert (
        snapshot / "data" / "raw" / "gaia_dr3_full_sky_100pc.parquet"
    ).is_file()
    assert (
        snapshot / "data" / "cache" / "simbad" / "name_index.json"
    ).is_file()

    assert not (snapshot / "project" / ".venv").exists()
    assert not (snapshot / "project" / "__pycache__").exists()
    assert not (snapshot / "project" / "web" / "node_modules").exists()
    assert not (snapshot / "data" / "logs").exists()

    report = backup.verify_snapshot(snapshot)

    assert report["valid"]
    assert report["files"] == 6
    assert report["missing"] == []
    assert report["extra"] == []
    assert report["corrupt"] == []


def test_dry_run_writes_nothing(tmp_path):

    volume = make_volume(tmp_path)
    project = make_project(tmp_path)
    data = make_data(tmp_path)

    result = backup.create_snapshot(
        volume,
        project,
        data,
        dry_run=True,
        stamp="2030-01-01_120000",
        stream=_sink()
    )

    assert result["dry_run"] is True
    assert result["files"] == 6
    assert sorted(path.name for path in volume.iterdir()) == [
        backup.VOLUME_MARKER_NAME
    ]


def test_destination_without_marker_refused(tmp_path):

    project = make_project(tmp_path)
    data = make_data(tmp_path)

    volume = tmp_path / "sans_marqueur"
    volume.mkdir()

    with pytest.raises(backup.SnapshotError):

        backup.create_snapshot(volume, project, data, stream=_sink())


def test_destination_inside_project_refused(tmp_path):

    project = make_project(tmp_path)
    data = make_data(tmp_path)

    inner = project / "sauvegardes"
    inner.mkdir()
    (inner / backup.VOLUME_MARKER_NAME).write_text("x", encoding="utf-8")

    with pytest.raises(backup.SnapshotError):

        backup.create_snapshot(inner, project, data, stream=_sink())


def test_insufficient_space_refused(tmp_path, monkeypatch):

    volume = make_volume(tmp_path)
    project = make_project(tmp_path)
    data = make_data(tmp_path)

    monkeypatch.setattr(
        backup,
        "free_bytes_at",
        lambda path: 1024
    )

    with pytest.raises(backup.SnapshotError):

        backup.create_snapshot(
            volume,
            project,
            data,
            stamp="2030-01-01_120000",
            stream=_sink()
        )


def test_name_collision_refused(tmp_path):

    volume, project, data, _ = build(tmp_path)

    with pytest.raises(backup.SnapshotError):

        backup.create_snapshot(
            volume,
            project,
            data,
            stamp="2030-01-01_120000",
            stream=_sink()
        )


def test_missing_file_is_detected(tmp_path):

    volume, _, _, result = build(tmp_path)

    snapshot = Path(result["path"])

    (snapshot / "project" / "README.md").unlink()

    report = backup.verify_snapshot(snapshot)

    assert not report["valid"]
    assert report["missing"] == ["project/README.md"]


def test_extra_file_is_detected(tmp_path):

    volume, _, _, result = build(tmp_path)

    snapshot = Path(result["path"])

    (snapshot / "project" / "intrus.txt").write_text("x", encoding="utf-8")

    report = backup.verify_snapshot(snapshot)

    assert not report["valid"]
    assert report["extra"] == ["project/intrus.txt"]


def test_corrupted_file_is_detected(tmp_path):

    volume, _, _, result = build(tmp_path)

    snapshot = Path(result["path"])

    target = snapshot / "project" / "README.md"

    original = target.read_bytes()

    target.write_bytes(bytes([original[0] ^ 0xFF]) + original[1:])

    report = backup.verify_snapshot(snapshot)

    assert not report["valid"]
    assert report["corrupt"] == ["project/README.md"]


def test_manifest_rejects_invalid_header(tmp_path):

    volume, _, _, result = build(tmp_path)

    manifest = Path(result["path"]) / backup.MANIFEST_NAME

    manifest.write_text(
        '"Chemin","Taille","Empreinte"\n',
        encoding="utf-8"
    )

    with pytest.raises(backup.ManifestError):

        backup.read_manifest(manifest)


def test_manifest_rejects_traversal_and_absolute_paths(tmp_path):

    manifest = tmp_path / "manifeste.csv"

    base = '"Path","Size","SHA256"\n'
    digest = "A" * 64

    for relative in (TRAVERSAL_ENTRY, "/etc/passwd", "C:\\Windows\\evil"):

        manifest.write_text(
            base + f'"{relative}","1","{digest}"\n',
            encoding="utf-8"
        )

        with pytest.raises(backup.ManifestError):

            backup.read_manifest(manifest)


def test_manifest_accepts_legacy_format(tmp_path):

    manifest = tmp_path / "manifeste.csv"
    digest = hashlib.sha256(b"x").hexdigest().upper()

    manifest.write_text(
        '"Path","Size","SHA256"\n'
        f'"project\\src\\app.py","1","{digest}"\n'
        f'"data\\raw\\catalogue.parquet","1","{digest}"\n',
        encoding="utf-8-sig"
    )

    entries = backup.read_manifest(manifest)

    assert entries == [
        ("project/src/app.py", 1, digest),
        ("data/raw/catalogue.parquet", 1, digest)
    ]


def test_source_modified_during_copy_marks_snapshot_incomplete(
    tmp_path,
    monkeypatch
):

    volume = make_volume(tmp_path)
    project = make_project(tmp_path)
    data = make_data(tmp_path)

    original = backup._copy_one

    def tampering(entry, partial_root):

        result = original(entry, partial_root)

        if entry.relative.endswith("README.md"):

            entry.source.write_text(
                "modifie pendant la copie\n",
                encoding="utf-8"
            )

        return result

    monkeypatch.setattr(backup, "_copy_one", tampering)

    with pytest.raises(backup.SnapshotIncomplete):

        backup.create_snapshot(
            volume,
            project,
            data,
            stamp="2030-01-01_120000",
            stream=_sink()
        )

    assert not snapshot_path(volume).exists()
    assert (
        volume / f".{backup.SNAPSHOT_PREFIX}_2030-01-01_120000.partial"
    ).is_dir()


def test_interrupted_copy_keeps_partial_and_exits_one(
    tmp_path,
    monkeypatch
):

    volume = make_volume(tmp_path)
    project = make_project(tmp_path)
    data = make_data(tmp_path)

    original = backup._copy_one
    calls = {"count": 0}

    def failing(entry, partial_root):

        calls["count"] += 1

        if calls["count"] == 3:

            raise OSError("disque plein")

        return original(entry, partial_root)

    monkeypatch.setattr(backup, "_copy_one", failing)

    code = backup.main([
        "--dest", str(volume),
        "--project", str(project),
        "--data-dir", str(data)
    ])

    assert code == 1
    assert not snapshot_path(volume).exists()
    assert list(volume.glob(".*.partial"))


def test_verify_cli_exit_codes(tmp_path):

    volume, _, _, result = build(tmp_path)

    snapshot = Path(result["path"])

    assert backup.main(["--verify", str(snapshot)]) == 0

    (snapshot / "project" / "README.md").unlink()

    assert backup.main(["--verify", str(snapshot)]) == 1

    empty = tmp_path / "vide"
    empty.mkdir()

    assert backup.main(["--verify", str(empty)]) == 2


def test_restore_extracts_verified_files(tmp_path):

    volume, project, data, result = build(tmp_path)

    target = tmp_path / "restauration"

    report = restore.restore(
        result["path"],
        target,
        project_root=project,
        data_dir=data,
        stream=_sink()
    )

    assert report["files"] == 6

    restored = target / "project" / "src" / "app.py"

    assert restored.read_text(encoding="utf-8") == "print('ok')\n"

    assert (
        target / "data" / "raw" / "gaia_dr3_full_sky_100pc.parquet"
    ).is_file()
    assert not (target / "data" / "logs").exists()

    source = Path(result["path"]) / "project" / "README.md"

    assert (
        hashlib.sha256((target / "project" / "README.md").read_bytes())
        .hexdigest()
        == hashlib.sha256(source.read_bytes()).hexdigest()
    )


def test_restore_dry_run_writes_nothing(tmp_path):

    volume, project, data, result = build(tmp_path)

    target = tmp_path / "restauration"

    report = restore.restore(
        result["path"],
        target,
        project_root=project,
        data_dir=data,
        dry_run=True,
        stream=_sink()
    )

    assert report["dry_run"] is True
    assert not target.exists()


def test_restore_refuses_target_inside_project(tmp_path):

    volume, project, data, result = build(tmp_path)

    with pytest.raises(restore.RestoreError):

        restore.restore(
            result["path"],
            project / "restauration",
            project_root=project,
            data_dir=data,
            stream=_sink()
        )


def test_restore_refuses_non_empty_target(tmp_path):

    volume, project, data, result = build(tmp_path)

    target = tmp_path / "restauration"
    target.mkdir()
    (target / "occupant.txt").write_text("x", encoding="utf-8")

    with pytest.raises(restore.RestoreError):

        restore.restore(
            result["path"],
            target,
            project_root=project,
            data_dir=data,
            stream=_sink()
        )


def test_restore_refuses_corrupted_snapshot(tmp_path):

    volume, project, data, result = build(tmp_path)

    snapshot = Path(result["path"])

    target_file = snapshot / "project" / "README.md"

    target_file.write_text("corrompu\n", encoding="utf-8")

    target = tmp_path / "restauration"

    with pytest.raises(restore.RestoreError):

        restore.restore(
            snapshot,
            target,
            project_root=project,
            data_dir=data,
            stream=_sink()
        )

    assert not target.exists()


def test_restore_rejects_traversal_entry(tmp_path):

    volume, project, data, result = build(tmp_path)

    snapshot = tmp_path / "sauvegarde_piegee"

    shutil.copytree(result["path"], snapshot)

    manifest = snapshot / backup.MANIFEST_NAME

    rows = list(csv.reader(manifest.open(encoding="utf-8-sig")))

    rows.append([TRAVERSAL_ENTRY, "1", "A" * 64])

    with manifest.open("w", encoding="utf-8-sig", newline="") as handle:

        writer = csv.writer(handle, quoting=csv.QUOTE_ALL)
        writer.writerows(rows)

    target = tmp_path / "restauration"

    with pytest.raises((backup.ManifestError, restore.RestoreError)):

        restore.restore(
            snapshot,
            target,
            project_root=project,
            data_dir=data,
            stream=_sink()
        )

    assert not (tmp_path / "evil.txt").exists()
    assert not (tmp_path.parent / "evil.txt").exists()


def test_restore_interrupted_leaves_partial_target(tmp_path, monkeypatch):

    volume, project, data, result = build(tmp_path)

    original = restore.sha256_file
    calls = {"count": 0}

    def failing(path):

        calls["count"] += 1

        if calls["count"] == 3:

            raise OSError("disque plein")

        return original(path)

    monkeypatch.setattr(restore, "sha256_file", failing)

    target = tmp_path / "restauration"

    code = restore.main([
        "--snapshot", result["path"],
        "--target", str(target),
        "--project", str(project),
        "--data-dir", str(data)
    ])

    assert code == 1
    assert target.is_dir()
    assert any(target.rglob("*.py"))


def test_restore_cli_returns_two_on_invalid_manifest(tmp_path):

    volume, project, data, result = build(tmp_path)

    snapshot = Path(result["path"])

    (snapshot / backup.MANIFEST_NAME).write_text(
        '"Chemin","Taille","Empreinte"\n',
        encoding="utf-8"
    )

    target = tmp_path / "restauration"

    code = restore.main([
        "--snapshot", str(snapshot),
        "--target", str(target),
        "--project", str(project),
        "--data-dir", str(data)
    ])

    assert code == 2


def test_a_compact_snapshot_omits_the_catalogues(tmp_path):
    """Une copie critique laisse les catalogues, et le dit."""

    volume = make_volume(tmp_path)
    project = make_project(tmp_path)
    data = make_data(tmp_path)

    (data / "DR4" / "raw").mkdir(parents=True)
    (data / "DR4" / "raw" / "gaia_dr4_full_sky_100pc.parquet").write_bytes(
        b"PARQUET" * 512
    )

    result = backup.create_snapshot(
        volume,
        project,
        data,
        stamp="2030-01-01_120000",
        stream=_sink(),
        skip_catalogues=True
    )

    snapshot = Path(result["path"])

    assert not (snapshot / "data" / "raw").exists()
    assert not (snapshot / "data" / "DR4" / "raw").exists()
    assert (snapshot / "data" / "cache" / "simbad" / "name_index.json").is_file()
    assert (snapshot / "project" / "src" / "app.py").is_file()

    notice = (snapshot / "RESTORE_NOTICE.txt").read_text(encoding="utf-8")

    assert "Repertoires de donnees volontairement exclus" in notice
    assert "data/raw" in notice
    assert "data/DR4/raw" in notice


def test_a_full_snapshot_keeps_the_catalogues(tmp_path):

    volume, project, data, result = build(tmp_path)

    snapshot = Path(result["path"])

    assert (snapshot / "data" / "raw" / "gaia_dr3_full_sky_100pc.parquet").is_file()


def test_a_critical_snapshot_keeps_only_what_rebuilds_the_project(tmp_path):
    """La copie critique laisse catalogues, caches et resultats derives."""

    volume = make_volume(tmp_path)
    project = make_project(tmp_path)
    data = make_data(tmp_path)

    (data / "DR4" / "raw").mkdir(parents=True)
    (data / "DR4" / "raw" / "gaia_dr4_full_sky_100pc.parquet").write_bytes(
        b"PARQUET" * 512
    )
    (data / "DR4" / "cache").mkdir(parents=True)
    (data / "DR4" / "cache" / "pixel.parquet").write_bytes(b"CACHE")
    (data / "validations" / "dr4_02").mkdir(parents=True)
    (data / "validations" / "dr4_02" / "derived.parquet").write_bytes(b"DERIVED")

    result = backup.create_snapshot(
        volume,
        project,
        data,
        stamp="2030-01-01_120000",
        stream=_sink(),
        critical_only=True
    )

    snapshot = Path(result["path"])

    assert not (snapshot / "data" / "raw").exists()
    assert not (snapshot / "data" / "DR4" / "raw").exists()
    assert not (snapshot / "data" / "DR4" / "cache").exists()
    assert not (snapshot / "data" / "validations").exists()

    # Ce qui reconstruit le projet reste.
    assert (snapshot / "project" / "src" / "app.py").is_file()
    assert (snapshot / "project" / "docs" / "science.md").is_file()
    assert (snapshot / "data" / "audits" / "rapport.json").is_file()

    notice = (snapshot / "RESTORE_NOTICE.txt").read_text(encoding="utf-8")

    assert "data/validations" in notice
    assert "data/DR4/cache" in notice


def test_the_verifier_reads_the_four_historical_formats(tmp_path):
    """Les quatre formats de manifeste sont verifiables, sans exception."""

    headers = [
        ["Path", "Size", "SHA256"],
        ["Fichier", "Octets", "SHA256_Source", "SHA256_Sauvegarde"],
        ["Categorie", "Fichier", "Taille_octets", "SHA256_source"],
        ["Category", "RelativePath", "SizeBytes", "SHA256"]
    ]

    for index, header in enumerate(headers):

        directory = tmp_path / f"snap_{index}"
        (directory / "project" / "src").mkdir(parents=True)
        target = directory / "project" / "src" / "app.py"
        target.write_text("print('ok')\n", encoding="utf-8")

        digest = backup.sha256_file(target).upper()
        size = target.stat().st_size

        with (directory / backup.MANIFEST_NAME).open(
            "w", encoding="utf-8-sig", newline=""
        ) as handle:

            writer = csv.writer(handle, quoting=csv.QUOTE_ALL)
            writer.writerow(header)

            if "Categorie" in header or "Category" in header:
                writer.writerow(["project", "src/app.py", size, digest])
            elif header[0] == "Fichier":
                writer.writerow(["project/src/app.py", size, digest, digest])
            else:
                writer.writerow(["project/src/app.py", size, digest])

        report = backup.verify_snapshot(directory)

        assert report["valid"] is True, index
        assert report["format"] in ("courant", "historique")
        assert report["files"] == 1


def test_the_verifier_names_a_lost_leading_dot(tmp_path):
    """Un point initial perdu est un ecart de nommage, pas une corruption."""

    directory = tmp_path / "snap"
    (directory / "project").mkdir(parents=True)
    target = directory / "project" / ".gitignore"
    target.write_text("", encoding="utf-8")

    with (directory / backup.MANIFEST_NAME).open(
        "w", encoding="utf-8-sig", newline=""
    ) as handle:

        writer = csv.writer(handle, quoting=csv.QUOTE_ALL)
        writer.writerow(["Categorie", "Fichier", "Taille_octets", "SHA256_source"])
        writer.writerow(["project", "gitignore", 0, backup.sha256_file(target)])

    report = backup.verify_snapshot(directory)

    assert report["valid"] is True
    assert report["naming"] == [
        {"manifest": "project/gitignore", "file": "project/.gitignore"}
    ]
    assert report["corrupt"] == []


def test_an_absent_manifest_is_not_a_proof_of_integrity(tmp_path):
    """Sans manifeste, l'integrite historique n'est pas demontrable."""

    directory = tmp_path / "snap"
    (directory / "project").mkdir(parents=True)
    (directory / "project" / "app.py").write_text("x\n", encoding="utf-8")

    with pytest.raises(backup.ManifestError) as error:
        backup.verify_snapshot(directory)

    assert "Integrite historique non demontrable" in str(error.value)
