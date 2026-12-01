
import math

import pandas as pd


PC_TO_LIGHT_YEARS = 3.261563777


def safe_float(value):

    if pd.isna(value):
        return None

    value = float(value)

    if not math.isfinite(value):
        return None

    return value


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

    return {
        "index": int(index),

        "source_id": str(
            stars["source_id"].iloc[index]
        ),

        "distance_pc": distance,
        "distance_ly": distance_ly,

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

        "position_pc": {
            "x": safe_float(source["x"]),
            "y": safe_float(source["y"]),
            "z": safe_float(source["z"])
        }
    }
