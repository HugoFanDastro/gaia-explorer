
import numpy as np


from config.settings import GAIA_REFERENCE_EPOCH

REFERENCE_EPOCH = GAIA_REFERENCE_EPOCH
AU_KM = 149597870.7

YEAR_SECONDS = 365.25 * 86400

PC_KM = (648000 / np.pi) * AU_KM

KM_S_TO_PC_YEAR = YEAR_SECONDS / PC_KM

TANGENTIAL_FACTOR = AU_KM / YEAR_SECONDS

MAX_SIMULATION_YEARS = 100_000

MOTION_UNAVAILABLE = 0

MOTION_PARTIAL = 1

MOTION_COMPLETE = 2


def compute_kinematics(stars):

    stars = stars.copy()

    ra = np.radians(
        stars["ra"].to_numpy(dtype=float)
    )

    dec = np.radians(
        stars["dec"].to_numpy(dtype=float)
    )

    parallax = stars["parallax"].to_numpy(
        dtype=float
    )

    pmra = stars["pmra"].to_numpy(
        dtype=float
    )

    pmdec = stars["pmdec"].to_numpy(
        dtype=float
    )

    rv = stars["radial_velocity"].to_numpy(
        dtype=float
    )

    valid_position = (
        np.isfinite(ra)
        & np.isfinite(dec)
        & np.isfinite(parallax)
        & (parallax > 0)
    )

    valid_pm = (
        valid_position
        & np.isfinite(pmra)
        & np.isfinite(pmdec)
    )

    valid_rv = np.isfinite(rv)

    complete = valid_pm & valid_rv

    partial = valid_pm & ~valid_rv

    status = np.zeros(
        len(stars),
        dtype=np.uint8
    )

    status[partial] = MOTION_PARTIAL

    status[complete] = MOTION_COMPLETE

    velocities = np.full(
        (len(stars), 3),
        np.nan,
        dtype=np.float64
    )

    idx = np.flatnonzero(valid_pm)

    if len(idx) > 0:

        a = ra[idx]

        d = dec[idx]

        p = parallax[idx]

        radial = np.column_stack([
            np.cos(d) * np.cos(a),
            np.cos(d) * np.sin(a),
            np.sin(d)
        ])

        tangent_ra = np.column_stack([
            -np.sin(a),
            np.cos(a),
            np.zeros(len(idx))
        ])

        tangent_dec = np.column_stack([
            -np.sin(d) * np.cos(a),
            -np.sin(d) * np.sin(a),
            np.cos(d)
        ])

        v_ra = (
            TANGENTIAL_FACTOR
            * pmra[idx] / p
        )

        v_dec = (
            TANGENTIAL_FACTOR
            * pmdec[idx] / p
        )

        # Pour les trajectoires partielles,
        # RV = 0 constitue une hypothese
        # explicite, et non une mesure.

        v_radial = np.where(
            valid_rv[idx],
            rv[idx],
            0.0
        )

        velocities[idx] = (
            radial * v_radial[:, None]
            + tangent_ra * v_ra[:, None]
            + tangent_dec * v_dec[:, None]
        )

    stars["motion_status"] = status

    stars["vx_km_s"] = velocities[:, 0]

    stars["vy_km_s"] = velocities[:, 1]

    stars["vz_km_s"] = velocities[:, 2]

    stars["vx_pc_year"] = (
        velocities[:, 0] * KM_S_TO_PC_YEAR
    )

    stars["vy_pc_year"] = (
        velocities[:, 1] * KM_S_TO_PC_YEAR
    )

    stars["vz_pc_year"] = (
        velocities[:, 2] * KM_S_TO_PC_YEAR
    )

    stars["speed_km_s"] = np.linalg.norm(
        velocities,
        axis=1
    )

    return stars


def propagate_positions(
    stars,
    delta_years,
    include_partial=False
):

    delta_years = float(delta_years)

    if (
        not np.isfinite(delta_years)
        or abs(delta_years)
        > MAX_SIMULATION_YEARS
    ):

        raise ValueError(
            "Epoque hors des limites "
            "de la simulation."
        )

    positions = stars[
        ["x", "y", "z"]
    ].to_numpy(
        dtype=np.float64,
        copy=True
    )

    velocities = stars[
        [
            "vx_pc_year",
            "vy_pc_year",
            "vz_pc_year"
        ]
    ].to_numpy(dtype=np.float64)

    status = stars[
        "motion_status"
    ].to_numpy()

    active = status == MOTION_COMPLETE

    if include_partial:

        active |= status == MOTION_PARTIAL

    active &= np.isfinite(
        velocities
    ).all(axis=1)

    positions[active] += (
        velocities[active] * delta_years
    )

    return positions


def compute_closest_approach(
    position_pc,
    velocity_pc_year
):

    r = np.asarray(
        position_pc,
        dtype=np.float64
    )

    v = np.asarray(
        velocity_pc_year,
        dtype=np.float64
    )

    if r.shape != (3,) or v.shape != (3,):

        raise ValueError(
            "Vecteurs tridimensionnels requis."
        )

    if (
        not np.isfinite(r).all()
        or not np.isfinite(v).all()
    ):

        raise ValueError(
            "Vecteurs non finis."
        )

    speed_squared = np.dot(v, v)

    if speed_squared == 0:

        return None

    delta_years = (
        -np.dot(r, v) / speed_squared
    )

    closest_position = (
        r + delta_years * v
    )

    closest_distance = np.linalg.norm(
        closest_position
    )

    return {

        "delta_years": float(delta_years),

        "epoch": float(
            REFERENCE_EPOCH + delta_years
        ),

        "distance_pc": float(
            closest_distance
        ),

        "current_distance_pc": float(
            np.linalg.norm(r)
        ),

        "within_simulation_range": bool(
            abs(delta_years)
            <= MAX_SIMULATION_YEARS
        )

    }
