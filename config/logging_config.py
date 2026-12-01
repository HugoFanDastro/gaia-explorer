"""Journalisation fichier du serveur, alignee sur le dossier de donnees.

Historique : `config/uvicorn_logging.json` contenait un chemin absolu
(`C:/GAIA_Data/logs/uvicorn.log`). Ce chemin ne suivait pas `GAIA_DATA_DIR` :
un utilisateur qui deplacait ses donnees continuait d'ecrire ses journaux dans
`C:\\GAIA_Data`, ou echouait si le dossier n'existait pas.

Le fichier JSON ne decrit plus que la sortie console, afin qu'aucun chemin
machine ne soit versionne. Ce module est la source unique de verite pour le
journal fichier :

    <DATA_DIR>/logs/uvicorn.log

soit l'emplacement historique lorsque `GAIA_DATA_DIR` n'est pas defini, donc
aucun changement de comportement par defaut sous Windows.

`src/api/server.py` applique cette configuration au demarrage. Le module peut
aussi materialiser un JSON equivalent, pour un demarrage manuel avec
`--log-config` :

    python -m config.logging_config
"""

import json
import logging
import logging.handlers
from pathlib import Path

from config.settings import DATA_DIR

LOG_DIR = DATA_DIR / "logs"

LOG_FILE = LOG_DIR / "uvicorn.log"

LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"

LOG_MAX_BYTES = 5 * 1024 * 1024

LOG_BACKUP_COUNT = 3

LOG_ENCODING = "utf-8"

# Loggers qui recoivent directement le handler fichier.
#
# `uvicorn.error` et `uvicorn.access` heritent de `uvicorn` par propagation :
# les configurer separement ecrirait chaque ligne deux fois dans le fichier.
# La racine recoit les messages applicatifs ; `uvicorn` a propagate=False,
# donc aucun enregistrement n'est ecrit deux fois.
SERVER_LOGGER_NAMES = ("uvicorn", "")

# Loggers dont un handler fichier etranger doit etre retire : couvre aussi les
# enfants, au cas ou un ancien gabarit les aurait equipes directement.
MANAGED_LOGGER_NAMES = ("uvicorn", "uvicorn.error", "uvicorn.access", "")


def build_uvicorn_logging_config(log_file=None):

    """Configuration dictConfig equivalente au gabarit historique.

    Le chemin du journal est resolu ici, jamais lu depuis un fichier
    versionne.
    """

    target = Path(log_file) if log_file is not None else LOG_FILE

    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "standard": {
                "format": LOG_FORMAT
            }
        },
        "handlers": {
            "server": {
                "class": "logging.handlers.RotatingFileHandler",
                "formatter": "standard",
                "filename": target.as_posix(),
                "maxBytes": LOG_MAX_BYTES,
                "backupCount": LOG_BACKUP_COUNT,
                "encoding": LOG_ENCODING
            }
        },
        "loggers": {
            "uvicorn": {
                "handlers": ["server"],
                "level": "INFO",
                "propagate": False
            },
            "uvicorn.error": {
                "level": "INFO",
                "propagate": True
            },
            "uvicorn.access": {
                "level": "INFO",
                "propagate": True
            }
        },
        "root": {
            "handlers": ["server"],
            "level": "INFO"
        }
    }


def write_uvicorn_logging_config(path=None, log_file=None):

    """Ecrit une configuration resolue, pour `uvicorn --log-config`.

    Retourne le chemin du fichier ecrit.
    """

    target_path = (
        Path(path) if path is not None else LOG_DIR / "uvicorn_logging.json"
    )

    target_path.parent.mkdir(parents=True, exist_ok=True)

    config = build_uvicorn_logging_config(log_file)

    target_path.write_text(
        json.dumps(config, indent=2) + "\n",
        encoding="utf-8"
    )

    return target_path


def _is_target_handler(handler, target):

    if not isinstance(handler, logging.handlers.RotatingFileHandler):
        return False

    try:
        current = Path(handler.baseFilename)
    except AttributeError:
        return False

    return current.resolve() == target


def configure_uvicorn_file_logging(log_file=None, logger_names=None):

    """Aligne le journal fichier du serveur sur le dossier de donnees.

    - idempotent : un second appel ne duplique rien ;
    - un handler fichier pointant ailleurs (ancien chemin absolu) est retire,
      afin que les journaux suivent `GAIA_DATA_DIR` ;
    - les handlers console ne sont pas touches.

    Retourne le chemin du journal effectivement utilise.
    """

    target = Path(log_file) if log_file is not None else LOG_FILE

    target = target.resolve()

    target.parent.mkdir(parents=True, exist_ok=True)

    attach = (
        SERVER_LOGGER_NAMES if logger_names is None else tuple(logger_names)
    )

    managed = (
        MANAGED_LOGGER_NAMES if logger_names is None else tuple(logger_names)
    )

    # 1. Retirer tout handler fichier qui ne vise pas la cible.
    for name in managed:

        logger = logging.getLogger(name)

        for handler in list(logger.handlers):

            if not isinstance(
                handler, logging.handlers.RotatingFileHandler
            ):
                continue

            if _is_target_handler(handler, target):
                continue

            logger.removeHandler(handler)

            handler.close()

    # 2. Attacher le handler fichier la ou il manque.
    for name in attach:

        logger = logging.getLogger(name)

        if any(
            _is_target_handler(handler, target)
            for handler in logger.handlers
        ):
            continue

        handler = logging.handlers.RotatingFileHandler(
            target,
            maxBytes=LOG_MAX_BYTES,
            backupCount=LOG_BACKUP_COUNT,
            encoding=LOG_ENCODING
        )

        handler.setFormatter(logging.Formatter(LOG_FORMAT))

        logger.addHandler(handler)

    return target


def main():

    path = write_uvicorn_logging_config()

    print(f"Configuration des journaux ecrite : {path}")

    print(f"Journal du serveur : {LOG_FILE}")


if __name__ == "__main__":
    main()
