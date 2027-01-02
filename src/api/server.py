from contextlib import asynccontextmanager
from time import perf_counter
from pathlib import Path
import json

from fastapi import (
    FastAPI,
    Request,
    Response,
    HTTPException
)

from fastapi.responses import FileResponse

from config.logging_config import (
    configure_uvicorn_file_logging
)
from config.profiles import PROFILES, get_profile
from config.releases import get_release

from src.api.catalogue_streams import (
    BINARY_PROTOCOL_VERSION,
    IMMUTABLE_CACHE_CONTROL,
    STREAM_NAMES
)

from src.api.overdensities import load_overdensities

from src.api.release_runtime import (
    ReleaseManager,
    ReleaseSwitchInProgress
)

from src.science.source_details import (
    build_source_details
)

from src.catalogs.simbad import (
    SimbadUnavailableError
)

from src.science.kinematics import (
    MAX_SIMULATION_YEARS
)

from src.storage.cache import load_cache

from src.api.rankings import router as rankings_router


def create_manager():
    """Build the release manager.

    The loader is passed explicitly so a test can replace one symbol instead of
    patching an import inside the manager module.
    """

    return ReleaseManager(loader=load_cache)


def apply_state(app, state):
    """Publish one state, in one place, after a load or a switch.

    The bundle is the source of truth for catalogue, buffers and indexes; the
    individual attributes are kept for the tools that were written against
    ``app.state.name_search`` and friends.
    """

    app.state.state = state
    app.state.catalogue = state.catalogue
    app.state.streams = state.streams
    app.state.metadata = state.metadata
    app.state.catalogue_generation = state.generation
    app.state.search = state.search
    app.state.name_search = state.name_search
    app.state.name_suggestions = state.name_suggestions
    app.state.designations = state.designations


@asynccontextmanager
async def lifespan(app: FastAPI):

    start = perf_counter()

    try:
        log_file = configure_uvicorn_file_logging()
        print(f"Journal serveur : {log_file}")
    except OSError as error:
        print(f"Journal serveur indisponible : {error}")

    print("Chargement du catalogue Gaia...")

    manager = create_manager()

    # DR3 reste le catalogue initial : le comportement existant ne change pas
    # tant que l'utilisateur ne choisit pas DR4.
    state = manager.activate("DR3", "raw")

    app.state.manager = manager
    apply_state(app, state)

    print(f"Sources : {state.metadata['source_count']}")
    print(
        f"Flux binaires : "
        f"{sum(len(stream.raw) for stream in state.streams.values()) / 1024**2:.2f}"
        f" Mio, compresses "
        f"{sum(len(stream.compressed) for stream in state.streams.values()) / 1024**2:.2f}"
        f" Mio en {state.timings['buffers_s']:.2f} s"
    )
    print(
        f"Catalogue en RAM : "
        f"{state.metadata['catalogue_memory_bytes'] / 1024**2:.2f} Mio"
    )
    print(f"Generation : {state.generation}")
    print(
        f"Identifiants indexes : "
        f"{len(state.search.index_by_id)}"
    )
    print(
        f"Release active : {state.release} / profil {state.profile}"
    )
    print(
        f"Preparation totale : {perf_counter() - start:.2f} s"
    )
    print("Serveur GAIA Explorer pret.")

    try:
        yield

    finally:
        app.state.manager = None
        app.state.state = None


app = FastAPI(
    title="GAIA Explorer API",
    version="0.4.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None
)

app.include_router(rankings_router)


def active_state(request: Request):
    manager = getattr(request.app.state, "manager", None)

    if manager is None or manager._active is None:
        raise HTTPException(
            status_code=503,
            detail="Catalogue indisponible."
        )

    # Une seule lecture : l'objet reste vivant pendant toute la requete, meme
    # si un changement de release remplace l'etat entre-temps.
    return manager._active


