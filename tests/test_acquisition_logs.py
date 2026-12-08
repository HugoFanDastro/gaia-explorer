"""Archivage et extraction des journaux texte (OBS01-FINAL).

Les journaux de test sont synthetiques, au format reel imprime par le moteur.
"""

import json
from pathlib import Path

import pytest

from src.observability.acquisition_logs import (
    archive_logs,
    compare_with_manifest,
    extract_session,
    parse_eta,
    parse_rate,
    summarise
)

SAMPLE = """=== GAIA EXPLORER ===
Release : DR4 (gaiadr4.gaia_source)
Stockage local : C:\\GAIA_Data\\DR4
Mode : full_sky
Rayon : 100 pc
Hors ligne : False

=== ACQUISITION GAIA DR4 ===
Rayon de selection : 100.0 pc
Niveau HEALPix initial : 2
Regions a traiter : 3
Ciel entier : True

[#-----------------------------]  33.3% | 1/3 | CACHE | +1670 sources | Total : 1670 | 0.04s | Restant : Calcul en cours | Debit : N/A
Telechargement niveau 2, region 9...
[##----------------------------]  66.7% | 2/3 | TELECHARGE | +2116 sources | Total : 3786 | 19.62s | Restant : ~6min 12s | Debit : 108 sources/s
Telechargement niveau 2, region 18...
SUBDIVISION : niveau 2, pixel 18 -> 4 sous-regions
Telechargement niveau 3, region 72...
[##############################] 100.0% | 3/3 | TELECHARGE | +1698 sources | Total : 5484 | 11.19s | Restant : 0s | Debit : 152 sources/s
Delai reseau depasse : tentative 1/3

=== BILAN FINAL ===
Sources : 5484
Regions initiales : 3
Regions telechargees : 2
Regions en cache : 1
Duree : 30.85s
Stockage : 76.60 Mio
Tentatives HTTP : 7/20000

Catalogue sauvegarde : C:\\GAIA_Data\\DR4\\raw\\gaia_dr4_full_sky_100pc.parquet
Operation terminee.
"""


def test_helpers_parse_eta_and_rate():

    assert parse_eta("~6min 12s") == 372.0
    assert parse_eta("0s") == 0.0
    assert parse_eta("Calcul en cours") is None
    assert parse_rate("108 sources/s") == 108.0
    assert parse_rate("N/A") is None


def test_extract_session_reads_every_field():

    session = extract_session(SAMPLE, source_name="session.txt")

    header = session["header"]

    assert header["release"] == "DR4"
    assert header["source_table"] == "gaiadr4.gaia_source"
    assert header["mode"] == "full_sky"
    assert header["healpix_level"] == 2
    assert header["regions_planned"] == 3
    assert header["full_sky"] is True
    assert header["storage_root"] == "<data>\\DR4"

    regions = session["regions"]

    assert len(regions) == 3
    assert regions[0]["status"] == "CACHE"
    assert regions[0]["region_known"] is False
    assert regions[0]["pixel"] is None

    assert regions[1]["status"] == "TELECHARGE"
    assert regions[1]["level"] == 2
    assert regions[1]["pixel"] == 9
    assert regions[1]["sources_added"] == 2116
    assert regions[1]["duration_s"] == 19.62
    assert regions[1]["eta_s"] == 372.0
    assert regions[1]["rate_sources_s"] == 108.0

    assert regions[2]["level"] == 3
    assert regions[2]["pixel"] == 72
    assert regions[2]["cumulative_sources"] == 5484

    assert session["subdivisions"] == [
        {"level": 2, "pixel": 18, "kind": "overflow", "cached_regions": None}
    ]

    assert len(session["errors"]) == 1
    assert "Delai reseau depasse" in session["errors"][0]["text"]

    totals = session["totals"]

    assert totals["sources"] == 5484
    assert totals["regions_downloaded"] == 2
    assert totals["regions_cached"] == 1
    assert totals["duration_s"] == 30.85
    assert totals["storage_mib"] == 76.60
    assert totals["http_attempts"] == 7
    assert totals["http_budget"] == 20000
    assert totals["catalogue"] == "<data>\\DR4\\raw\\gaia_dr4_full_sky_100pc.parquet"


def test_summary_separates_cache_and_download():

    summary = summarise(extract_session(SAMPLE))

    assert summary["downloaded_regions"] == 2
    assert summary["cached_regions"] == 1
    assert summary["download_sources"] == 3814
    assert summary["download_seconds"] == pytest.approx(30.81)
    assert round(summary["throughput_sources_s"], 2) == 123.79
    assert summary["regions_with_unknown_pixel"] == 1
    assert summary["eta_first_s"] == 372.0
    assert summary["eta_last_s"] == 0.0


def test_archive_copies_bytes_and_hashes(tmp_path):

    source = tmp_path / "session.txt"
    source.write_text(SAMPLE, encoding="utf-8")
    before = source.read_bytes()

    result = archive_logs([source], data_dir=tmp_path / "data", release="DR4")

    entry = result["manifest"]["entries"][0]

    assert entry["bytes"] == len(before)
    assert len(entry["sha256"]) == 64
    assert source.read_bytes() == before

    archived = result["root"] / "originals" / "session.txt"

    assert archived.read_bytes() == before
    assert result["manifest"]["originals_modified"] is False

    extracted = json.loads(
        (result["root"] / "extracted" / "session.json").read_text(encoding="utf-8")
    )

    assert extracted["sha256"] == entry["sha256"]
    assert extracted["summary"]["progress_lines"] == 3

    text = json.dumps(extracted, ensure_ascii=False)

    assert "C:\\\\Users" not in text
    assert "GAIA_Data\\\\DR4" not in text.replace("<data>", "")


def test_archive_keeps_same_name_twice(tmp_path):

    first = tmp_path / "a" / "session.txt"
    second = tmp_path / "b" / "session.txt"

    first.parent.mkdir()
    second.parent.mkdir()
    first.write_text(SAMPLE, encoding="utf-8")
    second.write_text(SAMPLE + "\n", encoding="utf-8")

    result = archive_logs([first, second], data_dir=tmp_path / "data")

    names = [entry["archived_as"] for entry in result["manifest"]["entries"]]

    assert len(set(names)) == 2
    assert (result["root"] / "originals" / names[0]).is_file()
    assert (result["root"] / "originals" / names[1]).is_file()


def test_compare_detects_matching_and_mismatching_totals():

    session = extract_session(SAMPLE)
    session["summary"] = summarise(session)

    manifest = {
        "totals": {"catalogue_rows": 5484},
        "healpix_tree": {
            "terminal_regions": 3,
            "initial_regions_expected": 3,
            "internal_regions": 1
        }
    }

    findings = {
        finding["item"]: finding
        for finding in compare_with_manifest([session], manifest)
    }

    assert findings["sources"]["equal"] is True
    assert findings["regions_finales"]["equal"] is True
    assert findings["regions_initiales"]["equal"] is True
    assert findings["subdivisions_vues_dans_le_texte"]["equal"] is None

    manifest["totals"]["catalogue_rows"] = 5485

    findings = {
        finding["item"]: finding
        for finding in compare_with_manifest([session], manifest)
    }

    assert findings["sources"]["equal"] is False
