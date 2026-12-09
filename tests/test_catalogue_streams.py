"""Catalogue streams: lossless preparation, addressing and cache policy.

These tests use a synthetic two-source catalogue: they never touch the real
Parquet file and never depend on its presence.
"""

import gzip
import hashlib

import numpy as np
import pandas as pd
import pytest

from fastapi.testclient import TestClient

from src.api import catalogue_streams, server


STARS = {
    "source_id": [123, 456],
    "ra": [0.0, 90.0],
    "dec": [0.0, 0.0],
    "parallax": [10.0, 20.0],
    "parallax_error": [0.5, 1.0],
    "pmra": [10.0, np.nan],
    "pmdec": [5.0, np.nan],
    "radial_velocity": [15.0, np.nan],
    "bp_rp": [0.82, 2.5],
    "phot_g_mean_mag": [10.0, 12.0]
}


@pytest.fixture
def stars():

    return pd.DataFrame(STARS)


@pytest.fixture
def client(monkeypatch, stars):

    monkeypatch.setattr(
        server,
        "load_cache",
        lambda *args: stars.copy()
    )

    with TestClient(server.app) as test_client:
        yield test_client


@pytest.fixture
def streams(stars):

    _, buffers = catalogue_streams.build_catalogue(stars.copy())

    return catalogue_streams.prepare_streams(buffers)


# ============================================================
# PREPARATION
# ============================================================


def test_every_stream_is_present_and_sized(stars):

    _, buffers = catalogue_streams.build_catalogue(stars.copy())

    assert set(buffers) == set(catalogue_streams.STREAM_NAMES)

    for name, array in buffers.items():

        assert array.nbytes == (
            len(stars) * catalogue_streams.STREAM_STRIDE[name]
        )


def test_gzip_is_lossless(streams):

    for name in catalogue_streams.STREAM_NAMES:

        stream = streams[name]

        assert stream.raw == gzip.decompress(stream.compressed)

        assert stream.content_sha256 == hashlib.sha256(
            stream.raw
        ).hexdigest()


def test_preparation_is_deterministic(stars):

    _, buffers = catalogue_streams.build_catalogue(stars.copy())

    first = catalogue_streams.prepare_streams(buffers)
    second = catalogue_streams.prepare_streams(buffers)

    for name in catalogue_streams.STREAM_NAMES:

        assert first[name].compressed == second[name].compressed

        assert first[name].content_sha256 == (
            second[name].content_sha256
        )


def test_derivation_rejects_missing_stream(stars):

    _, buffers = catalogue_streams.build_catalogue(stars.copy())

    del buffers["colors"]

    with pytest.raises(RuntimeError, match="Flux binaires absents"):
        catalogue_streams.prepare_streams(buffers)


def test_generation_changes_with_content(streams):

    generation = catalogue_streams.compute_generation(
        streams,
        release="DR3",
        radius_pc=100,
        source_count=2
    )

    changed = dict(streams)

    changed["magnitudes"] = catalogue_streams.PreparedStream(
        name="magnitudes",
        raw=streams["magnitudes"].raw,
        compressed=streams["magnitudes"].compressed,
        content_sha256="0" * 64
    )

    assert catalogue_streams.compute_generation(
        changed,
        release="DR3",
        radius_pc=100,
        source_count=2
    ) != generation


def test_generation_changes_with_protocol(
    streams,
    monkeypatch
):

    generation = catalogue_streams.compute_generation(
        streams,
        release="DR3",
        radius_pc=100,
        source_count=2
    )

    monkeypatch.setattr(
        catalogue_streams,
        "CATALOGUE_DERIVATION_VERSION",
        catalogue_streams.CATALOGUE_DERIVATION_VERSION + 1
    )

    assert catalogue_streams.compute_generation(
        streams,
        release="DR3",
        radius_pc=100,
        source_count=2
    ) != generation


def test_generation_is_a_cache_key(streams):

    generation = catalogue_streams.compute_generation(
        streams,
        release="DR3",
        radius_pc=100,
        source_count=2
    )

    assert len(generation) == 32

    assert set(generation) <= set("0123456789abcdef")


# ============================================================
# HTTP: IMMUTABLE STREAMS
# ============================================================


def endpoint(client, name):

    metadata = client.get("/api/metadata").json()

    return metadata["streams"][name]["url"]


def test_metadata_publishes_stream_table(client):

    metadata = client.get("/api/metadata").json()

    assert metadata["stream_encoding"] == "gzip"

    assert metadata["stream_cache_control"] == (
        catalogue_streams.IMMUTABLE_CACHE_CONTROL
    )

    assert set(metadata["streams"]) == set(
        catalogue_streams.STREAM_NAMES
    )

    for name in catalogue_streams.STREAM_NAMES:

        entry = metadata["streams"][name]

        assert entry["url"] == (
            f"/api/catalogue/"
            f"{metadata['catalogue_generation']}/{name}"
        )

        assert entry["bytes"] == metadata[
            {
                "positions": "position_bytes",
                "colors": "color_bytes",
                "magnitudes": "magnitude_bytes",
                "kinematics": "kinematic_bytes",
                "scientific": "scientific_bytes",
                "origins": "origin_bytes"
            }[name]
        ]

        assert entry["bytes"] > 0
        assert entry["compressed_bytes"] > 0
        assert len(entry["content_sha256"]) == 64
        assert len(entry["etag"]) == 32


