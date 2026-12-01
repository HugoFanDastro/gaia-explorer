import numpy as np
import pandas as pd


class ScientificValidationError(RuntimeError):
    pass


def validate_region(stars, pixel, level, radius_pc):

    required = [
        "source_id",
        "ra",
        "dec",
        "parallax",
        "parallax_error",
        "pmra",
        "pmdec",
        "radial_velocity",
        "phot_g_mean_mag",
        "bp_rp"
    ]

    if not stars.columns.is_unique:
        raise ScientificValidationError(
            "Colonnes dupliquees"
        )

    missing = set(required) - set(stars.columns)
    unexpected = set(stars.columns) - set(required)

    if missing:
        raise ScientificValidationError(
            f"Colonnes manquantes : {missing}"
        )

    if unexpected:
        raise ScientificValidationError(
            f"Colonnes inattendues : {unexpected}"
        )

    ids = stars["source_id"]

    if not pd.api.types.is_integer_dtype(ids.dtype):
        raise ScientificValidationError(
            "source_id doit conserver un type entier"
        )

    for column in required:

        if column == "source_id":
            continue

        dtype = stars[column].dtype

        if not (
                pd.api.types.is_float_dtype(dtype)
                or pd.api.types.is_integer_dtype(dtype)
        ):
            raise ScientificValidationError(
                f"Type scientifique invalide : "
                f"{column} ({dtype})"
            )

    if stars.empty:
        return

    errors = {}

    def check(name, invalid):

        count = int(invalid.sum())

        if count:
            errors[name] = count

    check("Identifiants manquants", ids.isna())

    check("Identifiants dupliques", ids.duplicated())

    factor = 2 ** (59 - 2 * level)

    lower_id = pixel * factor
    upper_id = (pixel + 1) * factor

    check(
        "Identifiants hors region",
        (ids < lower_id) | (ids >= upper_id)
    )

    ra = stars["ra"].to_numpy(dtype=float)
    dec = stars["dec"].to_numpy(dtype=float)

    parallax = stars["parallax"].to_numpy(dtype=float)

    uncertainty = stars[
        "parallax_error"
    ].to_numpy(dtype=float)

    check(
        "Ascension droite invalide",
        ~np.isfinite(ra) | (ra < 0) | (ra >= 360)
    )

    check(
        "Declinaison invalide",
        ~np.isfinite(dec) | (dec < -90) | (dec > 90)
    )

    check(
        "Parallaxe invalide",
        ~np.isfinite(parallax) | (parallax <= 0)
    )

    check(
        "Erreur de parallaxe invalide",
        ~np.isfinite(uncertainty) | (uncertainty <= 0)
    )

    minimum_parallax = 1000 / radius_pc

    check(
        "Parallaxe hors selection",
        parallax < minimum_parallax - 1e-8
    )

    with np.errstate(divide="ignore", invalid="ignore"):

        snr = parallax / uncertainty

    check(
        "Rapport signal bruit insuffisant",
        snr < 10 - 1e-5
    )

    optional = [
        "pmra",
        "pmdec",
        "radial_velocity",
        "phot_g_mean_mag",
        "bp_rp"
    ]

    for column in optional:

        values = stars[column].to_numpy(dtype=float)

        check(
            f"Valeurs infinies : {column}",
            np.isinf(values)
        )

    if errors:

        details = "; ".join(
            f"{name} : {count}"
            for name, count in errors.items()
        )

        raise ScientificValidationError(
            f"Niveau {level}, pixel {pixel} | {details}"
        )
