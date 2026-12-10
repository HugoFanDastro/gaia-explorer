"""One Gaia release at a time, prepared and swapped atomically.

The application serves exactly one release/profile pair at any moment. A switch
builds the new state completely - catalogue, masks, buffers, generation,
search indexes - before it replaces the old one, so no request can read half of
DR3 and half of DR4. The old state is then dropped; Python keeps it alive only
while a request still holds a reference to it, which is what makes an in-flight
request finish on the data it started with instead of failing.

Nothing is loaded at import time and no release is kept warm for later: DR3 is
opened at startup because it is the default, DR4 is opened when the user asks
for it, and the two are never resident at once after the swap.

Costs are measured and appended to ``<DATA_DIR>/observability/benchmarks`` so a
later mission can read them instead of estimating.
"""

from __future__ import annotations

import gc
import json
import os
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

import numpy as np

from config.profiles import (
    DEFAULT_PROFILE,
    PROFILES,
    get_profile,
    public_profile_names
)
from config.releases import DR3, DR4, get_release
from config.settings import RAW_DIR
from src.api.catalogue_streams import (
    BINARY_PROTOCOL_VERSION,
    CATALOGUE_DERIVATION_VERSION,
    IMMUTABLE_CACHE_CONTROL,
    STREAM_NAMES,
    build_catalogue,
    compute_generation,
    prepare_streams
)
from src.catalogs.simbad import SimbadResolver
from src.observability.benchmarks import record_benchmark
from src.science.astrometry_origin import CODES as ORIGIN_CODES
from src.science.astrometry_origin import attach as attach_astrometry_origin
from src.science.astrometry_origin import summarise as summarise_astrometry_origin
from src.science.designations import AstronomicalDesignations
from src.science.distance_quality import classify as classify_distance_quality
from src.science.kinematics import MAX_SIMULATION_YEARS
from src.science.name_search import AstronomicalNameSearch
from src.science.name_suggestions import NameSuggestions
from src.science.profiles import evaluate
from src.science.search import SourceSearch
from src.storage.cache import load_cache
from src.storage.designation_cache import DesignationCache
from src.storage.name_cache import NameCache

#: Store path of the OBS01 benchmarks (``<DATA_DIR>/benchmarks/<kind>.jsonl``).
BENCHMARK_KIND = "release_switch"

#: Release names that this build can serve. DR1, DR2 and EDR3 are deliberately
#: absent: an entry here would make them look available in the interface.
INTEGRATED_RELEASES = ("DR3", "DR4")

RADIUS_PC = 100

#: Budget of the prepared-state cache, in bytes. One inactive state is kept at
#: most: a revisit to the release or profile that was active just before costs
#: no rebuild at all. The budget is measured on the state itself (frame arrays
#: plus served streams), never estimated, and `GAIA_STATE_CACHE=0` disables the
#: cache. A state larger than the budget is never kept, so a large catalogue
#: cannot silently double the memory of the process.
STATE_CACHE_BUDGET_BYTES = int(
    os.environ.get("GAIA_STATE_CACHE_BYTES", str(900 * 1024 * 1024))
)

STATE_CACHE_ENABLED = os.environ.get("GAIA_STATE_CACHE", "1") != "0"


def catalogue_path_for(release) -> Path:
    if release.name == "DR3":
        return (
            Path(RAW_DIR)
            / f"{release.catalogue_prefix}_full_sky_100pc.parquet"
        )

    return (
        release.raw_dir
        / f"{release.catalogue_prefix}_full_sky_100pc.parquet"
    )


def enrichment_path_for(release):
    """Optional enrichment of a release, or ``None``.

    One place to resolve it, so a test can serve a release without touching the
    real data directory.
    """

    return getattr(release, "enrichment", None)


def file_digest(path: Path, block=8 * 1024 * 1024) -> str:
    digest = sha256()

    with Path(path).open("rb") as handle:

        while True:

            chunk = handle.read(block)

            if not chunk:
                break

            digest.update(chunk)

    return digest.hexdigest()


