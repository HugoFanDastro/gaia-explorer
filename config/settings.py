import os
from pathlib import Path

# Racine du stockage local.
#
# Les donnees sont volontairement conservees hors de l'arborescence du code :
# les catalogues et les caches sont volumineux et ne doivent jamais etre
# versionnes.
#
# La racine peut etre remplacee par la variable d'environnement
# GAIA_DATA_DIR. En son absence, l'emplacement Windows historique est
# conserve a l'identique.
DATA_DIR_ENV_VAR = "GAIA_DATA_DIR"

if os.name == "nt":
    DEFAULT_DATA_DIR = Path(r"C:\GAIA_Data")
else:
    DEFAULT_DATA_DIR = Path.home() / "GAIA_Data"

_configured_data_dir = os.environ.get(DATA_DIR_ENV_VAR, "").strip()

DATA_DIR = (
    Path(_configured_data_dir).expanduser()
    if _configured_data_dir
    else DEFAULT_DATA_DIR
)

RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
CACHE_DIR = DATA_DIR / "cache"

# Budget maximal de stockage : 20 Gio
MAX_STORAGE_BYTES = 20 * 1024 ** 3

# Configuration scientifique du catalogue
GAIA_RELEASE = "DR3"

if GAIA_RELEASE != "DR3":
    raise RuntimeError(
        f"Version Gaia non validee : {GAIA_RELEASE}"
    )

GAIA_REFERENCE_EPOCH = 2016.0

GAIA_CATALOGUE_PREFIX = "gaia_dr3"

GAIA_SOURCE_TABLE = "gaiadr3.gaia_source"

GAIA_TAP_URL = "https://gaia.ari.uni-heidelberg.de/tap"

# Creation des dossiers si necessaire
for directory in [RAW_DIR, PROCESSED_DIR, CACHE_DIR]:
    directory.mkdir(parents=True, exist_ok=True)

# Configuration des téléchargements
REQUEST_TIMEOUT = 60
MAX_RETRIES = 3
RETRY_DELAY = 5

# Budget maximal de tentatives HTTP par acquisition.
# Mesure DR4 : 52 tentatives pour 18 regions initiales (2.9 par region), mais
# une subdivision jusqu'au niveau 5 coute 1 + 4 + 16 + 64 tentatives pour une
# seule region. 5000 pouvait interrompre un passage ciel entier en fin de
# course ; 20000 laisse la marge necessaire.
MAX_ACQUISITION_REQUESTS = 20000

# Protection contre les reponses HTTP volumineuses
MAX_RESPONSE_BYTES = 32 * 1024 ** 2
HTTP_CHUNK_BYTES = 64 * 1024

# Découpage HEALPix
HEALPIX_LEVEL = 2
MAX_TIMEOUT_SPLITS = 2
MAX_HEALPIX_LEVEL = 8

# Nombre de régions pour les tests
TEST_PIXELS = 21

# Espace disque libre minimal : 10 Gio
MIN_FREE_BYTES = 10 * 1024 ** 3

MAX_CONSECUTIVE_FAILURES = 5
CIRCUIT_COOLDOWN = 120
