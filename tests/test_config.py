"""Tests de la racine de stockage configurable (GAIA_DATA_DIR).

La configuration est relue par importlib.reload : les autres modules lient
leurs constantes a l'import, donc seuls les attributs du module sont verifies
apres rechargement.
"""

import importlib
import os
from pathlib import Path

import config.settings as settings

ENV_VAR = "GAIA_DATA_DIR"


def clear_override():
    os.environ.pop(ENV_VAR, None)


def reload_settings():
    return importlib.reload(settings)


def set_override(value):
    os.environ[ENV_VAR] = value


def test_default_data_dir_is_platform_specific():
    """Sans variable d'environnement, le defaut historique est conserve."""

    clear_override()

    try:
        module = reload_settings()

        if os.name == "nt":
            assert module.DATA_DIR == Path(r"C:\GAIA_Data")
        else:
            assert module.DATA_DIR == Path.home() / "GAIA_Data"

    finally:
        clear_override()
        reload_settings()


def test_environment_variable_overrides_data_dir(tmp_path):
    """GAIA_DATA_DIR remplace integralement la racine par defaut."""

    target = tmp_path / "custom_data"
    set_override(str(target))

    try:
        module = reload_settings()

        assert module.DATA_DIR == target
        assert module.DATA_DIR != module.DEFAULT_DATA_DIR

    finally:
        clear_override()
        reload_settings()


def test_derived_directories_follow_data_dir(tmp_path):
    """raw, processed et cache sont derives de la racine configuree."""

    target = tmp_path / "custom_data"
    set_override(str(target))

    try:
        module = reload_settings()

        assert module.RAW_DIR == target / "raw"
        assert module.PROCESSED_DIR == target / "processed"
        assert module.CACHE_DIR == target / "cache"

    finally:
        clear_override()
        reload_settings()


def test_import_creates_data_directories(tmp_path):
    """L'import cree les trois sous-dossiers : effet de bord documente."""

    target = tmp_path / "created_on_import"
    set_override(str(target))

    try:
        module = reload_settings()

        for directory in (
            module.RAW_DIR,
            module.PROCESSED_DIR,
            module.CACHE_DIR,
        ):
            assert directory.is_dir()
            assert directory.is_relative_to(target)

    finally:
        clear_override()
        reload_settings()


def test_blank_environment_variable_falls_back_to_default():
    """Une valeur vide ou blanche est traitee comme absente."""

    for value in ("", "   ", "\t"):

        set_override(value)

        try:
            module = reload_settings()

            assert module.DATA_DIR == module.DEFAULT_DATA_DIR

        finally:
            clear_override()

    reload_settings()


def test_override_does_not_mutate_default_constant(tmp_path):
    """Le defaut reste disponible pour l'affichage et la documentation."""

    set_override(str(tmp_path / "other"))

    try:
        module = reload_settings()

        if os.name == "nt":
            assert module.DEFAULT_DATA_DIR == Path(r"C:\GAIA_Data")
        else:
            assert module.DEFAULT_DATA_DIR == Path.home() / "GAIA_Data"

    finally:
        clear_override()
        reload_settings()


def test_environment_variable_name_is_documented():
    """Le nom de la variable est expose par le module, pas code en dur ailleurs."""

    assert settings.DATA_DIR_ENV_VAR == "GAIA_DATA_DIR"
