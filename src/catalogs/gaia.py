import sys
from pathlib import Path
from time import perf_counter, sleep
from config.settings import MAX_HEALPIX_LEVEL
from math import isfinite
from src.storage.cache_keys import radius_key
from src.storage.cache import is_subdivided, mark_subdivided
from config.settings import MAX_TIMEOUT_SPLITS
from src.catalogs.network import (
    CircuitBreaker,
    ServerUnavailableError
)
from contextvars import ContextVar
from config.settings import (
    MAX_RESPONSE_BYTES,
    HTTP_CHUNK_BYTES
)
from src.catalogs.tap import (
    TAPQueryError,
    TAPProtocolError
)
from src.catalogs.network import (
    read_limited_response,
    ResponseTooLargeError
)

from urllib3.exceptions import (
    ReadTimeoutError as Urllib3ReadTimeoutError
)
from config.settings import MAX_ACQUISITION_REQUESTS

from src.catalogs.network import RequestBudget
from config.settings import (
    GAIA_RELEASE,
    GAIA_CATALOGUE_PREFIX,
    GAIA_SOURCE_TABLE
)
from src.catalogs.tap import (
    parse_tap_response,
    RegionOverflowError
)

import pandas as pd
import requests

from src.science.validation import (
    validate_region,
    ScientificValidationError
)

from config.settings import (
    CACHE_DIR,
    GAIA_TAP_URL,
    REQUEST_TIMEOUT,
    MAX_RETRIES,
    RETRY_DELAY,
    HEALPIX_LEVEL,
    TEST_PIXELS
)

from src.storage.cache import (
    load_cache,
    save_cache,
    check_storage,
    get_storage_size
)

from config.settings import DATA_DIR

from src.observability.journal import (
    NULL_JOURNAL,
    open_journal
)
from src.observability.manifest import sha256_file


