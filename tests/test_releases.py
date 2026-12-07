from pathlib import Path

import pandas as pd
import pytest

import main as app
from config import releases
from config.releases import (
    CORE_COLUMNS,
    DR3,
    DR4,
    DR4_COLUMNS,
    get_release,
)
from config.settings import CACHE_DIR, DATA_DIR, GAIA_CATALOGUE_PREFIX, RAW_DIR
from src.catalogs import gaia


def test_dr3_keeps_historical_paths():
    assert DR3.data_dir == DATA_DIR
    assert DR3.raw_dir == RAW_DIR
    assert DR3.cache_dir == CACHE_DIR
    assert DR3.catalogue_prefix == GAIA_CATALOGUE_PREFIX == "gaia_dr3"
    assert DR3.source_table == "gaiadr3.gaia_source"
    assert DR3.reference_epoch == 2016.0


def test_dr4_lives_in_its_own_tree():
    assert DR4.data_dir == DATA_DIR / "DR4"
    assert DR4.raw_dir == DATA_DIR / "DR4" / "raw"
    assert DR4.cache_dir == DATA_DIR / "DR4" / "cache"
    assert DR4.lock_path == DATA_DIR / "DR4" / "acquisition.lock"
    assert DR4.catalogue_prefix == "gaia_dr4"
    assert DR4.source_table == "gaiadr4.gaia_source"


def test_release_storage_never_overlaps():
    for attribute in ("raw_dir", "cache_dir", "processed_dir", "lock_path"):
        dr3_path = Path(getattr(DR3, attribute))
        dr4_path = Path(getattr(DR4, attribute))
        assert dr3_path != dr4_path
        assert not dr4_path.is_relative_to(dr3_path)
        assert not dr3_path.is_relative_to(dr4_path)


def test_dr4_columns_extend_the_core_set():
    assert tuple(CORE_COLUMNS) == DR3.columns
    assert set(CORE_COLUMNS) <= set(DR4_COLUMNS)
    assert len(DR4_COLUMNS) == len(set(DR4_COLUMNS))
    for column in (
        "parallax_over_error",
        "ra_error",
        "dec_error",
        "pmra_error",
        "pmdec_error",
        "radial_velocity_error",
        "parallax_pmra_corr",
        "parallax_pmdec_corr",
        "pmra_pmdec_corr",
        "astrometric_excess_noise",
        "ruwe",
        "visibility_periods_used",
        "phot_bp_mean_flux_error",
        "phot_rp_mean_flux_error",
        "ref_epoch",
    ):
        assert column in DR4_COLUMNS


def test_dr4_epoch_is_not_assumed():
    # L'epoque DR4 est lue par ligne (ref_epoch) : aucune valeur n'est copiee
    # de DR3.
    assert DR3.reference_epoch == 2016.0
    assert DR4.reference_epoch is None
    assert "ref_epoch" in DR4_COLUMNS


def test_unknown_release_is_rejected():
    with pytest.raises(ValueError):
        get_release("DR5")


def test_resolve_release_dr3_uses_module_paths(monkeypatch, tmp_path):
    monkeypatch.setattr(app, "RAW_DIR", tmp_path)
    monkeypatch.setattr(app, "DATA_DIR", tmp_path / "data")

    release = app.resolve_release("DR3")

    assert release.raw_dir == tmp_path
    assert release.cache_dir == tmp_path / "data" / "cache"
    assert release.lock_path == tmp_path / "data" / "acquisition.lock"
    assert release.columns == DR3.columns


def test_resolve_release_dr4_is_the_isolated_release():
    release = app.resolve_release("DR4")

    assert release.name == "DR4"
    assert release.data_dir == DataDirDR4()
    assert release.columns == DR4_COLUMNS


def DataDirDR4():
    return releases.DR4.data_dir


def test_current_release_defaults_to_dr3(monkeypatch, tmp_path):
    monkeypatch.setattr(gaia, "CACHE_DIR", tmp_path)

    release = gaia.current_release()

    assert release.name == "DR3"
    assert release.cache_dir == tmp_path
    assert release.source_table == "gaiadr3.gaia_source"


def test_acquisition_propagates_the_release(monkeypatch, tmp_path):
    seen = {}

    def fake_fetch(limit, radius_pc, full_sky):
        release = gaia.current_release()
        seen["name"] = release.name
        seen["table"] = release.source_table
        seen["cache"] = release.cache_dir
        return pd.DataFrame({"source_id": [1]})

    monkeypatch.setattr(gaia, "_fetch_nearby_stars", fake_fetch)

    gaia.fetch_nearby_stars(limit=10, radius_pc=100, full_sky=False, release=DR4)

    assert seen["name"] == "DR4"
    assert seen["table"] == "gaiadr4.gaia_source"
    assert seen["cache"] == DR4.cache_dir
    # Le contexte est restaure apres l'acquisition.
    assert gaia.current_release().name == "DR3"