@app.middleware("http")
async def catalogue_generation_middleware(
    request: Request,
    call_next
):

    if not request.url.path.startswith("/api/"):

        return await call_next(request)

    manager = getattr(request.app.state, "manager", None)

    if manager is None or manager._active is None:

        return await call_next(request)

    generation = manager._active.generation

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

        manager = getattr(request.app.state, "manager", None)

        generation = (
            manager._active.generation
            if manager is not None and manager._active is not None
            else None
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

    return active_state(request).metadata


@app.get("/api/releases")
def releases(request: Request):
    """Releases this build can serve, and the active one."""

    manager = request.app.state.manager

    if manager is None:

        raise HTTPException(
            status_code=503,
            detail="Catalogue indisponible."
        )

    return {
        "releases": manager.available(),
        "active": {
            "release": manager._active.release,
            "profile": manager._active.profile,
            "generation": manager._active.generation,
            "source_count": manager._active.metadata["source_count"]
        } if manager._active else None
    }


@app.post("/api/release")
async def switch_release(request: Request):
    """Switch release and/or profile, atomically.

    The body is small JSON: ``{"release": "DR4", "profile": "standard"}`` and an
    optional ``custom`` object for the configurable profile. The new catalogue
    is built completely before it replaces the previous one, and the previous
    one is then released.
    """

    manager = request.app.state.manager

    if manager is None:

        raise HTTPException(
            status_code=503,
            detail="Catalogue indisponible."
        )

    try:
        body = await request.json()
    except Exception:

        raise HTTPException(
            status_code=400,
            detail="Corps JSON attendu."
        ) from None

    if not isinstance(body, dict):

        raise HTTPException(
            status_code=400,
            detail="Corps JSON attendu."
        )

    release_name = body.get("release")
    profile_name = body.get("profile", "raw")
    custom = body.get("custom")

    if release_name is None:

        raise HTTPException(
            status_code=400,
            detail="Champ release requis."
        )

    try:
        get_release(release_name)
    except ValueError as error:

        raise HTTPException(status_code=400, detail=str(error)) from error

    try:
        get_profile(profile_name)
    except ValueError as error:

        raise HTTPException(status_code=400, detail=str(error)) from error

    if custom is not None and not isinstance(custom, dict):

        raise HTTPException(
            status_code=400,
            detail="Le champ custom doit etre un objet."
        )

    if custom is not None and profile_name != "custom":

        raise HTTPException(
            status_code=400,
            detail="Le champ custom n'a de sens qu'avec le profil custom."
        )

    hits_before = manager.cache_stats()["hits"]

    try:

        state = manager.activate(release_name, profile_name, custom)

    except ReleaseSwitchInProgress as error:

        raise HTTPException(status_code=409, detail=str(error)) from error

    except FileNotFoundError as error:

        raise HTTPException(status_code=404, detail=str(error)) from error

    except ValueError as error:

        raise HTTPException(status_code=400, detail=str(error)) from error

    apply_state(request.app, state)

    # Le temps de basculement et son origine (construction ou etat deja
    # prepare) sont publies : un chiffre sans son mode n'est pas une mesure.
    payload = dict(state.metadata)

    payload["switch"] = {
        "cache_hit": manager.cache_stats()["hits"] > hits_before,
        "timings": dict(state.timings),
        "state_cache": manager.cache_stats()
    }

    return payload


@app.get("/api/profiles")
def profiles(request: Request):
    """Every profile, its criteria, and the counts of the active catalogue."""

    state = active_state(request)

    definitions = []

    for name, definition in PROFILES.items():

        report = (
            state.metadata["profile_report"]
            if name == state.profile
            else None
        )

        definitions.append(
            {
                "name": name,
                "label": definition.label,
                "description": definition.description,
                "configurable": definition.configurable,
                "experimental": bool(definition.experimental),
                "warning": definition.warning,
                "criteria": [
                    {
                        "key": criterion.key,
                        "column": criterion.column,
                        "minimum": criterion.minimum,
                        "maximum": criterion.maximum,
                        "value": criterion.value,
                        "origin": criterion.origin,
                        "explanation": criterion.explanation
                    }
                    for criterion in definition.criteria
                ],
                "defaults": definition.defaults,
                # Un profil experimental exige l'origine astrometrique : il
                # n'est propose que si la release la publie.
                "available_for_release": (
                    (state.release == "DR4" or name == "raw")
                    and (
                        not definition.experimental
                        or state.metadata.get(
                            "astrometry_origin", {}
                        ).get("available", False)
                    )
                ),
                "active": name == state.profile,
                "counts": None if report is None else {
                    key: report.get(key)
                    for key in (
                        "total",
                        "kept",
                        "excluded",
                        "excluded_quality",
                        "excluded_missing"
                    )
                }
            }
        )

    return {
        "release": state.release,
        "active": state.profile,
        "report": state.metadata["profile_report"],
        "profiles": definitions
    }


@app.get("/api/overdensities")
def overdensities():
    """DR4-02 density measurements, with their caveat."""

    return load_overdensities()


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

    state = active_state(request)

    if generation != state.generation:

        raise HTTPException(
            status_code=404,
            detail="Generation du catalogue inconnue."
        )

    stream = state.streams.get(stream_name)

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


def named_stream(request, name):

    state = active_state(request)

    return stream_response(
        request,
        state.streams[name],
        "no-store"
    )


@app.get("/api/positions")
def positions(request: Request):

    return named_stream(request, "positions")


@app.get("/api/colors")
def colors(request: Request):

    return named_stream(request, "colors")


@app.get("/api/magnitudes")
def magnitudes(request: Request):

    return named_stream(request, "magnitudes")


@app.get("/api/kinematics")
def get_kinematics(request: Request):

    return named_stream(request, "kinematics")


@app.get("/api/scientific")
def scientific_properties(request: Request):

    return named_stream(request, "scientific")


@app.get("/api/source/{index}")
def source_details(index: int, request: Request):

    state = active_state(request)
    catalogue = state.catalogue

    if not 0 <= index < len(catalogue):

        raise HTTPException(
            status_code=404,
            detail="Source introuvable."
        )

    details = build_source_details(catalogue, index)

    details["release"] = state.release
    details["profile"] = state.profile
    details["catalogue_generation"] = state.generation

    return details


@app.get("/api/search")
def search_source(q: str, request: Request):

    state = active_state(request)

    index = state.search.search(q)

    if index is None:

        raise HTTPException(
            status_code=404,
            detail="Source absente du catalogue local."
        )

    details = build_source_details(state.catalogue, index)

    details["release"] = state.release
    details["profile"] = state.profile
    details["catalogue_generation"] = state.generation

    return details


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

    service = getattr(request.app.state, "designations", None)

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

    service = getattr(request.app.state, "name_search", None)

    if service is None:

        raise HTTPException(
            status_code=503,
            detail="Recherche par nom indisponible."
        )

    try:

        result = service.search(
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

    service = getattr(request.app.state, "name_suggestions", None)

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
    "release_selector.js",
    "selection.js",
    "picking.js",
    "view_state.js",
    "tone_mapping.js",
    "tone_controls.js",
    "hdr_pipeline.js",
    "search.js",
    "navigation.js",
    "orbital_navigation.js",
    "stellar_material.js",
    "stellar_profiles.js",
    "scene_scale.js",
    "graphics_preferences.js",
    "photometric_controls.js",
    "scientific_filters.js",
    "density_mode.js",
    "density_state.js",
    "density_controls.js",
    "visibility_stats.js",
    "effectifs.js",
    "boot_guard.js",
    "render_mode.js",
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
