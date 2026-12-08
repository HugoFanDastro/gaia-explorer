"""Lecture du catalogue DR4 et grandeurs derivees.

Aucune colonne n'est inventee : les distances sont ``1000 / parallax`` avec la
parallaxe en mas, sans correction de Lutz-Kelker, et la magnitude absolue est
``G - 5 log10(d/10)``. Ces deux formules sont des conventions documentees, pas
des mesures : la distance est un proxy dont l'incertitude relative vaut celle de
la parallaxe, et elle n'est pas definie pour une parallaxe non finie ou nulle.

L'appartenance a une region HEALPix est deduite de l'identifiant :
``source_id >> (59 - 2 * level)``, encoding verifie dans ``docs/dr4.md``.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from astropy.coordinates import SkyCoord
import astropy.units as u

from config.releases import DR4_COLUMNS
from src.validation import CATALOGUE_PATH

INITIAL_LEVEL = 2

# Colonnes utiles aux analyses, pour ne pas charger 37 colonnes inutilement.
ANALYSIS_COLUMNS = (
    "source_id",
    "ra",
    "dec",
    "parallax",
    "parallax_error",
    "pmra",
    "pmdec",
    "phot_g_mean_mag",
    "bp_rp",
    "phot_bp_mean_mag",
    "phot_rp_mean_mag",
    "ruwe",
    "astrometric_excess_noise",
    "visibility_periods_used",
    "astrometric_n_good_obs_al",
    "astrometric_chi2_al",
    "ipd_frac_multi_peak",
    "parallax_over_error",
    "ra_error",
    "dec_error",
    "pmra_error",
    "pmdec_error",
    "radial_velocity",
    "radial_velocity_error",
    "ra_dec_corr",
    "ra_parallax_corr",
    "ra_pmra_corr",
    "ra_pmdec_corr",
    "dec_parallax_corr",
    "dec_pmra_corr",
    "dec_pmdec_corr",
    "parallax_pmra_corr",
    "parallax_pmdec_corr",
    "pmra_pmdec_corr",
    "ref_epoch"
)


def region_of(source_id, level=INITIAL_LEVEL):
    """Region HEALPix initiale d'un identifiant (niveau 2 par defaut)."""

    ids = np.asarray(source_id, dtype=np.int64)

    return ids >> (59 - 2 * level)


def load_catalogue(path=None, columns=None) -> pd.DataFrame:
    """Charge le catalogue brut sans le modifier."""

    path = path or CATALOGUE_PATH
    frame = pd.read_parquet(path, columns=list(columns or ANALYSIS_COLUMNS))

    return frame


def add_derived(frame: pd.DataFrame) -> pd.DataFrame:
    """Ajoute region, coordonnees galactiques, distance et magnitude absolue."""

    frame = frame.copy()

    parallax = frame["parallax"].to_numpy(dtype=float)

    frame["region"] = region_of(frame["source_id"].to_numpy(dtype=np.int64))

    with np.errstate(divide="ignore", invalid="ignore"):

        distance = np.where(parallax > 0, 1000.0 / parallax, np.nan)

    frame["distance_pc"] = distance

    g_mag = frame["phot_g_mean_mag"].to_numpy(dtype=float)

    with np.errstate(divide="ignore", invalid="ignore"):

        absolute = np.where(
            distance > 0,
            g_mag - 5.0 * np.log10(distance / 10.0),
            np.nan
        )

    frame["absolute_g"] = absolute

    coordinates = SkyCoord(
        frame["ra"].to_numpy(dtype=float) * u.deg,
        frame["dec"].to_numpy(dtype=float) * u.deg,
        frame="icrs"
    ).galactic

    frame["l_deg"] = coordinates.l.deg
    frame["b_deg"] = coordinates.b.deg

    return frame


def region_summary(frame: pd.DataFrame) -> pd.DataFrame:
    """Statistiques par region initiale, triees par effectif."""

    grouped = frame.groupby("region")

    summary = pd.DataFrame(
        {
            "rows": grouped.size(),
            "ra_median": grouped["ra"].median(),
            "dec_median": grouped["dec"].median(),
            "l_median": grouped["l_deg"].median(),
            "b_median": grouped["b_deg"].median(),
            "parallax_median": grouped["parallax"].median(),
            "distance_median": grouped["distance_pc"].median(),
            "g_median": grouped["phot_g_mean_mag"].median(),
            "bp_rp_median": grouped["bp_rp"].median(),
            "ruwe_median": grouped["ruwe"].median(),
            "ruwe_null_fraction": grouped["ruwe"].apply(
                lambda values: float(values.isna().mean())
            ),
            "density_deg2": grouped.size() / (
                41252.961 / (12 * 4 ** INITIAL_LEVEL)
            )
        }
    )

    return summary.sort_values("rows", ascending=False)


def missing_value_report(frame: pd.DataFrame) -> dict:
    """Part de valeurs manquantes par colonne, sans les interpreter."""

    return {
        column: {
            "missing": int(frame[column].isna().sum()),
            "fraction": round(float(frame[column].isna().mean()), 6)
        }
        for column in frame.columns
    }


def column_dtypes() -> dict:
    import pyarrow.parquet as pq

    schema = pq.ParquetFile(CATALOGUE_PATH).schema_arrow

    return {name: str(schema.field(name).type) for name in DR4_COLUMNS}
