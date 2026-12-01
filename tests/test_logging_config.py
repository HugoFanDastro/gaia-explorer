"""Tests de la journalisation fichier alignee sur GAIA_DATA_DIR.

Aucun test n'ecrit dans C:\\GAIA_Data : seuls des dossiers temporaires sont
utilises, sauf la verification du chemin par defaut, qui ne cree rien.
"""

import importlib
import json
import logging
import logging.handlers
import os
from pathlib import Path

import config.logging_config as logging_config
import config.settings as settings

ENV_VAR = "GAIA_DATA_DIR"

TEST_LOGGERS = ["gaia.test.server"]


def reload_with(monkeypatch, value):

    if value is None:
        monkeypatch.delenv(ENV_VAR, raising=False)
    else:
        monkeypatch.setenv(ENV_VAR, value)

    importlib.reload(settings)
    importlib.reload(logging_config)


def cleanup():

    os.environ.pop(ENV_VAR, None)

    importlib.reload(settings)
    importlib.reload(logging_config)

    for name in TEST_LOGGERS:

        logger = logging.getLogger(name)

        for handler in list(logger.handlers):

            logger.removeHandler(handler)
            handler.close()


def test_default_log_file_stays_historical(monkeypatch):
    """Sans variable d'environnement, le chemin est celui d'avant G06."""

    try:
        reload_with(monkeypatch, None)

        if os.name == "nt":
            assert logging_config.LOG_DIR == Path(r"C:\GAIA_Data\logs")
        else:
            assert logging_config.LOG_DIR == Path.home() / "GAIA_Data" / "logs"

        assert logging_config.LOG_FILE == logging_config.LOG_DIR / "uvicorn.log"

    finally:
        cleanup()


def test_log_dir_follows_data_dir(monkeypatch, tmp_path):
    """Le journal suit GAIA_DATA_DIR, il ne reste pas code en dur."""

    target = tmp_path / "custom_data"

    try:
        reload_with(monkeypatch, str(target))

        assert logging_config.LOG_DIR == target / "logs"
        assert logging_config.LOG_FILE == target / "logs" / "uvicorn.log"

    finally:
        cleanup()


def test_built_config_points_to_resolved_file(tmp_path):
    """La configuration construite contient un chemin resolu, pas un litteral."""

    log_file = tmp_path / "logs" / "custom.log"

    config = logging_config.build_uvicorn_logging_config(log_file)

    assert config["handlers"]["server"]["filename"] == log_file.as_posix()
    assert config["handlers"]["server"]["class"] == (
        "logging.handlers.RotatingFileHandler"
    )
    assert config["loggers"]["uvicorn"]["handlers"] == ["server"]


def test_write_logging_config_is_valid_json(tmp_path):
    """Le fichier materialise est relisible et autonome."""

    path = logging_config.write_uvicorn_logging_config(
        tmp_path / "generated" / "logging.json"
    )

    content = json.loads(path.read_text(encoding="utf-8"))

    assert content["version"] == 1
    assert content["root"]["handlers"] == ["server"]
    assert isinstance(content["handlers"]["server"]["filename"], str)


def test_configure_creates_parent_and_single_handler(tmp_path):
    """Un premier appel cree le dossier et attache exactement un handler."""

    log_file = tmp_path / "logs" / "uvicorn.log"

    try:
        used = logging_config.configure_uvicorn_file_logging(
            log_file,
            logger_names=TEST_LOGGERS
        )

        assert used == log_file.resolve()
        assert log_file.parent.is_dir()

        handlers = logging.getLogger(TEST_LOGGERS[0]).handlers

        assert len(handlers) == 1
        assert isinstance(handlers[0], logging.handlers.RotatingFileHandler)
        assert Path(handlers[0].baseFilename).resolve() == used

    finally:
        cleanup()


def test_configure_is_idempotent(tmp_path):
    """Deux appels ne creent pas deux handlers pour le meme fichier."""

    log_file = tmp_path / "logs" / "uvicorn.log"

    try:
        logging_config.configure_uvicorn_file_logging(
            log_file,
            logger_names=TEST_LOGGERS
        )

        logging_config.configure_uvicorn_file_logging(
            log_file,
            logger_names=TEST_LOGGERS
        )

        handlers = logging.getLogger(TEST_LOGGERS[0]).handlers

        assert len(handlers) == 1

    finally:
        cleanup()


def test_configure_replaces_foreign_handler(tmp_path):
    """Un handler herite pointant vers un autre dossier est remplace.

    C'est le cas historique : le JSON versionne visait C:\\GAIA_Data alors que
    GAIA_DATA_DIR designait un autre dossier.
    """

    foreign = tmp_path / "foreign" / "uvicorn.log"
    foreign.parent.mkdir(parents=True)

    target = tmp_path / "custom_data" / "logs" / "uvicorn.log"

    logger = logging.getLogger(TEST_LOGGERS[0])

    try:
        logger.handlers.clear()

        logger.addHandler(
            logging.handlers.RotatingFileHandler(
                foreign,
                maxBytes=1024,
                backupCount=1,
                encoding="utf-8"
            )
        )

        used = logging_config.configure_uvicorn_file_logging(
            target,
            logger_names=TEST_LOGGERS
        )

        handlers = logger.handlers

        assert len(handlers) == 1
        assert Path(handlers[0].baseFilename).resolve() == used
        assert Path(handlers[0].baseFilename).resolve() != foreign.resolve()

    finally:
        cleanup()


def test_records_are_written_to_configured_file(tmp_path):
    """Un enregistrement emis apres configuration atterrit dans le fichier."""

    log_file = tmp_path / "logs" / "uvicorn.log"

    logger = logging.getLogger(TEST_LOGGERS[0])

    try:
        logger.handlers.clear()
        logger.setLevel(logging.INFO)
        logger.propagate = False

        logging_config.configure_uvicorn_file_logging(
            log_file,
            logger_names=TEST_LOGGERS
        )

        logger.info("marqueur de test")

        for handler in logger.handlers:
            handler.flush()

        assert "marqueur de test" in log_file.read_text(encoding="utf-8")

    finally:
        logger.propagate = True
        cleanup()


def test_versioned_template_has_no_absolute_path():
    """Garde-fou : aucun chemin machine ne doit revenir dans le gabarit.

    Le fichier versionne ne doit contenir que la sortie console ; le chemin
    absolu de C:\\GAIA_Data a ete retire en G06.
    """

    template = Path(
        logging_config.__file__
    ).with_name("uvicorn_logging.json")

    text = template.read_text(encoding="utf-8")

    assert "C:/" not in text
    assert "C:\\" not in text
    assert "GAIA_Data" not in text

    content = json.loads(text)

    assert "server" not in content["handlers"]
    assert content["handlers"]["console"]["class"] == "logging.StreamHandler"
