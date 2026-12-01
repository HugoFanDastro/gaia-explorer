
import numpy as np


def compute_photometry(stars):

    stars = stars.copy()

    magnitude = stars["phot_g_mean_mag"].to_numpy(
        dtype=np.float64
    )

    distance = stars["distance_pc"].to_numpy(
        dtype=np.float64
    )

    valid = (
        np.isfinite(magnitude)
        & np.isfinite(distance)
        & (distance > 0)
    )

    absolute_magnitude = np.full(
        len(stars),
        np.nan,
        dtype=np.float64
    )

    absolute_magnitude[valid] = (
        magnitude[valid]
        - 5 * np.log10(distance[valid] / 10)
    )

    stars["absolute_g_mag"] = absolute_magnitude

    return stars


def compute_stellar_colors(bp_rp):

    bp_rp = np.asarray(bp_rp, dtype=np.float64)

    reference_bp_rp = np.array([
        -0.5, 0.0, 0.5, 0.82, 1.5, 2.5, 4.0
    ])

    reference_colors = np.array([
        [145, 181, 255],
        [190, 211, 255],
        [240, 244, 255],
        [255, 244, 218],
        [255, 210, 143],
        [255, 163, 107],
        [230, 109, 72]
    ])

    colors = np.full(
        (len(bp_rp), 3),
        150,
        dtype=np.uint8
    )

    valid = np.isfinite(bp_rp)

    for channel in range(3):

        colors[valid, channel] = np.rint(
            np.interp(
                bp_rp[valid],
                reference_bp_rp,
                reference_colors[:, channel]
            )
        ).astype(np.uint8)

    return colors
