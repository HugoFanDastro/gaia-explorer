
from contextlib import asynccontextmanager
from time import perf_counter
from pathlib import Path
from uuid import uuid4
import numpy as np

from fastapi import (
    FastAPI,
    Request,
    Response,
    HTTPException
)

from fastapi.responses import FileResponse

from config.settings import (
    RAW_DIR,
    GAIA_RELEASE,
    GAIA_CATALOGUE_PREFIX
)

from config.logging_config import (
    configure_uvicorn_file_logging
)
from src.catalogs.gaia import COLUMNS
from src.storage.cache import load_cache

from src.science.coordinates import compute_coordinates

from src.science.photometry import (
    compute_photometry,
    compute_stellar_colors
)

from src.science.source_details import (
    build_source_details
)

from src.science.search import SourceSearch

from src.catalogs.simbad import (
    SimbadResolver,
    SimbadUnavailableError
)

from src.storage.name_cache import NameCache

from src.storage.designation_cache import DesignationCache

from src.science.designations import (
    AstronomicalDesignations
)

from src.science.name_search import (
    AstronomicalNameSearch
)

from src.science.name_suggestions import (
    NameSuggestions
)

from src.science.kinematics import (
    compute_kinematics,
    REFERENCE_EPOCH,
    MAX_SIMULATION_YEARS
)

from src.api.rankings import router as rankings_router

CATALOGUE_PATH = (
    RAW_DIR /
    f"{GAIA_CATALOGUE_PREFIX}_full_sky_100pc.parquet"
)


