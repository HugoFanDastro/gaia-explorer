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
    for attempt in range(1, MAX_RETRIES + 1):

        budget = ACTIVE_REQUEST_BUDGET.get()

        if budget is not None:
            budget.ensure_available()

        CIRCUIT.before_request()

        if budget is not None:
            budget.consume()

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

            try:

                response.raise_for_status()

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

            stars = parse_tap_response(content)

            CIRCUIT.record_success()

            return stars

        except RegionOverflowError:

            CIRCUIT.record_success()

            raise

        except ServerUnavailableError:

            raise

        except ResponseTooLargeError:

            raise

        except TAPQueryError:

            CIRCUIT.record_success()

            raise

        except TAPProtocolError:

            CIRCUIT.record_failure()

            raise

        except requests.exceptions.ReadTimeout as error:

            CIRCUIT.record_failure()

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

            sleep(RETRY_DELAY * attempt)

        except requests.exceptions.RequestException as error:

            CIRCUIT.record_failure()

            print(
                f"Erreur reseau "
                f"{attempt}/{MAX_RETRIES} : {error}",
                flush=True
            )

            if attempt == MAX_RETRIES:

                raise

            sleep(RETRY_DELAY * attempt)

        except Exception as error:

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

            return stars, 0, 1

        except ScientificValidationError as error:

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
            raise RuntimeError(
                f"Subdivision maximale atteinte : "
                f"niveau {level}, pixel {pixel}"
            )

        if is_subdivided(path):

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

        return combined, downloaded, cached

    validate_region(
        stars,
        pixel,
        level,
        radius_pc,
        columns=current_release().columns
    )

    save_cache(stars, path)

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

    release_token = ACTIVE_RELEASE.set(
        release if release is not None else current_release()
    )

    try:

        return _fetch_nearby_stars(
            limit=limit,
            radius_pc=radius_pc,
            full_sky=full_sky
        )

    finally:

        ACTIVE_REQUEST_BUDGET.reset(token)
        ACTIVE_RELEASE.reset(release_token)

        print(
            f"Tentatives HTTP : "
            f"{budget.used}/{budget.maximum}",
            flush=True
        )