COLUMNS = [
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

CIRCUIT = CircuitBreaker()

# Release active pendant une acquisition. Le contexte evite de faire circuler
# un objet de configuration dans chaque appel recursif : les sous-regions d'une
# acquisition DR4 restent toujours en DR4.
ACTIVE_RELEASE = ContextVar(
    "active_release",
    default=None
)


def current_release():

    release = ACTIVE_RELEASE.get()

    if release is not None:
        return release

    # DR3 reste decrit par les constantes historiques du module : un appelant
    # existant, ou un test qui les remplace, garde exactement le meme
    # comportement qu'avant l'arrivee des releases multiples.
    from types import SimpleNamespace

    return SimpleNamespace(
        name=GAIA_RELEASE,
        cache_dir=CACHE_DIR,
        catalogue_prefix=GAIA_CATALOGUE_PREFIX,
        source_table=GAIA_SOURCE_TABLE,
        columns=COLUMNS
    )


ACTIVE_REQUEST_BUDGET = ContextVar(
    "active_request_budget",
    default=None
)

# Journal de la session en cours. Absent (None) pour un appel direct sans
# release explicite : les tests et les outils restent alors sans effet de bord.
ACTIVE_JOURNAL = ContextVar(
    "active_journal",
    default=None
)


def current_journal():
    """Journal actif, ou journal inactif de substitution."""

    journal = ACTIVE_JOURNAL.get()

    return journal if journal is not None else NULL_JOURNAL


def relative_path(path):
    """Chemin relatif a la racine de la release, jamais absolu."""

    release = ACTIVE_RELEASE.get()
    candidates = []

    if release is not None and getattr(release, "data_dir", None):
        candidates.append(Path(release.data_dir))

    candidates.append(Path(DATA_DIR))

    for root in candidates:

        try:
            return (
                Path(path).resolve()
                .relative_to(Path(root).resolve())
                .as_posix()
            )

        except Exception:
            continue

    return Path(path).name


def region_identifier(level, pixel):
    return f"L{level}P{pixel}"


def _request_failure(
    recorder,
    request_id,
    attempt_id,
    attempt,
    started,
    outcome,
    error,
    http_status=None
):
    """Enregistre une tentative infructueuse, sans jamais lever."""

    recorder.record(
        "request_end",
        request_id=request_id,
        attempt_id=attempt_id,
        attempt=attempt,
        outcome=outcome,
        http_status=http_status,
        duration_s=round(perf_counter() - started, 6),
        error={
            "type": type(error).__name__,
            "message": str(error)[:500]
        }
    )

class RegionTimeoutError(RuntimeError):
    pass


def region_directory(release, level, radius_pc, limit):
    """Repertoire de cache d'une region pour la release active.

    Une release qui declare une empreinte de schema recoit un repertoire
    distinct : un cache ecrit avec un autre jeu de colonnes n'est jamais relu
    puis complete avec un schema different.
    """

    builder = getattr(release, "selection_directory", None)

    if builder is None:
        return (
            release.cache_dir
            / release.catalogue_prefix
            / f"level_{level}"
            / f"radius_{radius_key(radius_pc)}_snr10_limit_{limit}"
        )

    return builder(level, radius_key(radius_pc), limit)

def execute_query(query, split_on_timeout=False):

    recorder = current_journal()
    request_id = recorder.new_id()

    for attempt in range(1, MAX_RETRIES + 1):

        budget = ACTIVE_REQUEST_BUDGET.get()

        if budget is not None:
            budget.ensure_available()

        CIRCUIT.before_request()

        if budget is not None:
            budget.consume()

        attempt_id = recorder.new_id()
        http_status = None

        recorder.record(
            "request_start",
            request_id=request_id,
            attempt_id=attempt_id,
            attempt=attempt,
            url=GAIA_TAP_URL.rstrip("/") + "/sync",
            query=query
        )

        started = perf_counter()

        try:

            response = requests.post(
                GAIA_TAP_URL.rstrip("/") + "/sync",
                data={
                    "REQUEST": "doQuery",
                    "LANG": "ADQL",
                    "FORMAT": "votable",
                    "QUERY": query
                },
                timeout=REQUEST_TIMEOUT,
                stream=True
            )

            http_status = getattr(response, "status_code", None)

            try:

                response.raise_for_status()

                headers_at = perf_counter()

                try:

                    content = read_limited_response(
                        response,
                        MAX_RESPONSE_BYTES,
                        HTTP_CHUNK_BYTES
                    )

                except requests.exceptions.ConnectionError as error:

                    if (
                            error.args
                            and isinstance(
                        error.args[0],
                        Urllib3ReadTimeoutError
                    )
                    ):
                        raise requests.exceptions.ReadTimeout(
                            str(error)
                        ) from error

                    raise

            finally:

                response.close()

            transferred_at = perf_counter()

            stars = parse_tap_response(content)

            decoded_at = perf_counter()

            if recorder.active:

                recorder.record(
                    "request_end",
                    request_id=request_id,
                    attempt_id=attempt_id,
                    attempt=attempt,
                    http_status=http_status,
                    outcome="ok",
                    tap_status="OK",
                    bytes_transferred=len(content),
                    rows=len(stars),
                    network_s=round(headers_at - started, 6),
                    transfer_s=round(transferred_at - headers_at, 6),
                    decode_s=round(decoded_at - transferred_at, 6),
                    duration_s=round(decoded_at - started, 6)
                )

            CIRCUIT.record_success()

            return stars

        except RegionOverflowError as error:

            CIRCUIT.record_success()

            _request_failure(
                recorder, request_id, attempt_id, attempt, started,
                "overflow", error, http_status
            )

            raise

        except ServerUnavailableError as error:

            _request_failure(
                recorder, request_id, attempt_id, attempt, started,
                "server_unavailable", error, http_status
            )

            raise

        except ResponseTooLargeError as error:

            _request_failure(
                recorder, request_id, attempt_id, attempt, started,
                "response_too_large", error, http_status
            )

            raise

        except TAPQueryError as error:

            CIRCUIT.record_success()

            _request_failure(
                recorder, request_id, attempt_id, attempt, started,
                "tap_error", error, http_status
            )

            raise

        except TAPProtocolError as error:

            CIRCUIT.record_failure()

            _request_failure(
                recorder, request_id, attempt_id, attempt, started,
                "protocol_error", error, http_status
            )

            raise

        except requests.exceptions.ReadTimeout as error:

            CIRCUIT.record_failure()

            _request_failure(
                recorder, request_id, attempt_id, attempt, started,
                "timeout", error, http_status
            )

            print(
                f"Delai reseau depasse : "
                f"tentative {attempt}/{MAX_RETRIES}",
                flush=True
            )

            if split_on_timeout and attempt >= 2:

                raise RegionTimeoutError(
                    "Region trop lente"
                ) from error

            if attempt == MAX_RETRIES:

                raise

            recorder.record(
                "retry",
                request_id=request_id,
                attempt_id=attempt_id,
                attempt=attempt,
                delay_s=RETRY_DELAY * attempt,
                reason="timeout"
            )

            sleep(RETRY_DELAY * attempt)

        except requests.exceptions.RequestException as error:

            CIRCUIT.record_failure()

            _request_failure(
                recorder, request_id, attempt_id, attempt, started,
                "network_error", error, http_status
            )

            print(
                f"Erreur reseau "
                f"{attempt}/{MAX_RETRIES} : {error}",
                flush=True
            )

            if attempt == MAX_RETRIES:

                raise

            recorder.record(
                "retry",
                request_id=request_id,
                attempt_id=attempt_id,
                attempt=attempt,
                delay_s=RETRY_DELAY * attempt,
                reason="network_error"
            )

            sleep(RETRY_DELAY * attempt)

        except Exception as error:

            _request_failure(
                recorder, request_id, attempt_id, attempt, started,
                "error", error, http_status
            )

            print(
                f"Erreur TAP : {error}",
                flush=True
            )

            raise

def recover_cached_subtree(
    pixel,
    level,
    radius_pc,
    limit
):

    cache = region_directory(
        current_release(),
        level,
        radius_pc,
        limit
    )

    path = cache / f"pixel_{pixel:05d}.parquet"

    stars = load_cache(path, current_release().columns)

    if stars is not None and len(stars) < limit:

        try:

            validate_region(
                stars,
                pixel,
                level,
                radius_pc,
                columns=current_release().columns
            )

            return stars, 1

        except ScientificValidationError:

            pass

    if level >= MAX_HEALPIX_LEVEL:

        return None

    # Ne pas explorer inutilement une branche
    # dont aucun descendant direct n'est connu.

    child_directory = region_directory(
        current_release(),
        level + 1,
        radius_pc,
        limit
    )

    if not child_directory.is_dir():

        return None

    results = []
    cached = 0

    for child in range(4):

        result = recover_cached_subtree(
            pixel=pixel * 4 + child,
            level=level + 1,
            radius_pc=radius_pc,
            limit=limit
        )

        if result is None:

            return None

        child_stars, child_cached = result

        results.append(child_stars)
        cached += child_cached

    stars = pd.concat(
        results,
        ignore_index=True
    )

    try:

        validate_region(
            stars,
            pixel,
            level,
            radius_pc,
            columns=current_release().columns
        )

    except ScientificValidationError:

        return None

    return stars, cached

def fetch_region(
    pixel,
    level,
    radius_pc,
    limit,
    timeout_depth=0
):
    if (
            isinstance(level, bool)
            or not isinstance(level, int)
            or not 0 <= level <= MAX_HEALPIX_LEVEL
    ):
        raise ValueError("Niveau HEALPix invalide")

    if (
            isinstance(pixel, bool)
            or not isinstance(pixel, int)
            or not 0 <= pixel < 12 * 4 ** level
    ):
        raise ValueError("Pixel HEALPix invalide")

    if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or limit <= 0
    ):
        raise ValueError("Limite de sources invalide")

    if (
            isinstance(radius_pc, bool)
            or not isinstance(radius_pc, (int, float))
            or not isfinite(radius_pc)
            or radius_pc <= 0
    ):
        raise ValueError("Rayon invalide")

    if (
            isinstance(timeout_depth, bool)
            or not isinstance(timeout_depth, int)
            or timeout_depth < 0
    ):
        raise ValueError("Profondeur de timeout invalide")

    region_id = region_identifier(level, pixel)
    recorder = current_journal()
    region_started = perf_counter()
    initial_region = pixel >> (2 * (level - HEALPIX_LEVEL))

    recorder.record(
        "region_start",
        region=region_id,
        level=level,
        pixel=pixel,
        parent_pixel=pixel // 4 if level > HEALPIX_LEVEL else None,
        initial_region=initial_region,
        timeout_depth=timeout_depth
    )

    cache = region_directory(
        current_release(),
        level,
        radius_pc,
        limit
    )

    path = cache / f"pixel_{pixel:05d}.parquet"

    stars = load_cache(path, current_release().columns)

    recorder.record(
        "cache_lookup",
        region=region_id,
        path=relative_path(path),
        hit=stars is not None,
        rows=len(stars) if stars is not None else 0
    )

    if stars is not None and len(stars) < limit:

        validation_started = perf_counter()

        try:

            validate_region(
                stars,
                pixel,
                level,
                radius_pc,
                columns=current_release().columns
            )

            recorder.record(
                "validation",
                region=region_id,
                ok=True,
                rows=len(stars),
                duration_s=round(perf_counter() - validation_started, 6),
                source="cache"
            )

            recorder.record(
                "region_end",
                region=region_id,
                level=level,
                pixel=pixel,
                status="cache",
                rows=len(stars),
                cache_used=True,
                duration_s=round(perf_counter() - region_started, 6)
            )

            return stars, 0, 1

        except ScientificValidationError as error:

            recorder.record(
                "validation",
                region=region_id,
                ok=False,
                rows=len(stars),
                duration_s=round(perf_counter() - validation_started, 6),
                source="cache",
                error={"type": type(error).__name__, "message": str(error)[:300]}
            )

            print(
                f"Cache scientifiquement invalide : {error}",
                flush=True
            )

    if stars is None and not is_subdivided(path):

        recovered = recover_cached_subtree(
            pixel=pixel,
            level=level,
            radius_pc=radius_pc,
            limit=limit
        )

        if recovered is not None:
            recovered_stars, recovered_count = recovered

            print(
                f"SUBDIVISION RECUPEREE : "
                f"niveau {level}, pixel {pixel} | "
                f"{recovered_count} caches",
                flush=True
            )

            recorder.record(
                "cache_recovery",
                region=region_id,
                level=level,
                pixel=pixel,
                cached_regions=recovered_count,
                rows=len(recovered_stars)
            )

            recorder.record(
                "region_end",
                region=region_id,
                level=level,
                pixel=pixel,
                status="recovered",
                rows=len(recovered_stars),
                cache_used=True,
                cached_regions=recovered_count,
                duration_s=round(perf_counter() - region_started, 6)
            )

            return recovered_stars, 0, recovered_count

    try:

        if is_subdivided(path):
            raise RegionOverflowError(
                "Subdivision memorisee"
            )

        check_storage()

        factor = 2 ** (59 - 2 * level)

        lower_id = pixel * factor
        upper_id = (pixel + 1) * factor

        min_parallax = 1000 / radius_pc

        query = f"""
            SELECT TOP {int(limit)}
                {", ".join(current_release().columns)}
            FROM {current_release().source_table}
            WHERE source_id >= {lower_id}
                AND source_id < {upper_id}
                AND parallax >= {min_parallax}
                AND parallax_over_error >= 10
        """

        print(
            f"Telechargement niveau {level}, "
            f"region {pixel}...",
            flush=True
        )

        stars = execute_query(
            query,
            split_on_timeout=(
                    timeout_depth < MAX_TIMEOUT_SPLITS
                    and level < MAX_HEALPIX_LEVEL
            )
        )

        if len(stars) >= limit:
            raise RegionOverflowError(
                "Limite de sources atteinte"
            )


    except (RegionOverflowError, RegionTimeoutError) as error:

        timeout_split = isinstance(

            error,

            RegionTimeoutError

        )

        if level >= MAX_HEALPIX_LEVEL:

            recorder.record(
                "region_end",
                region=region_id,
                level=level,
                pixel=pixel,
                status="failed",
                rows=0,
                error={
                    "type": type(error).__name__,
                    "message": "subdivision maximale atteinte"
                },
                duration_s=round(perf_counter() - region_started, 6)
            )

            raise RuntimeError(
                f"Subdivision maximale atteinte : "
                f"niveau {level}, pixel {pixel}"
            )

        marker_before = is_subdivided(path)

        if marker_before:

            print(
                f"SUBDIVISION EN CACHE : "
                f"niveau {level}, pixel {pixel}",
                flush=True
            )

        else:

            if not timeout_split:
                mark_subdivided(path)

            print(
                f"SUBDIVISION : niveau {level}, "
                f"pixel {pixel} -> 4 sous-regions",
                flush=True
            )

        recorder.record(
            "subdivision",
            region=region_id,
            level=level,
            pixel=pixel,
            reason=(
                "timeout"
                if timeout_split
                else ("marker" if marker_before else "overflow")
            ),
            marker_present=is_subdivided(path),
            error_type=type(error).__name__,
            limit=limit
        )

        children = []
        downloaded = 0
        cached = 0

        for child in range(4):

            data, d, c = fetch_region(
                pixel=4 * pixel + child,
                level=level + 1,
                radius_pc=radius_pc,
                limit=limit,
                timeout_depth = timeout_depth + int(timeout_split)
            )

            children.append(data)
            downloaded += d
            cached += c

        combined = pd.concat(
            children,
            ignore_index=True
        )

        if combined["source_id"].duplicated().any():
            raise RuntimeError(
                "Sources dupliquees apres subdivision"
            )

        validate_region(
            combined,
            pixel,
            level,
            radius_pc,
            columns=current_release().columns
        )

        recorder.record(
            "region_end",
            region=region_id,
            level=level,
            pixel=pixel,
            status="subdivided",
            rows=len(combined),
            cache_used=cached > 0,
            downloaded_regions=downloaded,
            cached_regions=cached,
            duration_s=round(perf_counter() - region_started, 6)
        )

        return combined, downloaded, cached

    validation_started = perf_counter()

    validate_region(
        stars,
        pixel,
        level,
        radius_pc,
        columns=current_release().columns
    )

    recorder.record(
        "validation",
        region=region_id,
        ok=True,
        rows=len(stars),
        duration_s=round(perf_counter() - validation_started, 6),
        source="network"
    )

    write_started = perf_counter()

    save_cache(stars, path)

    write_s = perf_counter() - write_started

    stored_bytes = None
    digest = None

    if Path(path).is_file():

        stored_bytes = Path(path).stat().st_size
        digest = sha256_file(path)

    recorder.record(
        "write",
        region=region_id,
        path=relative_path(path),
        bytes=stored_bytes,
        rows=len(stars),
        sha256=digest,
        duration_s=round(write_s, 6)
    )

    recorder.record(
        "region_end",
        region=region_id,
        level=level,
        pixel=pixel,
        status="downloaded",
        rows=len(stars),
        cache_used=False,
        stored_bytes=stored_bytes,
        duration_s=round(perf_counter() - region_started, 6)
    )

    return stars, 1, 0

