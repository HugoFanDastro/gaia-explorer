import math

import pandas as pd

from src.science.astrometry_origin import describe as describe_astrometry_origin
from src.science.distance_quality import describe as describe_distance_quality


PC_TO_LIGHT_YEARS = 3.261563777

#: DR4 columns the inspector may show. A column that is absent or null is
#: reported as unavailable with ``None``: it is never replaced by zero, and the
#: key is still present so the interface can say "not published" instead of
#: hiding the field as if the measurement did not exist.
QUALITY_FIELDS = (
    ("ruwe", "ruwe"),
    ("astrometric_excess_noise", "astrometric_excess_noise"),
    ("visibility_periods_used", "visibility_periods_used"),
    ("ipd_frac_multi_peak", "ipd_frac_multi_peak"),
    ("astrometric_n_good_obs_al", "astrometric_n_good_obs_al"),
    ("astrometric_chi2_al", "astrometric_chi2_al")
)

PHOTOMETRY_FIELDS = (
    ("phot_bp_mean_mag", "phot_bp_mean_mag"),
    ("phot_rp_mean_mag", "phot_rp_mean_mag"),
    ("phot_bp_mean_flux_error", "phot_bp_mean_flux_error"),
    ("phot_rp_mean_flux_error", "phot_rp_mean_flux_error")
)

UNCERTAINTY_FIELDS = (
    ("ra_error_mas", "ra_error"),
    ("dec_error_mas", "dec_error"),
    ("pmra_error_mas_yr", "pmra_error"),
    ("pmdec_error_mas_yr", "pmdec_error"),
    ("radial_velocity_error_km_s", "radial_velocity_error")
)

CORRELATION_FIELDS = (
    "ra_dec_corr",
    "ra_parallax_corr",
    "ra_pmra_corr",
    "ra_pmdec_corr",
    "dec_parallax_corr",
    "dec_pmra_corr",
    "dec_pmdec_corr",
    "parallax_pmra_corr",
    "parallax_pmdec_corr",
    "pmra_pmdec_corr"
)


def safe_float(value):

    if pd.isna(value):
        return None

    value = float(value)

    if not math.isfinite(value):
        return None

    return value


def available_block(source, fields):
    """Published values, and the list of those that are not."""

    values = {}
    missing = []

    for key, column in fields:

        if column not in source.index:
            missing.append(column)
            values[key] = None
            continue

        value = safe_float(source[column])

        if value is None:
            missing.append(column)

        values[key] = value

    return {"values": values, "unavailable": missing}


def build_source_details(stars, index):

    if not 0 <= index < len(stars):
        raise IndexError("Index de source invalide.")

    source = stars.iloc[index]

    distance = safe_float(source["distance_pc"])

    distance_ly = (
        distance * PC_TO_LIGHT_YEARS
        if distance is not None
        else None
    )

    parallax = safe_float(source["parallax"])

    parallax_error = safe_float(
        source["parallax_error"]
    )

    parallax_snr = None

    if (
        parallax is not None
        and parallax_error is not None
        and parallax_error > 0
    ):
        parallax_snr = parallax / parallax_error

    quality = available_block(source, QUALITY_FIELDS)
    photometry = available_block(source, PHOTOMETRY_FIELDS)
    uncertainties = available_block(source, UNCERTAINTY_FIELDS)

    correlations = {}

    for column in CORRELATION_FIELDS:

        if column in source.index:
            correlations[column] = safe_float(source[column])

    epoch = None

    if "reference_epoch_year" in source.index:
        epoch = safe_float(source["reference_epoch_year"])

    # Qualification de la distance : absente pour une release qui ne publie
    # pas les indicateurs, jamais inventee.
    distance_quality = None

    if "distance_quality" in source.index:

        level = safe_float(source["distance_quality"])
        entry = describe_distance_quality(level)

        if entry is not None:

            distance_quality = {
                "level": entry["level"],
                "key": entry["key"],
                "label": entry["label"],
                "definition": entry["definition"]
            }

    # Origine astrometrique : metadonnee independante, absente d'une release
    # qui ne la publie pas. Elle nomme le module qui a produit la solution et
    # ne remplace jamais la qualification de distance.
    astrometry = None

    if "astrometry_origin" in source.index:

        entry = describe_astrometry_origin(source["astrometry_origin"])

        if entry is not None:

            astrometry = dict(entry)

            for key, column in (
                ("astrometric_params", "astrometric_params"),
                ("astrometric_sigma5d_max", "astrometric_sigma5d_max"),
                ("astrometric_gof_al", "astrometric_gof_al")
            ):

                astrometry[key] = (
                    safe_float(source[column])
                    if column in source.index else None
                )

    # Les dix correlations forment la covariance 5x5 : elles sont soit toutes
    # publiees, soit inconnues, et l'interface doit le dire.
    covariance_known = (
        bool(correlations)
        and all(value is not None for value in correlations.values())
    )

    return {
        "index": int(index),

        "source_id": str(
            stars["source_id"].iloc[index]
        ),

        "distance_pc": distance,
        "distance_ly": distance_ly,
        "distance_origin": "parallax (1000 / parallaxe, sans correction)",
        "distance_quality": distance_quality,
        "astrometry": astrometry,

        "ra_deg": safe_float(source["ra"]),
        "dec_deg": safe_float(source["dec"]),

        "parallax_mas": parallax,
        "parallax_error_mas": parallax_error,
        "parallax_snr": parallax_snr,

        "pmra_mas_yr": safe_float(source["pmra"]),
        "pmdec_mas_yr": safe_float(source["pmdec"]),

        "radial_velocity_km_s": safe_float(
            source["radial_velocity"]
        ),

        "apparent_g_mag": safe_float(
            source["phot_g_mean_mag"]
        ),

        "absolute_g_mag": safe_float(
            source["absolute_g_mag"]
        ),

        "bp_rp": safe_float(source["bp_rp"]),

        "reference_epoch_year": epoch,

        "quality": {
            "values": quality["values"],
            "unavailable": quality["unavailable"],
            "covariance_known": covariance_known,
            "correlations": correlations
        },

        "photometry": photometry,
        "uncertainties": uncertainties,

        "motion_status": int(source["motion_status"])
        if "motion_status" in source.index else None,

        "position_pc": {
            "x": safe_float(source["x"]),
            "y": safe_float(source["y"]),
            "z": safe_float(source["z"])
        }
    }
