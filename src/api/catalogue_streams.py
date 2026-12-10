"""Binary catalogue streams, prepared once per catalogue generation.

The five buffers are the only large payload of the application. They are
derived from the Parquet catalogue once at startup, compressed once, hashed
once, and then served as immutable resources addressed by a generation id
derived from their own content. Nothing in this module runs per request: a
request copies a byte string that already exists.

Integrity rules kept from the uncompressed transport:

- a generation id is derived from the SHA-256 of every stream, so two
  catalogues (or two derivations) can never share an address;
- the SHA-256 of each *decompressed* stream is published in the metadata, so a
  client can prove that what it decoded is exactly what the server derived;
- the byte length of every stream is still declared and checked.

Compression is lossless gzip of the same little-endian bytes: no precision is
reduced, no source is dropped and the binary protocol version is unchanged.
"""

import gzip
import hashlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np

from src.science.astrometry_origin import CODES as ORIGIN_CODES
from src.science.astrometry_origin import encode as encode_origin
from src.science.coordinates import compute_coordinates
from src.science.kinematics import compute_kinematics
from src.science.photometry import (
    compute_photometry,
    compute_stellar_colors
)

BINARY_PROTOCOL_VERSION = 1

# Version of the derivation itself. Bump it when a change to the science code
# modifies the served bytes while the protocol layout stays the same; the
# generation id below then changes too, and every client cache is invalidated.
CATALOGUE_DERIVATION_VERSION = 2

#: Level chosen by measurement (DR4-08), on the real DR4 buffers:
#:
#: | level | positions 22.4 MB | kinematics 22.4 MB |
#: | ---: | --- | --- |
#: | 1 | 0.35 s, 23.77 MB | 0.29 s, 23.64 MB |
#: | 3 | 0.50 s, 20.39 MB | 0.69 s, 20.96 MB |
#: | 6 | 0.72 s, 20.39 MB | 0.78 s, 20.96 MB |
#:
#: Level 3 produces the same bytes as level 6 with about 30 % less CPU, and
#: level 1 saves another 30 % of CPU for 17 % more bytes. The switch is bound by
#: the slowest stream, so level 3 is the best compromise; the streams are
#: compressed in parallel.
COMPRESSION_LEVEL = 3

#: Private browser cache: the URL carries the generation, so the bytes for a
#: given URL can never change. Seven days matches a catalogue that is rebuilt
#: rarely; a new generation changes the URL and bypasses this entry.
IMMUTABLE_CACHE_CONTROL = "private, max-age=604800, immutable"

STREAM_NAMES = (
    "positions",
    "colors",
    "magnitudes",
    "kinematics",
    "scientific",
    "origins"
)

#: Bytes per source, in the order the streams are declared.
STREAM_STRIDE = {
    "positions": 12,
    "colors": 3,
    "magnitudes": 4,
    "kinematics": 16,
    "scientific": 20,
    "origins": 1
}

#: Streams whose bytes are uint8 rather than float32.
BYTE_STREAMS = ("colors", "origins")

#: Streams the first frame needs: geometry plus point brightness.
FIRST_FRAME_STREAMS = ("positions", "colors", "magnitudes")

#: Streams only the scientific tools read. They are fetched after the first
#: frame and validated before any tool is wired to them.
DEFERRED_STREAMS = ("kinematics", "scientific", "origins")


@dataclass(frozen=True)
class PreparedStream:
    """One buffer, its compressed form and its content identity."""

    name: str
    raw: bytes
    compressed: bytes
    content_sha256: str

    @property
    def etag(self):
        return self.content_sha256[:32]


