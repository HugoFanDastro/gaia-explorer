
import numpy as np
import pandas as pd
from config.settings import GAIA_REFERENCE_EPOCH
from src.science.kinematics import MAX_SIMULATION_YEARS

PC_KM = 149597870.7 * 648000 / np.pi
YEAR_SECONDS = 365.25 * 86400
PC_TO_LY = 3.261563777


def rank_encounters(
    source_ids,
    positions,
    velocities,
    motion_status,
    max_years=MAX_SIMULATION_YEARS,
    direction="all",
    limit=100,
):
    """
    Classe les rapprochements stellaires avec le Soleil.

    Positions : pc
    Vitesses : pc/an julien
    Epoques : annees relatives a l'epoque du catalogue.

    Seules les cinematiques completes sont utilisees.
    """

    source_ids = np.asarray(source_ids)
    positions = np.asarray(positions, dtype=np.float64)
    velocities = np.asarray(velocities, dtype=np.float64)
    motion_status = np.asarray(motion_status)

    n = len(source_ids)

    if source_ids.shape != (n,):
        raise ValueError("Identifiants invalides")

    if positions.shape != (n, 3):
        raise ValueError("Positions invalides")

    if velocities.shape != (n, 3):
        raise ValueError("Vitesses invalides")

    if motion_status.shape != (n,):
        raise ValueError("Statuts invalides")

    if direction not in ("all", "past", "future"):
        raise ValueError("Direction invalide")

    if not np.isfinite(max_years) or max_years <= 0:
        raise ValueError("Horizon temporel invalide")

    if not isinstance(limit, (int, np.integer)) or limit <= 0:
        raise ValueError("Limite invalide")

    speed_squared = np.einsum(
        "ij,ij->i", velocities, velocities
    )

    valid = (
        (motion_status == 2)
        & np.isfinite(positions).all(axis=1)
        & np.isfinite(velocities).all(axis=1)
        & np.isfinite(speed_squared)
        & (speed_squared > 0)
    )

    indices = np.flatnonzero(valid)

    r = positions[indices]
    v = velocities[indices]

    closest_time = (
        -np.einsum("ij,ij->i", r, v)
        / speed_squared[indices]
    )

    closest_position = (
        r + closest_time[:, None] * v
    )

    closest_distance = np.linalg.norm(
        closest_position, axis=1
    )

    current_distance = np.linalg.norm(r, axis=1)

    speed_km_s = (
        np.sqrt(speed_squared[indices])
        * PC_KM / YEAR_SECONDS
    )

    result = pd.DataFrame({
        "index": indices,
        "source_id": [
            str(int(value))
            for value in source_ids[indices]
        ],
        "current_distance_pc": current_distance,
        "closest_time_years": closest_time,
        "closest_epoch": GAIA_REFERENCE_EPOCH + closest_time,
        "closest_distance_pc": closest_distance,
        "closest_distance_ly": closest_distance * PC_TO_LY,
        "speed_km_s": speed_km_s,
    })

    result = result.loc[
        np.isfinite(result["closest_time_years"])
        & np.isfinite(result["closest_distance_pc"])
        & (
            result["closest_time_years"].abs()
            <= max_years
        )
    ]

    if direction == "past":
        result = result.loc[
            result["closest_time_years"] < 0
        ]

    elif direction == "future":
        result = result.loc[
            result["closest_time_years"] > 0
        ]

    return (
        result.sort_values(
            ["closest_distance_pc", "index"]
        )
        .head(limit)
        .reset_index(drop=True)
    )


def rank_velocities(
    source_ids,
    velocities,
    motion_status,
    limit=100,
):
    """
    Classe les sources par vitesse spatiale.

    Vitesses d'entree : pc/an julien.
    Vitesses de sortie : km/s.

    Seules les cinematiques completes sont retenues.
    """

    source_ids = np.asarray(source_ids)
    velocities = np.asarray(
        velocities,
        dtype=np.float64
    )
    motion_status = np.asarray(motion_status)

    n = len(source_ids)

    if source_ids.shape != (n,):
        raise ValueError("Identifiants invalides")

    if velocities.shape != (n, 3):
        raise ValueError("Vitesses invalides")

    if motion_status.shape != (n,):
        raise ValueError("Statuts invalides")

    if (
        isinstance(limit, bool)
        or not isinstance(limit, (int, np.integer))
        or limit <= 0
    ):
        raise ValueError("Limite invalide")

    speeds = (
        np.linalg.norm(velocities, axis=1)
        * PC_KM / YEAR_SECONDS
    )

    valid = (
        (motion_status == 2)
        & np.isfinite(velocities).all(axis=1)
        & np.isfinite(speeds)
    )

    indices = np.flatnonzero(valid)

    result = pd.DataFrame({
        "index": indices,
        "source_id": [
            str(int(value))
            for value in source_ids[indices]
        ],
        "speed_km_s": speeds[indices],
    })

    return (
        result.sort_values(
            ["speed_km_s", "index"],
            ascending=[False, True]
        )
        .head(limit)
        .reset_index(drop=True)
    )
