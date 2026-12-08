"""Validation scientifique du catalogue Gaia DR4 (mission DR4-02).

Modules :

- ``catalogue`` : lecture et grandeurs derivees (distance, magnitude absolue,
  coordonnees galactiques, region HEALPix initiale) ;
- ``tap_query`` : requetes TAP tracees (ADQL exact, duree, octets, statut) ;
- ``completeness`` : recensement independent et couverture verifiee ;
- ``covariance`` : matrices 5x5, symetrie, semi-definie positivite, defauts ;
- ``quality`` : profils brut, standard, strict, personnalise et leurs effets ;
- ``regions`` : surdensites, distributions, cartes, HR, cinematique ;
- ``references`` : comparaison a Hipparcos (catalogue independant de Gaia) ;
- ``report`` : tableaux et graphiques SVG reproductibles.

Tout ce qui est produit reste hors du depot, sous
``<DATA_DIR>/validations/dr4_02``. Aucune source du catalogue brut n'est
modifiee ni supprimee : les profils sont des masques.
"""

from pathlib import Path

from config.settings import DATA_DIR, GAIA_TAP_URL

VALIDATION_ROOT = Path(DATA_DIR) / "validations" / "dr4_02"
RESULTS_ROOT = VALIDATION_ROOT / "results"
QUERY_ROOT = VALIDATION_ROOT / "queries"
PROFILE_ROOT = VALIDATION_ROOT / "profiles"
REPORT_ROOT = VALIDATION_ROOT / "reports"
WORK_ROOT = VALIDATION_ROOT / "work"

TAP_URL = GAIA_TAP_URL

CATALOGUE_PATH = (
    Path(DATA_DIR) / "DR4" / "raw" / "gaia_dr4_full_sky_100pc.parquet"
)

MANIFEST_PATH = (
    Path(DATA_DIR) / "manifests" / "dr4" / "latest.json"
)

# Regiones initiales (niveau 2) designees prioritaires par la mission.
PRIORITY_REGIONS = (112, 162, 113, 163, 114, 56, 165, 161, 168, 50)


def ensure_directories():
    for directory in (
        VALIDATION_ROOT,
        RESULTS_ROOT,
        QUERY_ROOT,
        PROFILE_ROOT,
        REPORT_ROOT,
        WORK_ROOT
    ):
        directory.mkdir(parents=True, exist_ok=True)