def build_catalogue(stars, timings=None):
    """Derive coordinates, photometry and kinematics, then the five buffers.

    The input frame is not modified. Returns the enriched catalogue (the
    search, detail and ranking routes read its columns) and one contiguous
    NumPy array per stream. The checks that the previous inline code performed
    are unchanged: coordinate count, finite positions, finite velocities.

    When a ``timings`` dict is given, the derivation cost (coordinates,
    photometry, kinematics) is written to ``derive_s`` and the array packing to
    ``pack_s``, so a switch can be read phase by phase instead of as one block.
    """

    import time as _time

    source_count = len(stars)

    derive_start = _time.perf_counter()

    enriched = compute_coordinates(stars)

    if len(enriched) != source_count:
        raise RuntimeError(
            "Certaines sources ont des coordonnees invalides."
        )

    enriched = compute_photometry(enriched)

    enriched = enriched.reset_index(drop=True)

    positions = np.ascontiguousarray(
        enriched[["x", "y", "z"]].to_numpy(),
        dtype="<f4"
    )

    if not np.isfinite(positions).all():
        raise RuntimeError("Positions non finies.")

    colors = compute_stellar_colors(
        enriched["bp_rp"].to_numpy()
    )

    magnitudes = np.ascontiguousarray(
        enriched["absolute_g_mag"].to_numpy(),
        dtype="<f4"
    )

    enriched = compute_kinematics(enriched)

    motion_status = enriched[
        "motion_status"
    ].to_numpy(dtype=np.uint8)

    velocities = enriched[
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

    if timings is not None:
        timings["derive_s"] = round(
            _time.perf_counter() - derive_start,
            3
        )

        pack_start = _time.perf_counter()

    kinematics = np.ascontiguousarray(
        np.column_stack([
            velocities,
            motion_status
        ]),
        dtype="<f4"
    )

    scientific = np.ascontiguousarray(
        np.column_stack([

            enriched["distance_pc"].to_numpy(),

            enriched["bp_rp"].to_numpy(),

            (
                    enriched["parallax"] /
                    enriched["parallax_error"]
            ).to_numpy(),

            (
                    np.isfinite(enriched["pmra"]) &
                    np.isfinite(enriched["pmdec"])
            ).to_numpy(),

            np.isfinite(
                enriched["radial_velocity"]
            ).to_numpy()

        ]),
        dtype="<f4"
    )

    # Origine astrometrique : un octet par source, pour le filtre du
    # navigateur. Absente d'une release qui ne la publie pas, le flux vaut
    # alors zero partout et l'interface annonce "origine inconnue".
    origins = encode_origin(enriched)

    buffers = {
        "positions": positions,
        "colors": colors,
        "magnitudes": magnitudes,
        "kinematics": kinematics,
        "scientific": scientific,
        "origins": origins
    }

    if timings is not None:
        timings["pack_s"] = round(_time.perf_counter() - pack_start, 3)

    for name, array in buffers.items():

        expected = source_count * STREAM_STRIDE[name]

        if array.nbytes != expected:
            raise RuntimeError(
                f"Taille de flux incoherente : {name}."
            )

        expected_dtype = (
            np.dtype(np.uint8)
            if name in BYTE_STREAMS
            else np.dtype("<f4")
        )

        if array.dtype != expected_dtype:
            raise RuntimeError(
                f"Type de flux incoherente : {name}."
            )

    return enriched, buffers


def prepare_streams(buffers, level=COMPRESSION_LEVEL):
    """Serialise, compress and hash every buffer, once.

    ``gzip.compress`` writes no timestamp, so the same input always produces
    the same bytes: the served payload is reproducible and can be compared
    between two processes.
    """

    missing = [
        name for name in STREAM_NAMES
        if name not in buffers
    ]

    if missing:
        raise RuntimeError(
            "Flux binaires absents : " + ", ".join(missing)
        )

    def prepare(name):

        raw = np.ascontiguousarray(buffers[name]).tobytes()

        return PreparedStream(
            name=name,
            raw=raw,
            compressed=gzip.compress(
                raw,
                compresslevel=level,
                mtime=0
            ),
            content_sha256=hashlib.sha256(raw).hexdigest()
        )

    # Compressing five buffers one after another costs several seconds of
    # single-threaded startup; zlib releases the GIL, so this is parallel.
    with ThreadPoolExecutor(
        max_workers=min(len(STREAM_NAMES), 6)
    ) as pool:
        prepared = list(pool.map(prepare, STREAM_NAMES))

    return {stream.name: stream for stream in prepared}


def compute_generation(
    streams,
    *,
    release,
    radius_pc,
    source_count
):
    """The cache address of this exact catalogue payload.

    It changes when a single served byte changes (a new catalogue, a new
    derivation) and when the protocol or derivation version changes, and it is
    stable across restarts otherwise, which is what makes the browser cache
    useful. Exactly 32 lowercase hex characters, the format the client and the
    generation header already require.
    """

    digest = hashlib.sha256()

    header = (
        f"gaia-explorer/catalogue/"
        f"{BINARY_PROTOCOL_VERSION}/"
        f"{CATALOGUE_DERIVATION_VERSION}/"
        f"{release}/{radius_pc}/{source_count}"
    )

    digest.update(header.encode("ascii"))

    for name in STREAM_NAMES:

        digest.update(b"\0")
        digest.update(
            f"{name}:{streams[name].content_sha256}".encode("ascii")
        )

    return digest.hexdigest()[:32]