def _fetch_nearby_stars(
    limit=10000,
    radius_pc=100,
    full_sky=False
):

    level = HEALPIX_LEVEL
    total_pixels = 12 * 4**level

    if full_sky:

        pixels = list(range(total_pixels))

    else:

        pixels = [
            i * total_pixels // TEST_PIXELS
            for i in range(TEST_PIXELS)
        ]

    results = []

    downloaded = 0
    cached = 0
    total_sources = 0

    network_time = 0.0
    network_regions = 0
    network_sources = 0
    mixed_time = 0.0
    mixed_regions = 0

    start = perf_counter()

    print(f"\n=== ACQUISITION GAIA {current_release().name} ===")
    print(f"Rayon de selection : {radius_pc} pc")
    print(f"Niveau HEALPix initial : {level}")
    print(f"Regions a traiter : {len(pixels)}")
    print(f"Ciel entier : {full_sky}\n")

    current_journal().record(
        "session_plan",
        regions=len(pixels),
        radius_pc=radius_pc,
        limit=limit,
        full_sky=full_sky,
        healpix_level=level,
        initial_pixels=pixels
    )

    for i, pixel in enumerate(pixels):

        region_start = perf_counter()

        stars, d, c = fetch_region(
            pixel=pixel,
            level=level,
            radius_pc=radius_pc,
            limit=limit
        )

        region_time = perf_counter() - region_start

        downloaded += d
        cached += c

        if d == 0:

            status = "CACHE"

        elif c == 0:

            status = "TELECHARGE"

            network_time += region_time
            network_regions += 1
            network_sources += len(stars)


        else:

            status = "MIXTE"

            mixed_time += region_time

            mixed_regions += 1

        results.append(stars)
        total_sources += len(stars)

        completed = i + 1

        progress = completed / len(pixels)

        elapsed = perf_counter() - start

        if completed == len(pixels):

            eta = "0s"


        elif network_regions + mixed_regions > 0:

            mean_time = (

                    (network_time + mixed_time)

                    / (network_regions + mixed_regions)

            )

            remaining = (
                mean_time
                * (len(pixels) - completed)
            )

            eta = (
                f"~{int(remaining // 60)}min "
                f"{int(remaining % 60)}s"
            )

        else:

            eta = "Calcul en cours"

        if network_time > 0:

            speed = (
                network_sources / network_time
            )

            speed_text = f"{speed:.0f} sources/s"

        else:

            speed_text = "N/A"

        filled = int(progress * 30)

        bar = (
            "#" * filled
            + "-" * (30 - filled)
        )

        print(
            f"[{bar}] "
            f"{progress * 100:5.1f}% | "
            f"{completed}/{len(pixels)} | "
            f"{status} | "
            f"+{len(stars)} sources | "
            f"Total : {total_sources} | "
            f"{region_time:.2f}s | "
            f"Restant : {eta} | "
            f"Debit : {speed_text}",
            flush=True
        )

    catalogue = pd.concat(
        results,
        ignore_index=True
    )

    if catalogue["source_id"].duplicated().any():

        raise RuntimeError(
            "Sources dupliquees dans le catalogue"
        )

    print("\n=== BILAN FINAL ===")

    print(f"Sources : {total_sources}")
    print(f"Regions initiales : {len(pixels)}")
    print(f"Regions telechargees : {downloaded}")
    print(f"Regions en cache : {cached}")
    print(f"Duree : {perf_counter() - start:.2f}s")

    print(
        f"Stockage : "
        f"{get_storage_size() / 1024**2:.2f} Mio"
    )

    return catalogue