@asynccontextmanager
async def lifespan(app: FastAPI):

    start = perf_counter()

    try:
        log_file = configure_uvicorn_file_logging()
        print(f"Journal serveur : {log_file}")
    except OSError as error:
        print(f"Journal serveur indisponible : {error}")

    print("Chargement du catalogue Gaia...")

    stars = load_cache(
        CATALOGUE_PATH,
        COLUMNS
    )

    if stars is None:
        raise RuntimeError(
            "Catalogue absent ou invalide."
        )

    source_count = len(stars)

    stars = compute_coordinates(stars)

    if len(stars) != source_count:
        raise RuntimeError(
            "Certaines sources ont des coordonnees invalides."
        )

    stars = compute_photometry(stars)

    stars = stars.reset_index(drop=True)

    positions = np.ascontiguousarray(
        stars[["x", "y", "z"]].to_numpy(),
        dtype="<f4"
    )

    if not np.isfinite(positions).all():
        raise RuntimeError(
            "Positions non finies."
        )

    colors = compute_stellar_colors(
        stars["bp_rp"].to_numpy()
    )

    magnitudes = np.ascontiguousarray(
        stars["absolute_g_mag"].to_numpy(),
        dtype="<f4"
    )

    app.state.magnitudes = magnitudes.tobytes()

    stars = compute_kinematics(stars)

    motion_status = stars[
        "motion_status"
    ].to_numpy(dtype=np.uint8)

    velocities = stars[
        [
            "vx_pc_year",
            "vy_pc_year",
            "vz_pc_year"
        ]
    ].to_numpy(dtype=np.float64, copy=True)

    # Les sources indisponibles restent fixes.
    velocities[motion_status == 0] = 0.0

    if not np.isfinite(velocities).all():
        raise RuntimeError(
            "Vitesses cinematiques non finies."
        )

    kinematic_data = np.ascontiguousarray(
        np.column_stack([
            velocities,
            motion_status
        ]),
        dtype="<f4"
    )

    app.state.kinematics = kinematic_data.tobytes()

    scientific_data = np.ascontiguousarray(
        np.column_stack([

            stars["distance_pc"].to_numpy(),

            stars["bp_rp"].to_numpy(),

            (
                    stars["parallax"] /
                    stars["parallax_error"]
            ).to_numpy(),

            (
                    np.isfinite(stars["pmra"]) &
                    np.isfinite(stars["pmdec"])
            ).to_numpy(),

            np.isfinite(
                stars["radial_velocity"]
            ).to_numpy()

        ]),
        dtype="<f4"
    )

    app.state.scientific_data = scientific_data.tobytes()

    app.state.positions = positions.tobytes()
    app.state.colors = colors.tobytes()

    app.state.catalogue = stars

    # Initialisation du moteur de recherche

    app.state.search = SourceSearch(stars)

    # Un seul resolveur SIMBAD : sa limite de concurrence protege aussi bien
    # la recherche par nom que la recuperation des designations.
    simbad_resolver = SimbadResolver()

    app.state.designations = AstronomicalDesignations(
        stars,
        DesignationCache(),
        simbad_resolver
    )

    app.state.name_search = AstronomicalNameSearch(
        app.state.search,
        simbad_resolver,
        NameCache(),
        designations=app.state.designations
    )

    # Suggestions de frappe : uniquement les caches locaux et les alias
    # documentes, donc aucun appel SIMBAD declenche par la saisie.
    app.state.name_suggestions = NameSuggestions(
        app.state.name_search.cache,
        app.state.search,
        app.state.designations.cache
    )

    catalogue_bytes = int(
        stars.memory_usage(
            index=True,
            deep=True
        ).sum()
    )

    app.state.catalogue_generation = uuid4().hex

    app.state.metadata = {
        "binary_protocol_version": 1,
        "catalogue_generation": app.state.catalogue_generation,
        "release": GAIA_RELEASE,
        "radius_pc": 100,
        "source_count": len(stars),

        "kinematic_bytes": len(app.state.kinematics),
        "kinematic_dtype": "float32",
        "kinematic_components": [
            "vx_pc_year",
            "vy_pc_year",
            "vz_pc_year",
            "motion_status"
        ],
        "reference_epoch": REFERENCE_EPOCH,
        "max_simulation_years": MAX_SIMULATION_YEARS,
        "motion_complete_count": int(
            (motion_status == 2).sum()
        ),
        "motion_partial_count": int(
            (motion_status == 1).sum()
        ),
        "motion_unavailable_count": int(
            (motion_status == 0).sum()
        ),

        "coordinate_unit": "pc",
        "coordinate_frame": "ICRS",

        "components": ["x", "y", "z"],

        "dtype": "float32",
        "byte_order": "little",
        "position_bytes": positions.nbytes,

        "scientific_bytes": scientific_data.nbytes,

        "scientific_dtype": "float32",

        "scientific_components": [
            "distance_pc",
            "bp_rp",
            "parallax_snr",
            "proper_motion_available",
            "radial_velocity_available"
        ],

        "color_bytes": colors.nbytes,
        "color_dtype": "uint8",
        "color_components": ["r", "g", "b"],
        "color_space": "sRGB",

        "catalogue_memory_bytes": catalogue_bytes,

        "magnitude_bytes": magnitudes.nbytes,
        "magnitude_dtype": "float32",
        "magnitude_type": "absolute_g_mag",

        "loading_time_s": round(
            perf_counter() - start,
            3
        )
    }

    print(f"Sources : {len(stars)}")

    print(
        f"Positions : "
        f"{positions.nbytes / 1024**2:.2f} Mio"
    )

    print(
        f"Couleurs : "
        f"{colors.nbytes / 1024**2:.2f} Mio"
    )

    print(
        f"Catalogue en RAM : "
        f"{catalogue_bytes / 1024**2:.2f} Mio"
    )

    print(
        f"Identifiants indexes : "
        f"{len(app.state.search.index_by_id)}"
    )

    print("Serveur GAIA Explorer pret.")

    del positions, colors, magnitudes, scientific_data, stars

    del velocities, motion_status, kinematic_data

    try:
        yield

    finally:
        app.state.positions = None
        app.state.colors = None
        app.state.magnitudes = None
        app.state.kinematics = None
        app.state.scientific_data = None
        app.state.catalogue = None
        app.state.metadata = None
        app.state.catalogue_generation = None
        app.state.search = None
        app.state.name_search = None
        app.state.name_suggestions = None
        app.state.designations = None


app = FastAPI(
    title="GAIA Explorer API",
    version="0.3.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None
)

app.include_router(rankings_router)


