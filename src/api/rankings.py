from src.science.kinematics import MAX_SIMULATION_YEARS
import numpy as np

from fastapi import APIRouter, HTTPException, Query, Request
from typing import Literal

from src.science.encounters import (
    rank_encounters,
    rank_velocities,
)
from config.settings import (
    GAIA_RELEASE,
    GAIA_REFERENCE_EPOCH
)

router = APIRouter(prefix="/api")

def reject_duplicate_parameters(request, parameters):

    for parameter in parameters:

        if len(request.query_params.getlist(parameter)) > 1:

            raise HTTPException(
                status_code=422,
                detail=f"Duplicate query parameter: {parameter}"
            )

def get_kinematic_arrays(catalogue):

    ids = catalogue["source_id"].to_numpy()

    velocities = catalogue[
        [
            "vx_pc_year",
            "vy_pc_year",
            "vz_pc_year",
        ]
    ].to_numpy(dtype=np.float64)

    statuses = catalogue[
        "motion_status"
    ].to_numpy()

    return ids, velocities, statuses


def get_positions(catalogue):

    ra = np.deg2rad(
        catalogue["ra"].to_numpy(dtype=np.float64)
    )

    dec = np.deg2rad(
        catalogue["dec"].to_numpy(dtype=np.float64)
    )

    distance = catalogue[
        "distance_pc"
    ].to_numpy(dtype=np.float64)

    return np.column_stack((
        distance * np.cos(dec) * np.cos(ra),
        distance * np.cos(dec) * np.sin(ra),
        distance * np.sin(dec),
    ))


@router.get("/encounters")
def encounters(
    request: Request,
    direction: Literal[
        "all", "past", "future"
    ] = "all",
        max_years: float = Query(
            default=MAX_SIMULATION_YEARS,
            gt=0,
            le=MAX_SIMULATION_YEARS
        ),
    limit: int = Query(
        default=50,
        ge=1,
        le=1000
    ),
):
    reject_duplicate_parameters(
        request,
        ("direction", "max_years", "limit")
    )

    catalogue = request.app.state.catalogue

    ids, velocities, statuses = (
        get_kinematic_arrays(catalogue)
    )

    positions = get_positions(catalogue)

    result = rank_encounters(
        ids,
        positions,
        velocities,
        statuses,
        max_years=max_years,
        direction=direction,
        limit=limit
    )

    return {
        "release": GAIA_RELEASE,
        "reference_epoch": GAIA_REFERENCE_EPOCH,
        "direction": direction,
        "max_years": max_years,
        "model": "linear_uniform_motion",
        "uncertainties_propagated": False,
        "quality_validated": False,
        "complete_motion_only": True,
        "catalogue_source_count": len(catalogue),
        "eligible_source_count": int(
            np.count_nonzero(statuses == 2)
        ),
        "count": len(result),
        "results": result.to_dict(orient="records"),
    }


@router.get("/velocities")
def velocities(
    request: Request,
    limit: int = Query(
        default=50,
        ge=1,
        le=1000
    ),
):

    reject_duplicate_parameters(
        request,
        ("limit",)
    )

    catalogue = request.app.state.catalogue

    ids, vectors, statuses = (
        get_kinematic_arrays(catalogue)
    )

    result = rank_velocities(
        ids,
        vectors,
        statuses,
        limit=limit
    )

    return {
        "release": GAIA_RELEASE,
        "reference_epoch": GAIA_REFERENCE_EPOCH,
        "unit": "km/s",
        "complete_motion_only": True,
        "uncertainties_propagated": False,
        "quality_validated": False,
        "catalogue_source_count": len(catalogue),
        "eligible_source_count": int(
            np.count_nonzero(statuses == 2)
        ),
        "count": len(result),
        "results": result.to_dict(orient="records"),
    }