def fetch_nearby_stars(
    limit=10000,
    radius_pc=100,
    full_sky=False,
    release=None
):

    global CIRCUIT

    CIRCUIT = CircuitBreaker()

    budget = RequestBudget(
        MAX_ACQUISITION_REQUESTS
    )

    token = ACTIVE_REQUEST_BUDGET.set(budget)

    active_release = release if release is not None else current_release()

    release_token = ACTIVE_RELEASE.set(active_release)

    # Journalisation active par defaut, y compris quand la release est
    # implicite : une acquisition reelle doit laisser une trace. L'isolation
    # des tests passe par GAIA_JOURNAL=0, pas par l'absence de release.
    journal = open_journal(
        release,
        meta={
            "parameters": {
                "radius_pc": radius_pc,
                "limit": limit,
                "full_sky": full_sky,
                "parallax_min_mas": 1000 / radius_pc,
                "parallax_over_error_min": 10
            },
            "command": " ".join(sys.argv)
        }
    )

    journal_token = ACTIVE_JOURNAL.set(journal)

    session_started = perf_counter()
    result = None
    failure = None

    try:

        result = _fetch_nearby_stars(
            limit=limit,
            radius_pc=radius_pc,
            full_sky=full_sky
        )

        return result

    except BaseException as error:

        failure = error
        raise

    finally:

        try:

            journal.close(
                duration_s=round(perf_counter() - session_started, 6),
                sources=len(result) if result is not None else None,
                http_attempts=budget.used,
                max_requests=budget.maximum,
                final_status="ok" if failure is None else "failed",
                **(
                    {}
                    if failure is None
                    else {
                        "error": {
                            "type": type(failure).__name__,
                            "message": str(failure)[:500]
                        }
                    }
                )
            )

        except Exception:

            # Une panne du journal ne doit jamais masquer le resultat.
            pass

        ACTIVE_JOURNAL.reset(journal_token)
        ACTIVE_REQUEST_BUDGET.reset(token)
        ACTIVE_RELEASE.reset(release_token)

        print(
            f"Tentatives HTTP : "
            f"{budget.used}/{budget.maximum}",
            flush=True
        )