@app.middleware("http")
async def catalogue_generation_middleware(
    request: Request,
    call_next
):

    if not request.url.path.startswith("/api/"):

        return await call_next(request)

    generation = request.app.state.catalogue_generation

    expected_generation = request.headers.get(
        "X-GAIA-Catalogue-Generation"
    )

    if (
        expected_generation is not None
        and expected_generation != generation
    ):

        return Response(
            content=(
                '{"detail":"Generation du catalogue obsolete."}'
            ),
            status_code=409,
            media_type="application/json",
            headers={
                "X-GAIA-Catalogue-Generation": generation,
                "Cache-Control": "no-store"
            }
        )

    response = await call_next(request)

    response.headers[
        "X-GAIA-Catalogue-Generation"
    ] = generation

    response.headers[
        "Cache-Control"
    ] = "no-store"

    return response


def apply_security_headers(response: Response) -> Response:

    response.headers["X-Content-Type-Options"] = "nosniff"

    response.headers["X-Frame-Options"] = "DENY"

    response.headers["Referrer-Policy"] = "no-referrer"

    response.headers["Permissions-Policy"] = (
        "camera=(), "
        "microphone=(), "
        "geolocation=()"
    )

    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; "
        "script-src 'self' "
        "'sha256-AAeZMdQptuO5SSuDmGru4L5f/mtt8AqJ0qlmBGPjbuk='; "
        "style-src 'self' 'unsafe-inline'; "
        "connect-src 'self'; "
        "img-src 'self' data: blob:; "
        "font-src 'self'; "
        "object-src 'none'; "
        "frame-src 'none'; "
        "frame-ancestors 'none'; "
        "base-uri 'none'; "
        "form-action 'none'; "
        "worker-src 'none';"
    )

    return response


@app.middleware("http")
async def security_headers_middleware(
    request: Request,
    call_next
):

    response = await call_next(request)

    return apply_security_headers(response)


@app.exception_handler(Exception)
async def unhandled_exception_handler(
    request: Request,
    exc: Exception
):

    response = Response(
        content="Internal Server Error",
        status_code=500,
        media_type="text/plain"
    )

    response.headers["Cache-Control"] = "no-store"

    if request.url.path.startswith("/api/"):

        generation = getattr(
            request.app.state,
            "catalogue_generation",
            None
        )

        if generation is not None:

            response.headers[
                "X-GAIA-Catalogue-Generation"
            ] = generation

    return apply_security_headers(response)
@app.get("/")
def home():

    return {
        "application": "GAIA Explorer",
        "status": "online"
    }


@app.get("/api/metadata")
def metadata(request: Request):

    return request.app.state.metadata


@app.get("/api/positions")
def positions(request: Request):

    return Response(
        content=request.app.state.positions,
        media_type="application/octet-stream"
    )


@app.get("/api/colors")
def colors(request: Request):

    return Response(
        content=request.app.state.colors,
        media_type="application/octet-stream"
    )

@app.get("/api/magnitudes")
def magnitudes(request: Request):

    return Response(
        content=request.app.state.magnitudes,
        media_type="application/octet-stream"
    )

@app.get("/api/kinematics")
def get_kinematics():

    return Response(
        content=app.state.kinematics,
        media_type="application/octet-stream"
    )

@app.get("/api/scientific")
def scientific_properties(request: Request):

    return Response(
        content=request.app.state.scientific_data,
        media_type="application/octet-stream"
    )

@app.get("/api/source/{index}")
def source_details(index: int, request: Request):

    catalogue = request.app.state.catalogue

    if not 0 <= index < len(catalogue):

        raise HTTPException(
            status_code=404,
            detail="Source introuvable."
        )

    return build_source_details(
        catalogue,
        index
    )


@app.get("/api/search")
def search_source(q: str, request: Request):

    index = request.app.state.search.search(q)

    if index is None:

        raise HTTPException(
            status_code=404,
            detail="Source absente du catalogue local."
        )

    return build_source_details(
        request.app.state.catalogue,
        index
    )


@app.get("/api/source/{index}/designations")
def source_designations(
    index: int,
    request: Request,
    offline: bool = False
):
    """Designations SIMBAD d'une source, recuperees a la demande et mises en cache."""

    catalogue = request.app.state.catalogue

    if not 0 <= index < len(catalogue):

        raise HTTPException(
            status_code=404,
            detail="Source introuvable."
        )

    service = request.app.state.designations

    if service is None:

        raise HTTPException(
            status_code=503,
            detail="Service de designations indisponible."
        )

    try:

        result = service.for_index(
            index,
            offline=offline
        )

    except ValueError as error:

        raise HTTPException(
            status_code=400,
            detail=str(error)
        ) from error

    return result


