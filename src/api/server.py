
from contextlib import asynccontextmanager
from time import perf_counter
from pathlib import Path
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
from src.api.catalogue_streams import (
    BINARY_PROTOCOL_VERSION,
    IMMUTABLE_CACHE_CONTROL,
    STREAM_NAMES,
    build_catalogue,
    compute_generation,
    prepare_streams
)
from src.catalogs.gaia import COLUMNS
from src.storage.cache import load_cache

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

    prepare_start = perf_counter()

    stars, buffers = build_catalogue(stars)

    streams = prepare_streams(buffers)

    del buffers

    app.state.streams = streams
    app.state.catalogue = stars

    prepare_s = perf_counter() - prepare_start

    motion_status = stars["motion_status"].to_numpy(
        dtype=np.int8
    )

    motion_counts = np.bincount(
        motion_status.astype(np.int64),
        minlength=3
    )

    # La generation est l'adresse de cache du contenu servi : elle change avec
    # un octet servi, avec le catalogue, et avec la version du protocole.
    generation = compute_generation(
        streams,
        release=GAIA_RELEASE,
        radius_pc=100,
        source_count=source_count
    )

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

    app.state.catalogue_generation = generation

    app.state.metadata = {
        "binary_protocol_version": BINARY_PROTOCOL_VERSION,
        "catalogue_generation": app.state.catalogue_generation,
        "release": GAIA_RELEASE,
        "radius_pc": 100,
        "source_count": len(stars),

        "kinematic_bytes": len(streams["kinematics"].raw),
        "kinematic_dtype": "float32",
        "kinematic_components": [
            "vx_pc_year",
            "vy_pc_year",
            "vz_pc_year",
            "motion_status"
        ],
        "reference_epoch": REFERENCE_EPOCH,
        "max_simulation_years": MAX_SIMULATION_YEARS,
        "motion_complete_count": int(motion_counts[2]),
        "motion_partial_count": int(motion_counts[1]),
        "motion_unavailable_count": int(motion_counts[0]),

        "coordinate_unit": "pc",
        "coordinate_frame": "ICRS",

        "components": ["x", "y", "z"],

        "dtype": "float32",
        "byte_order": "little",
        "position_bytes": len(streams["positions"].raw),

        "scientific_bytes": len(streams["scientific"].raw),

        "scientific_dtype": "float32",

        "scientific_components": [
            "distance_pc",
            "bp_rp",
            "parallax_snr",
            "proper_motion_available",
            "radial_velocity_available"
        ],

        "color_bytes": len(streams["colors"].raw),
        "color_dtype": "uint8",
        "color_components": ["r", "g", "b"],
        "color_space": "sRGB",

        "catalogue_memory_bytes": catalogue_bytes,

        "catalogue_prepare_s": round(prepare_s, 3),

        "stream_encoding": "gzip",
        "stream_cache_control": IMMUTABLE_CACHE_CONTROL,

        # Flux immuables adresses par generation : c'est cette table que le
        # client suit, et non des URL construites de son cote.
        "streams": {
            name: {
                "url": f"/api/catalogue/{generation}/{name}",
                "bytes": len(streams[name].raw),
                "compressed_bytes": len(streams[name].compressed),
                "content_sha256": streams[name].content_sha256,
                "etag": streams[name].etag
            }
            for name in STREAM_NAMES
        },

        "magnitude_bytes": len(streams["magnitudes"].raw),
        "magnitude_dtype": "float32",
        "magnitude_type": "absolute_g_mag",

        "loading_time_s": round(
            perf_counter() - start,
            3
        )
    }

    print(f"Sources : {len(stars)}")

    print(
        f"Flux binaires : "
        f"{sum(len(stream.raw) for stream in streams.values()) / 1024**2:.2f}"
        f" Mio, compresses "
        f"{sum(len(stream.compressed) for stream in streams.values()) / 1024**2:.2f}"
        f" Mio en {prepare_s:.2f} s"
    )

    print(
        f"Catalogue en RAM : "
        f"{catalogue_bytes / 1024**2:.2f} Mio"
    )

    print(f"Generation : {generation}")

    print(
        f"Identifiants indexes : "
        f"{len(app.state.search.index_by_id)}"
    )

    print("Serveur GAIA Explorer pret.")

    del stars

    try:
        yield

    finally:
        app.state.streams = None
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

    # Les flux adresses par generation fixent leur propre politique ; le reste
    # de l'API reste non cachable.
    if "cache-control" not in response.headers:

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


def stream_response(
    request: Request,
    stream,
    cache_control: str
) -> Response:
    """One prepared byte string, gzip when the client accepts it.

    The ETag identifies the decompressed content, so it is the same for both
    encodings; ``Vary`` tells a shared cache that they are two representations.
    """

    accepts_gzip = "gzip" in request.headers.get(
        "accept-encoding",
        ""
    ).lower()

    headers = {
        "Cache-Control": cache_control,
        "ETag": f'"{stream.etag}"',
        "X-GAIA-Stream-Sha256": stream.content_sha256,
        "Vary": "Accept-Encoding"
    }

    if accepts_gzip:

        body = stream.compressed
        headers["Content-Encoding"] = "gzip"

    else:

        body = stream.raw

    if request.headers.get("if-none-match") == headers["ETag"]:

        return Response(
            status_code=304,
            headers=headers
        )

    return Response(
        content=body,
        media_type="application/octet-stream",
        headers=headers
    )


@app.get("/api/catalogue/{generation}/{stream_name}")
def catalogue_stream(
    generation: str,
    stream_name: str,
    request: Request
):
    """Immutable payload of one stream of one catalogue generation.

    The URL is the cache address: the bytes it names never change. A request
    for any other generation is refused rather than answered with data from a
    different catalogue.
    """

    if generation != request.app.state.catalogue_generation:

        raise HTTPException(
            status_code=404,
            detail="Generation du catalogue inconnue."
        )

    streams = request.app.state.streams

    stream = None if streams is None else streams.get(stream_name)

    if stream is None:

        raise HTTPException(
            status_code=404,
            detail="Flux introuvable."
        )

    return stream_response(
        request,
        stream,
        IMMUTABLE_CACHE_CONTROL
    )


@app.get("/api/positions")
def positions(request: Request):

    return stream_response(
        request,
        request.app.state.streams["positions"],
        "no-store"
    )


@app.get("/api/colors")
def colors(request: Request):

    return stream_response(
        request,
        request.app.state.streams["colors"],
        "no-store"
    )


@app.get("/api/magnitudes")
def magnitudes(request: Request):

    return stream_response(
        request,
        request.app.state.streams["magnitudes"],
        "no-store"
    )


@app.get("/api/kinematics")
def get_kinematics(request: Request):

    return stream_response(
        request,
        request.app.state.streams["kinematics"],
        "no-store"
    )


@app.get("/api/scientific")
def scientific_properties(request: Request):

    return stream_response(
        request,
        request.app.state.streams["scientific"],
        "no-store"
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