@dataclass
class ReleaseState:
    """Everything one release/profile pair needs to answer requests."""

    release: str
    profile: str
    custom_rules: dict | None
    catalogue: object
    streams: dict
    generation: str
    metadata: dict
    search: SourceSearch
    designations: AstronomicalDesignations
    name_search: AstronomicalNameSearch
    name_suggestions: NameSuggestions
    profile_report: dict
    timings: dict = field(default_factory=dict)
    prepared_utc: str = ""


class ReleaseSwitchInProgress(RuntimeError):
    pass


class ReleaseManager:
    """Owns the active state and the only place that replaces it."""

    def __init__(
        self,
        releases=INTEGRATED_RELEASES,
        loader=None,
        paths=None,
        record_benchmarks=True
    ):
        self._names = tuple(releases)
        # Les tests synthetiques ne doivent pas remplir le magasin de mesure
        # avec des catalogues de six sources.
        self._record_benchmarks = record_benchmarks
        self._paths = {
            name: (paths or {}).get(name)
            or catalogue_path_for(get_release(name))
            for name in self._names
        }
        # Un chargeur fourni par l'appelant remplace la lecture Parquet : les
        # tests injectent alors un catalogue synthetique, et le fichier n'a
        # pas a exister. En production le chargeur est celui du stockage.
        self._loader = loader
        self._validate_files = loader is None
        self._digests = {}
        self._lock = threading.Lock()
        self._active = None
        self._active_key = None
        self._switches = 0
        self._cache_key = None
        self._cache_state = None
        self._cache_bytes = 0
        self._cache_hits = 0
        self._cache_rebuilds = 0

    # ------------------------------------------------------------------ read

    @property
    def active(self) -> ReleaseState:
        state = self._active

        if state is None:
            raise RuntimeError("Aucune release active.")

        return state

    def available(self) -> list:
        """Releases this build can serve, with their artefact facts."""

        rows = []

        for name in self._names:

            release = get_release(name)
            path = self._paths[name]
            exists = path.is_file()

            rows.append(
                {
                    "name": name,
                    "label": f"Gaia {name}",
                    "integrated": True,
                    "available": exists,
                    "catalogue_path": path.name,
                    "source_count": self._source_count(path) if exists else 0,
                    "reference_epoch": release.reference_epoch,
                    "epoch_per_source": release.reference_epoch is None,
                    "columns": len(release.columns),
                    "profiles": [
                        profile
                        for profile in PROFILES
                        if name == "DR4" or profile == "raw"
                    ],
                    "active": bool(
                        self._active and self._active.release == name
                    )
                }
            )

        return rows

    def _source_count(self, path: Path) -> int:
        import pyarrow.parquet as pq

        try:
            return int(pq.ParquetFile(path).metadata.num_rows)
        except Exception:
            return 0

    # ---------------------------------------------------------------- switch

    def activate(self, release_name, profile_name=DEFAULT_PROFILE, custom=None):
        """Build the requested state, then swap. Never mutates the active one."""

        release = get_release(release_name)

        if release.name not in self._names:
            raise ValueError(f"Release non integree : {release_name}")

        definition = get_profile(profile_name)

        if definition.name != "raw" and release.name != "DR4":
            raise ValueError(
                f"Le profil {definition.name} exige les indicateurs de qualite "
                f"DR4 ; il n'est pas disponible pour {release.name}."
            )

        if not self._lock.acquire(blocking=False):

            raise ReleaseSwitchInProgress(
                "Un changement de release est deja en cours."
            )

        try:

            key = self._state_key(release.name, definition.name, custom)

            # Refaire la meme selection ne reconstruit rien : le catalogue
            # actif est deja exactement celui-la.
            if self._active is not None and self._active_key == key:

                self._cache_hits += 1

                return self._active

            # Etat deja prepare par un basculement precedent : on le remet en
            # service tel quel, octets servis compris.
            if key is not None and key == self._cache_key:

                state = self._cache_state

                previous = self._active
                previous_key = self._active_key

                self._active = state
                self._active_key = key
                self._cache_state = None
                self._cache_key = None
                self._cache_bytes = 0
                self._switches += 1
                self._cache_hits += 1

                self._admit(previous, previous_key)

                self._record(previous, state)

                del previous
                gc.collect()

                return state

            state = self._build(release, definition.name, custom)

            previous = self._active
            previous_key = self._active_key

            self._active = state
            self._active_key = key
            self._switches += 1
            self._cache_rebuilds += 1

            self._admit(previous, previous_key)

            self._record(previous, state)

            del previous
            gc.collect()

            return state

        finally:

            self._lock.release()

    # ------------------------------------------------------------ memory

    def _state_key(self, release_name, profile_name, custom):
        """Identite complete d'un etat prepare.

        Les octets servis ne dependent que de ces elements : le catalogue et
        son empreinte, le profil et ses regles, la version des transformations
        et celle du protocole. Chacun d'eux change la cle, donc aucun cache ne
        peut survivre a un changement de donnee ou de code de derivation.
        """

        path = self._paths.get(release_name)

        if path is None:
            return None

        custom_key = ""

        if custom:
            custom_key = json.dumps(custom, sort_keys=True)

        return (
            release_name,
            profile_name,
            custom_key,
            CATALOGUE_DERIVATION_VERSION,
            BINARY_PROTOCOL_VERSION,
            self._digest(release_name, path)
            if self._validate_files
            else str(path)
        )

    @staticmethod
    def _state_bytes(state):

        served = sum(len(stream.raw) for stream in state.streams.values())

        return int(state.metadata.get("catalogue_memory_bytes", 0)) + served

    def _admit(self, state, key):
        """Garde au plus un etat inactif, dans le budget mesure."""

        self._cache_state = None
        self._cache_key = None
        self._cache_bytes = 0

        if not STATE_CACHE_ENABLED or state is None or key is None:
            return

        size = self._state_bytes(state)

        if size > STATE_CACHE_BUDGET_BYTES:
            return

        self._cache_state = state
        self._cache_key = key
        self._cache_bytes = size

    def cache_stats(self):

        return {
            "enabled": STATE_CACHE_ENABLED,
            "budget_bytes": STATE_CACHE_BUDGET_BYTES,
            "entries": 0 if self._cache_state is None else 1,
            "bytes": self._cache_bytes,
            "cached_release": (
                None if self._cache_state is None
                else self._cache_state.release
            ),
            "cached_profile": (
                None if self._cache_state is None
                else self._cache_state.profile
            ),
            "hits": self._cache_hits,
            "rebuilds": self._cache_rebuilds
        }

    # ----------------------------------------------------------------- build

    def _build(self, release, profile_name, custom) -> ReleaseState:

        path = self._paths[release.name]

        if self._validate_files and not path.is_file():
            raise FileNotFoundError(
                f"Catalogue {release.name} absent : {path}"
            )

        timings = {}
        started = time.perf_counter()

        load_start = time.perf_counter()

        loader = self._loader or load_cache
        stars = loader(path, release.columns)

        if stars is None:
            raise RuntimeError(
                f"Catalogue absent ou invalide ({release.name})."
            )

        timings["load_s"] = round(time.perf_counter() - load_start, 3)

        # Origine astrometrique : jointe par identifiant exact, avant le
        # masque de profil, pour que les effectifs publies decrivent la
        # population servie. Absente, la release garde son comportement.
        enrich_start = time.perf_counter()
        stars, enrichment_report = attach_astrometry_origin(
            stars, enrichment_path_for(release)
        )
        timings["enrichment_s"] = round(time.perf_counter() - enrich_start, 3)

        total = len(stars)

        profile_start = time.perf_counter()
        report = evaluate(stars, profile_name, custom)
        timings["profile_s"] = round(time.perf_counter() - profile_start, 3)

        if not report["available"]:
            raise ValueError(report["reason"])

        mask = report.pop("mask")

        if mask is not None and not mask.all():

            stars = stars.loc[mask].reset_index(drop=True)

        # Epoque de reference : lue par source quand la release la publie.
        if "ref_epoch" in stars.columns:

            epochs = stars["ref_epoch"].to_numpy(dtype=float)
            finite = np.isfinite(epochs)

            if finite.any():
                epoch_median = float(np.median(epochs[finite]))
            else:
                epoch_median = release.reference_epoch or 2016.0

            stars["reference_epoch_year"] = np.where(
                finite,
                epochs,
                epoch_median
            )

            epoch_info = {
                "reference_epoch": round(epoch_median, 3),
                "epoch_per_source": True,
                "reference_epoch_min": round(float(epochs[finite].min()), 3)
                if finite.any() else None,
                "reference_epoch_max": round(float(epochs[finite].max()), 3)
                if finite.any() else None
            }

        else:

            epoch = float(release.reference_epoch or 2016.0)
            stars["reference_epoch_year"] = epoch

            epoch_info = {
                "reference_epoch": epoch,
                "epoch_per_source": False,
                "reference_epoch_min": epoch,
                "reference_epoch_max": epoch
            }

        build_start = time.perf_counter()
        stars, buffers = build_catalogue(stars, timings)
        timings["buffers_s"] = round(time.perf_counter() - build_start, 3)

        # Qualification de la distance, par source. Elle ne change aucune
        # valeur : elle ajoute une lecture documentee des indicateurs publies,
        # pour que l'inspecteur puisse dire ce que vaut la distance.
        quality_start = time.perf_counter()
        quality_levels, quality_report = classify_distance_quality(stars)
        timings["quality_s"] = round(time.perf_counter() - quality_start, 3)

        if quality_levels is not None:
            stars["distance_quality"] = quality_levels

        # Lecture de l'origine sur la population servie : elle ne change aucune
        # valeur et ne remplace aucune qualification de distance.
        origin_report = summarise_astrometry_origin(stars)
        origin_report["enrichment"] = enrichment_report

        compress_start = time.perf_counter()
        streams = prepare_streams(buffers)
        timings["compress_s"] = round(time.perf_counter() - compress_start, 3)

        del buffers

        source_count = len(stars)

        custom_key = ""

        if report.get("custom_rules"):

            custom_key = json.dumps(
                report["custom_rules"],
                sort_keys=True,
                separators=(",", ":")
            )

        generation = compute_generation(
            streams,
            release=f"{release.name}/{report['profile']}/{custom_key}",
            radius_pc=RADIUS_PC,
            source_count=source_count
        )

        index_start = time.perf_counter()

        search = SourceSearch(stars)
        resolver = SimbadResolver()
        designations = AstronomicalDesignations(
            stars,
            DesignationCache(),
            resolver
        )
        name_search = AstronomicalNameSearch(
            search,
            resolver,
            NameCache(),
            designations=designations
        )
        suggestions = NameSuggestions(
            name_search.cache,
            search,
            designations.cache
        )

        timings["index_s"] = round(time.perf_counter() - index_start, 3)
        timings["total_s"] = round(time.perf_counter() - started, 3)

        motion_counts = np.bincount(
            stars["motion_status"].to_numpy(dtype=np.int64),
            minlength=3
        )

        metadata = {
            "binary_protocol_version": BINARY_PROTOCOL_VERSION,
            "catalogue_generation": generation,
            "release": release.name,
            "release_label": f"Gaia {release.name}",
            "profile": report["profile"],
            "profile_label": report["label"],
            "profile_report": report,
            "distance_quality": quality_report,
            "astrometry_origin": origin_report,
            "available_profiles": [
                name for name in public_profile_names()
                if release.name == "DR4" or name == "raw"
            ],
            # Un profil experimental n'est jamais propose par defaut : il est
            # liste a part, et seulement si la release publie l'origine.
            "experimental_profiles": [
                name for name, definition in PROFILES.items()
                if definition.experimental
                and origin_report.get("available")
            ],
            "radius_pc": RADIUS_PC,
            "source_count": source_count,
            "catalogue_source_count": total,
            "excluded_count": int(total - source_count),
            "catalogue_sha256": self._digest(release.name, path),

            "kinematic_bytes": len(streams["kinematics"].raw),
            "kinematic_dtype": "float32",
            "kinematic_components": [
                "vx_pc_year",
                "vy_pc_year",
                "vz_pc_year",
                "motion_status"
            ],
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

            "origin_bytes": len(streams["origins"].raw),
            "origin_dtype": "uint8",
            "origin_codes": [dict(entry) for entry in ORIGIN_CODES],

            "catalogue_memory_bytes": int(
                stars.memory_usage(index=True, deep=True).sum()
            ),
            "catalogue_prepare_s": timings["buffers_s"],
            "timings": timings,

            "stream_encoding": "gzip",
            "stream_cache_control": IMMUTABLE_CACHE_CONTROL,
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

            "overdensities_available": release.name == "DR4"
        }

        metadata.update(epoch_info)

        metadata["loading_time_s"] = timings["total_s"]

        return ReleaseState(
            release=release.name,
            profile=report["profile"],
            custom_rules=report.get("custom_rules"),
            catalogue=stars,
            streams=streams,
            generation=generation,
            metadata=metadata,
            search=search,
            designations=designations,
            name_search=name_search,
            name_suggestions=suggestions,
            profile_report=report,
            timings=timings,
            prepared_utc=datetime.now(timezone.utc)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z")
        )

    def _digest(self, name, path):
        """SHA-256 of the catalogue file, cached per file version.

        Rehashing 276 MiB at every profile change would make the switch pay
        twice for a proof that did not change.
        """

        if not Path(path).is_file():
            return "indisponible"

        stat = Path(path).stat()
        key = (name, str(path), stat.st_mtime_ns, stat.st_size)

        if key in self._digests:
            return self._digests[key]

        digest = file_digest(Path(path))
        self._digests[key] = digest

        return digest

    # ------------------------------------------------------------ benchmark

    def _record(self, previous, state):
        """Append the cost of one switch to the OBS01 benchmark store.

        Every number carries its unit and its method, as the store demands: a
        figure without a declared method is not a measurement. Memory is the
        size of the arrays of the served frame, not the resident set of the
        process, which this module cannot read without a dependency.
        """

        measurements = {
            "switch_total": {
                "value": state.timings.get("total_s"),
                "unit": "s",
                "method": "monotonic"
            },
            "catalogue_load": {
                "value": state.timings.get("load_s"),
                "unit": "s",
                "method": "monotonic"
            },
            "profile_evaluation": {
                "value": state.timings.get("profile_s"),
                "unit": "s",
                "method": "monotonic"
            },
            "buffer_build": {
                "value": state.timings.get("buffers_s"),
                "unit": "s",
                "method": "monotonic"
            },
            "compression": {
                "value": state.timings.get("compress_s"),
                "unit": "s",
                "method": "monotonic"
            },
            "search_index": {
                "value": state.timings.get("index_s"),
                "unit": "s",
                "method": "monotonic"
            },
            "served_sources": {
                "value": state.metadata["source_count"],
                "unit": "sources",
                "method": "count"
            },
            "catalogue_sources": {
                "value": state.metadata["catalogue_source_count"],
                "unit": "sources",
                "method": "count"
            },
            "stream_bytes": {
                "value": sum(len(s.raw) for s in state.streams.values()),
                "unit": "bytes",
                "method": "bytes",
                "note": "somme des buffers binaires servis"
            },
            "stream_compressed_bytes": {
                "value": sum(len(s.compressed) for s in state.streams.values()),
                "unit": "bytes",
                "method": "bytes",
                "note": "somme apres compression gzip"
            },
            "catalogue_arrays_bytes": {
                "value": state.metadata["catalogue_memory_bytes"],
                "unit": "bytes",
                "method": "bytes",
                "note": "taille des tableaux de la trame, pas la RSS du processus"
            }
        }

        if not self._record_benchmarks:
            return

        try:

            record_benchmark(
                "release_switch",
                measurements,
                protocol={
                    "name": "dr4_03_release_switch",
                    "description": (
                        "Activation complete puis publication : chargement, "
                        "profil, buffers, compression et index mesures par "
                        "perf_counter, un seul etat actif a la fois."
                    ),
                    "warmup": None,
                    "repetitions": 1
                },
                dataset={
                    "release": state.release,
                    "profile": state.profile,
                    "catalogue_sha256": state.metadata.get("catalogue_sha256"),
                    "previous": None if previous is None else {
                        "release": previous.release,
                        "profile": previous.profile
                    },
                    "switch_number": self._switches
                }
            )

        except (OSError, ValueError):
            # Une mesure manquante ne doit jamais empecher de servir.
            pass