@app.get("/api/search/name")
def search_name(
    q: str,
    request: Request,
    offline: bool = False
):

    try:

        result = request.app.state.name_search.search(
            q,
            offline=offline
        )

    except ValueError as error:

        raise HTTPException(
            status_code=400,
            detail=str(error)
        ) from error

    except SimbadUnavailableError as error:

        raise HTTPException(
            status_code=503,
            detail="Service SIMBAD indisponible."
        ) from error

    return result


@app.get("/api/search/suggest")
def search_suggest(
    q: str,
    request: Request,
    limit: int = 8
):
    """Suggestions locales classees ; aucun acces reseau, aucune selection."""

    service = request.app.state.name_suggestions

    if service is None:

        raise HTTPException(
            status_code=503,
            detail="Suggestions indisponibles."
        )

    try:

        return service.suggest(q, limit=limit)

    except ValueError as error:

        raise HTTPException(
            status_code=400,
            detail=str(error)
        ) from error


WEB_DIR = (
    Path(__file__).resolve().parents[2] / "web"
)

THREE_DIR = WEB_DIR / "node_modules" / "three"


# Fichiers explicitement autorises pour le navigateur.

EXPLORER_FILES = frozenset({
    "index.html",
    "favicon.svg",
    "atlas.css",
    "atlas_shell.js",
    "camera_autopilot.js",
    "distance_rings.js",
    "star_annotation.js",
    "star_projection.js",
    "designations.js",
    "designations_loader.js",
    "fonts/fraunces-roman.woff2",
    "fonts/fraunces-italic.woff2",
    "fonts/inter-tight.woff2",
    "fonts/inter.woff2",
    "fonts/space-grotesk.woff2",
    "fonts/ibm-plex-sans.woff2",
    "fonts/ibm-plex-mono-400.woff2",
    "fonts/jetbrains-mono.woff2",
    "explorer.js",
    "selection.js",
    "search.js",
    "navigation.js",
    "orbital_navigation.js",
    "stellar_material.js",
    "stellar_profiles.js",
    "scene_scale.js",
    "graphics_preferences.js",
    "photometric_controls.js",
    "scientific_filters.js",
    "hr_diagram.js",
    "hr_science.js",
    "distance_tool.js",
    "distance_science.js",
    "kinematic_data.js",
    "binary_protocol.js",
    "time_controller.js",
    "time_science.js",
    "trajectories.js",
    "rankings.js",
})


def serve_allowed_file(
    root: Path,
    filename: str,
    allowed_files: frozenset
):

    if filename not in allowed_files:
        raise HTTPException(
            status_code=404,
            detail="Fichier introuvable."
        )

    root = root.resolve()
    target = (root / filename).resolve()

    if not target.is_relative_to(root):
        raise HTTPException(
            status_code=404,
            detail="Fichier introuvable."
        )

    if not target.is_file():
        raise HTTPException(
            status_code=404,
            detail="Fichier introuvable."
        )

    media_type = {
        ".js": "text/javascript",
        ".html": "text/html",
        ".css": "text/css",
        ".woff2": "font/woff2",
        ".svg": "image/svg+xml",
    }.get(target.suffix, "text/plain")

    return FileResponse(
        target,
        media_type=media_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-cache"
        }
    )


@app.get("/explorer/", include_in_schema=False)
def explorer_home():

    return serve_allowed_file(
        WEB_DIR,
        "index.html",
        EXPLORER_FILES
    )


@app.get(
    "/explorer/{filename:path}",
    include_in_schema=False
)
def explorer_file(filename: str):

    return serve_allowed_file(
        WEB_DIR,
        filename,
        EXPLORER_FILES
    )


THREE_FILES = frozenset({
    "build/three.module.js",
    "build/three.core.js",
    "examples/jsm/controls/OrbitControls.js",
    # Notice MIT : OrbitControls.js n'en porte pas d'entete.
    "LICENSE",
})


@app.get(
    "/vendor/three/{filename:path}",
    include_in_schema=False
)
def three_file(filename: str):

    return serve_allowed_file(
        THREE_DIR,
        filename,
        THREE_FILES
    )