def test_immutable_stream_is_gzip_and_cacheable(client):

    response = client.get(endpoint(client, "positions"))

    assert response.status_code == 200

    assert response.headers["content-encoding"] == "gzip"

    assert response.headers["cache-control"] == (
        "private, max-age=604800, immutable"
    )

    assert response.headers["vary"] == "Accept-Encoding"

    assert response.headers["content-type"] == (
        "application/octet-stream"
    )

    assert len(response.content) == 24


def test_immutable_stream_content_matches_digest(client):

    metadata = client.get("/api/metadata").json()

    for name in catalogue_streams.STREAM_NAMES:

        entry = metadata["streams"][name]

        response = client.get(entry["url"])

        assert response.status_code == 200

        assert len(response.content) == entry["bytes"]

        assert hashlib.sha256(
            response.content
        ).hexdigest() == entry["content_sha256"]

        assert response.headers[
            "x-gaia-stream-sha256"
        ] == entry["content_sha256"]


def test_immutable_stream_revalidates_by_etag(client):

    url = endpoint(client, "colors")

    etag = client.get(url).headers["etag"]

    response = client.get(
        url,
        headers={"If-None-Match": etag}
    )

    assert response.status_code == 304

    assert response.headers["etag"] == etag

    assert response.content == b""


def test_unknown_generation_is_not_served(client):

    metadata = client.get("/api/metadata").json()

    stale = "0" * 32 if metadata[
        "catalogue_generation"
    ] != "0" * 32 else "1" * 32

    response = client.get(f"/api/catalogue/{stale}/positions")

    assert response.status_code == 404

    assert response.headers["cache-control"] == "no-store"

    assert response.content != client.get(
        endpoint(client, "positions")
    ).content


def test_unknown_stream_is_not_served(client):

    metadata = client.get("/api/metadata").json()

    response = client.get(
        f"/api/catalogue/"
        f"{metadata['catalogue_generation']}/identifiers"
    )

    assert response.status_code == 404

    assert response.headers["cache-control"] == "no-store"


def test_stream_generation_header_matches(client):

    metadata = client.get("/api/metadata").json()

    response = client.get(metadata["streams"]["kinematics"]["url"])

    assert response.headers[
        "x-gaia-catalogue-generation"
    ] == metadata["catalogue_generation"]


# ============================================================
# HTTP: LEGACY ROUTES AND CACHE POLICY
# ============================================================


def test_legacy_routes_still_answer_the_same_bytes(client):

    metadata = client.get("/api/metadata").json()

    for name, legacy in (
        ("positions", "/api/positions"),
        ("colors", "/api/colors"),
        ("magnitudes", "/api/magnitudes"),
        ("kinematics", "/api/kinematics"),
        ("scientific", "/api/scientific")
    ):

        response = client.get(legacy)

        assert response.status_code == 200

        assert response.headers["cache-control"] == "no-store"

        assert hashlib.sha256(
            response.content
        ).hexdigest() == metadata["streams"][name][
            "content_sha256"
        ]


def test_legacy_routes_accept_clients_without_gzip(client):

    metadata = client.get("/api/metadata").json()

    response = client.get(
        "/api/positions",
        headers={"Accept-Encoding": "identity"}
    )

    assert response.status_code == 200

    assert "content-encoding" not in response.headers

    assert len(response.content) == 24


def test_metadata_stays_uncached(client):

    response = client.get("/api/metadata")

    assert response.headers["cache-control"] == "no-store"

    assert response.headers["x-gaia-catalogue-generation"]


def test_generation_is_stable_for_the_same_catalogue(monkeypatch, stars):

    first = None

    for _ in range(2):

        monkeypatch.setattr(
            server,
            "load_cache",
            lambda *args: stars.copy()
        )

        with TestClient(server.app) as client:

            generation = client.get(
                "/api/metadata"
            ).json()["catalogue_generation"]

        if first is None:
            first = generation
        else:
            assert generation == first


def test_motion_counts_are_published(client):

    metadata = client.get("/api/metadata").json()

    assert (
        metadata["motion_complete_count"]
        + metadata["motion_partial_count"]
        + metadata["motion_unavailable_count"]
        == metadata["source_count"]
    )


def test_positions_stream_matches_source_details(client):

    positions = np.frombuffer(
        client.get(endpoint(client, "positions")).content,
        dtype="<f4"
    ).reshape(-1, 3)

    for index in range(len(positions)):

        details = client.get(f"/api/source/{index}").json()

        position = details["position_pc"]

        np.testing.assert_allclose(
            positions[index],
            [
                position["x"],
                position["y"],
                position["z"]
            ],
            atol=1e-5
        )
