import numpy as np


def compute_coordinates(stars):

    stars = stars.copy()

    valid = (
        np.isfinite(stars["parallax"])
        & (stars["parallax"] > 0)
        & np.isfinite(stars["ra"])
        & np.isfinite(stars["dec"])
    )

    stars = stars.loc[valid].copy()

    stars["distance_pc"] = 1000 / stars["parallax"]

    ra = np.radians(stars["ra"])
    dec = np.radians(stars["dec"])
    d = stars["distance_pc"]

    stars["x"] = d * np.cos(dec) * np.cos(ra)
    stars["y"] = d * np.cos(dec) * np.sin(ra)
    stars["z"] = d * np.sin(dec)

    return stars
