
import numpy as np
import pandas as pd
import pytest

from fastapi.testclient import TestClient
from src.api import server


@pytest.fixture
def client(monkeypatch):
    stars = pd.DataFrame({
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
    })

    monkeypatch.setattr(
        server,
        "load_cache",
        lambda *args: stars.copy()
    )

    with TestClient(server.app) as client:
        yield client


def test_home(client):
    response = client.get("/")

    assert response.status_code == 200
    assert response.json()["status"] == "online"


def test_metadata(client):
    response = client.get("/api/metadata")

    assert response.status_code == 200

    data = response.json()

    assert data["release"] == "DR3"
    assert data["source_count"] == 2
    assert data["position_bytes"] == 24
    assert data["dtype"] == "float32"
    assert data["byte_order"] == "little"
    assert data["coordinate_unit"] == "pc"

    assert data["color_bytes"] == 6
    assert data["color_dtype"] == "uint8"
    assert data["color_space"] == "sRGB"
    assert data["color_components"] == ["r", "g", "b"]


def test_binary_positions(client):
    response = client.get("/api/positions")

    assert response.status_code == 200
    assert response.headers["content-type"] == (
        "application/octet-stream"
    )

    assert len(response.content) == 24

    positions = np.frombuffer(
        response.content,
        dtype="<f4"
    ).reshape(-1, 3)

    expected = np.array([
        [100.0, 0.0, 0.0],
        [0.0, 50.0, 0.0]
    ])

    np.testing.assert_allclose(
        positions,
        expected,
        atol=1e-5
    )


def test_missing_catalogue(monkeypatch):

    monkeypatch.setattr(
        server,
        "load_cache",
        lambda *args: None
    )

    with pytest.raises(
        RuntimeError,
        match="Catalogue absent ou invalide"
    ):
        with TestClient(server.app):
            pass


def test_invalid_coordinates(monkeypatch):

    stars = pd.DataFrame({
        "source_id": [123],
        "ra": [0.0],
        "dec": [0.0],
        "parallax": [-10.0]
    })

    monkeypatch.setattr(
        server,
        "load_cache",
        lambda *args: stars.copy()
    )

    with pytest.raises(
        RuntimeError,
        match="coordonnees invalides"
    ):
        with TestClient(server.app):
            pass


def test_binary_colors(client):

    response = client.get("/api/colors")

    assert response.status_code == 200
    assert response.headers["content-type"] == (
        "application/octet-stream"
    )

    assert len(response.content) == 6

    colors = np.frombuffer(
        response.content,
        dtype=np.uint8
    ).reshape(-1, 3)

    expected = np.array([
        [255, 244, 218],
        [255, 163, 107]
    ], dtype=np.uint8)

    np.testing.assert_array_equal(
        colors,
        expected
    )


def test_source_details(client):

    response = client.get("/api/source/0")

    assert response.status_code == 200

    data = response.json()

    assert data["source_id"] == "123"
    assert data["index"] == 0
    assert data["distance_pc"] == 100.0
    assert data["absolute_g_mag"] == 5.0


def test_source_missing_values(client):

    response = client.get("/api/source/1")

    assert response.status_code == 200

    data = response.json()

    assert data["source_id"] == "456"
    assert data["radial_velocity_km_s"] is None


def test_source_out_of_bounds(client):

    response = client.get("/api/source/2")

    assert response.status_code == 404


def test_source_negative_index(client):

    response = client.get("/api/source/-1")

    assert response.status_code == 404


def test_source_position_alignment(client):

    positions = np.frombuffer(
        client.get("/api/positions").content,
        dtype="<f4"
    ).reshape(-1, 3)

    for index in range(len(positions)):

        data = client.get(
            f"/api/source/{index}"
        ).json()

        position = data["position_pc"]

        np.testing.assert_allclose(
            positions[index],
            [
                position["x"],
                position["y"],
                position["z"]
            ],
            atol=1e-5
        )


def test_search_source(client):

    response = client.get(
        "/api/search",
        params={"q": "123"}
    )

    assert response.status_code == 200
    assert response.json()["source_id"] == "123"
    assert response.json()["index"] == 0


def test_search_prefixed_source(client):

    response = client.get(
        "/api/search",
        params={"q": "Gaia DR3 456"}
    )

    assert response.status_code == 200
    assert response.json()["index"] == 1


def test_search_unknown_source(client):

    response = client.get(
        "/api/search",
        params={"q": "999"}
    )

    assert response.status_code == 404


def test_search_invalid_source(client):

    response = client.get(
        "/api/search",
        params={"q": "invalid"}
    )

    assert response.status_code == 404


def test_name_search_found(client, monkeypatch):

    from unittest.mock import Mock

    engine = Mock()

    engine.search.return_value = {
        "status": "found",
        "index": 0,
        "gaia_ids": ["123"],
        "from_cache": True
    }

    monkeypatch.setattr(
        client.app.state,
        "name_search",
        engine
    )

    response = client.get(
        "/api/search/name",
        params={"q": "Test"}
    )

    assert response.status_code == 200
    assert response.json()["index"] == 0


def test_name_search_offline(client, monkeypatch):

    from unittest.mock import Mock

    engine = Mock()

    engine.search.return_value = {
        "status": "offline_unavailable",
        "index": None
    }

    monkeypatch.setattr(
        client.app.state,
        "name_search",
        engine
    )

    response = client.get(
        "/api/search/name",
        params={
            "q": "Test",
            "offline": "true"
        }
    )

    assert response.status_code == 200

    engine.search.assert_called_once_with(
        "Test",
        offline=True
    )


def test_name_search_unavailable(
    client,
    monkeypatch
):

    from unittest.mock import Mock

    from src.catalogs.simbad import (
        SimbadUnavailableError
    )

    engine = Mock()

    engine.search.side_effect = (
        SimbadUnavailableError("Unavailable")
    )

    monkeypatch.setattr(
        client.app.state,
        "name_search",
        engine
    )

    response = client.get(
        "/api/search/name",
        params={"q": "Test"}
    )

    assert response.status_code == 503

def test_magnitude_metadata(client):

    response = client.get("/api/metadata")

    assert response.status_code == 200

    metadata = response.json()

    assert metadata["magnitude_bytes"] == 8

    assert metadata["magnitude_dtype"] == "float32"

    assert metadata["magnitude_type"] == "absolute_g_mag"


def test_magnitude_binary(client):

    import numpy as np

    response = client.get("/api/magnitudes")

    assert response.status_code == 200

    assert len(response.content) == 8

    values = np.frombuffer(
        response.content,
        dtype="<f4"
    )

    expected = [
        5.0,
        12.0 - 5.0 * np.log10(50.0 / 10.0)
    ]

    np.testing.assert_allclose(
        values,
        expected,
        rtol=1e-6
    )


def test_magnitude_source_alignment(client):

    import numpy as np

    response = client.get("/api/magnitudes")

    values = np.frombuffer(
        response.content,
        dtype="<f4"
    )

    for index, magnitude in enumerate(values):

        source = client.get(
            f"/api/source/{index}"
        ).json()

        assert np.isclose(
            magnitude,
            source["absolute_g_mag"],
            rtol=1e-6
        )

def test_scientific_metadata(client):

    response = client.get("/api/metadata")

    assert response.status_code == 200

    metadata = response.json()

    assert metadata["scientific_bytes"] == 40

    assert metadata["scientific_dtype"] == "float32"

    assert metadata["scientific_components"] == [
        "distance_pc",
        "bp_rp",
        "parallax_snr",
        "proper_motion_available",
        "radial_velocity_available"
    ]


def test_scientific_binary(client):

    import numpy as np

    response = client.get("/api/scientific")

    assert response.status_code == 200

    assert len(response.content) == 40

    values = np.frombuffer(
        response.content,
        dtype="<f4"
    ).reshape(-1, 5)

    expected = [
        [100.0, 0.82, 20.0, 1.0, 1.0],
        [50.0, 2.5, 20.0, 0.0, 0.0]
    ]

    np.testing.assert_allclose(
        values,
        expected,
        rtol=1e-6
    )


def test_scientific_source_alignment(client):

    import numpy as np

    response = client.get("/api/scientific")

    values = np.frombuffer(
        response.content,
        dtype="<f4"
    ).reshape(-1, 5)

    for index, row in enumerate(values):

        source = client.get(
            f"/api/source/{index}"
        ).json()

        assert np.isclose(
            row[0],
            source["distance_pc"]
        )

        assert np.isclose(
            row[1],
            source["bp_rp"]
        )

        assert np.isclose(
            row[2],
            source["parallax_snr"]
        )


def test_scientific_availability(client):

    import numpy as np

    response = client.get("/api/scientific")

    values = np.frombuffer(
        response.content,
        dtype="<f4"
    ).reshape(-1, 5)

    assert values[0, 3] == 1

    assert values[0, 4] == 1

    assert values[1, 3] == 0

    assert values[1, 4] == 0

def test_catalogue_generation_format(client):

    import re

    response = client.get("/api/metadata")

    assert response.status_code == 200

    generation = response.json()["catalogue_generation"]

    assert re.fullmatch(r"[0-9a-f]{32}", generation)

    assert response.headers[
        "X-GAIA-Catalogue-Generation"
    ] == generation


def test_catalogue_generation_consistency(client):

    generation = client.get(
        "/api/metadata"
    ).json()["catalogue_generation"]

    for endpoint in [
        "/api/metadata",
        "/api/positions",
        "/api/colors",
        "/api/magnitudes",
        "/api/kinematics",
        "/api/scientific",
        "/api/source/0"
    ]:

        response = client.get(endpoint)

        assert response.status_code == 200

        assert response.headers[
            "X-GAIA-Catalogue-Generation"
        ] == generation


def test_catalogue_generation_matching(client):

    generation = client.get(
        "/api/metadata"
    ).json()["catalogue_generation"]

    response = client.get(
        "/api/source/0",
        headers={
            "X-GAIA-Catalogue-Generation": generation
        }
    )

    assert response.status_code == 200


def test_catalogue_generation_obsolete(client):

    generation = client.get(
        "/api/metadata"
    ).json()["catalogue_generation"]

    obsolete = "0" * 32

    if obsolete == generation:
        obsolete = "1" * 32

    for endpoint in [
        "/api/metadata",
        "/api/positions",
        "/api/colors",
        "/api/magnitudes",
        "/api/kinematics",
        "/api/scientific",
        "/api/source/0",
        "/api/search",
        "/api/search/name"
    ]:

        response = client.get(
            endpoint,
            headers={
                "X-GAIA-Catalogue-Generation": obsolete
            }
        )

        assert response.status_code == 409

        assert response.headers[
            "X-GAIA-Catalogue-Generation"
        ] == generation

        assert response.headers[
            "Cache-Control"
        ] == "no-store"

        assert response.json()["detail"] == (
            "Generation du catalogue obsolete."
        )


def test_catalogue_generation_empty_header(client):

    response = client.get(
        "/api/positions",
        headers={
            "X-GAIA-Catalogue-Generation": ""
        }
    )

    assert response.status_code == 409


def test_catalogue_generation_no_store(client):

    for endpoint in [
        "/api/metadata",
        "/api/positions",
        "/api/colors",
        "/api/magnitudes",
        "/api/kinematics",
        "/api/scientific",
        "/api/source/0"
    ]:

        response = client.get(endpoint)

        assert response.status_code == 200

        assert response.headers[
            "Cache-Control"
        ] == "no-store"


def test_catalogue_generation_error_response(client):

    generation = client.get(
        "/api/metadata"
    ).json()["catalogue_generation"]

    response = client.get("/api/source/999999999")

    assert response.status_code == 404

    assert response.headers[
        "X-GAIA-Catalogue-Generation"
    ] == generation

    assert response.headers[
        "Cache-Control"
    ] == "no-store"


def test_catalogue_generation_non_api_route(client):

    response = client.get(
        "/",
        headers={
            "X-GAIA-Catalogue-Generation": "obsolete"
        }
    )

    assert response.status_code == 200

    assert "X-GAIA-Catalogue-Generation" not in (
        response.headers
    )

# ============================================================
# HTTP SECURITY HEADERS
# ============================================================


def assert_security_headers(response):

    assert response.headers["X-Content-Type-Options"] == "nosniff"

    assert response.headers["X-Frame-Options"] == "DENY"

    assert response.headers["Referrer-Policy"] == "no-referrer"

    assert response.headers["Permissions-Policy"] == (
        "camera=(), microphone=(), geolocation=()"
    )


def test_security_swagger_disabled(client):

    response = client.get("/docs")

    assert response.status_code == 404

    assert_security_headers(response)


def test_security_redoc_disabled(client):

    response = client.get("/redoc")

    assert response.status_code == 404

    assert_security_headers(response)


def test_security_openapi_disabled(client):

    response = client.get("/openapi.json")

    assert response.status_code == 404

    assert_security_headers(response)


def test_security_home_headers(client):

    response = client.get("/")

    assert response.status_code == 200

    assert_security_headers(response)


def test_security_explorer_headers(client):

    response = client.get("/explorer/")

    assert response.status_code == 200

    assert_security_headers(response)

    assert response.headers["Cache-Control"] == "no-cache"


def test_security_metadata_headers(client):

    response = client.get("/api/metadata")

    assert response.status_code == 200

    assert_security_headers(response)

    assert response.headers["Cache-Control"] == "no-store"

    assert response.headers["X-GAIA-Catalogue-Generation"]


def test_security_binary_headers(client):

    response = client.get("/api/positions")

    assert response.status_code == 200

    assert_security_headers(response)

    assert response.headers["Cache-Control"] == "no-store"

    assert response.headers["Content-Type"] == (
        "application/octet-stream"
    )


def test_security_not_found_headers(client):

    response = client.get("/nonexistent-security-test")

    assert response.status_code == 404

    assert_security_headers(response)


def test_security_method_not_allowed_headers(client):

    response = client.post("/api/metadata")

    assert response.status_code == 405

    assert_security_headers(response)

    assert response.headers["Cache-Control"] == "no-store"


def test_security_obsolete_generation_headers(client):

    metadata_response = client.get("/api/metadata")

    generation = metadata_response.headers[
        "X-GAIA-Catalogue-Generation"
    ]

    response = client.get(
        "/api/metadata",
        headers={
            "X-GAIA-Catalogue-Generation": "obsolete-test-generation"
        }
    )

    assert response.status_code == 409

    assert_security_headers(response)

    assert response.headers["Cache-Control"] == "no-store"

    assert response.headers[
        "X-GAIA-Catalogue-Generation"
    ] == generation


def test_security_validation_error_headers(client):

    response = client.get("/api/source/not-an-integer")

    assert response.status_code == 422

    assert_security_headers(response)

    assert response.headers["Cache-Control"] == "no-store"


def test_security_cross_origin_request(client):

    response = client.get(
        "/api/metadata",
        headers={
            "Origin": "https://example.invalid"
        }
    )

    assert response.status_code == 200

    assert_security_headers(response)

    assert "Access-Control-Allow-Origin" not in response.headers

    assert "Access-Control-Allow-Credentials" not in response.headers


def test_security_cross_origin_preflight(client):

    response = client.options(
        "/api/metadata",
        headers={
            "Origin": "https://example.invalid",
            "Access-Control-Request-Method": "GET"
        }
    )

    assert response.status_code == 405

    assert_security_headers(response)

    assert "Access-Control-Allow-Origin" not in response.headers

    assert "Access-Control-Allow-Credentials" not in response.headers

# ============================================================
# CONTENT SECURITY POLICY
# ============================================================


def test_csp_enforced(client):

    response = client.get("/explorer/")

    assert response.status_code == 200

    assert "Content-Security-Policy" in response.headers

    assert (
        "Content-Security-Policy-Report-Only"
        not in response.headers
    )


def test_csp_importmap_hash(client):

    import re
    import hashlib
    import base64

    response = client.get("/explorer/")

    html = response.text.replace(
        "\r\n", "\n"
    ).replace("\r", "\n")

    matches = re.findall(
        r'<script\s+type=["\']importmap["\']\s*>(.*?)</script\s*>',
        html,
        flags=re.DOTALL | re.IGNORECASE
    )

    assert len(matches) == 1

    digest = hashlib.sha256(
        matches[0].encode("utf-8")
    ).digest()

    encoded = base64.b64encode(digest).decode("ascii")

    policy = response.headers["Content-Security-Policy"]

    directives = {
        parts[0]: parts[1:]
        for directive in policy.split(";")
        if (parts := directive.split())
    }

    assert f"'sha256-{encoded}'" in directives["script-src"]


def test_csp_restrictive_directives(client):

    response = client.get("/explorer/")

    policy = response.headers["Content-Security-Policy"]

    directives = {
        parts[0]: parts[1:]
        for directive in policy.split(";")
        if (parts := directive.split())
    }

    expected = {
        "default-src": ["'none'"],
        "connect-src": ["'self'"],
        "style-src": ["'self'", "'unsafe-inline'"],
        "object-src": ["'none'"],
        "frame-src": ["'none'"],
        "frame-ancestors": ["'none'"],
        "base-uri": ["'none'"],
        "form-action": ["'none'"],
        "worker-src": ["'none'"]
    }

    for name, values in expected.items():
        assert directives[name] == values

    scripts = directives["script-src"]

    assert len(scripts) == 2

    assert "'self'" in scripts

    assert any(
        value.startswith("'sha256-")
        for value in scripts
    )

    assert "'unsafe-inline'" not in scripts

    assert "'unsafe-eval'" not in scripts


def test_csp_error_response(client):

    response = client.get("/nonexistent-csp-test")

    assert response.status_code == 404

    assert "Content-Security-Policy" in response.headers

    assert (
        "Content-Security-Policy-Report-Only"
        not in response.headers
    )

    assert_security_headers(response)

# ============================================================
# UNHANDLED HTTP 500 SECURITY
# ============================================================


def test_security_unhandled_500(client, monkeypatch):

    app = client.app

    async def failing_endpoint():
        raise RuntimeError("GAIA security diagnostic")

    monkeypatch.setattr(
        app.router,
        "routes",
        list(app.router.routes)
    )

    app.add_api_route(
        "/__test_security_500",
        failing_endpoint,
        methods=["GET"]
    )

    diagnostic_client = TestClient(
        app,
        raise_server_exceptions=False
    )

    try:

        response = diagnostic_client.get(
            "/__test_security_500"
        )

        assert response.status_code == 500

        assert response.text == "Internal Server Error"

        assert_security_headers(response)

        assert "Content-Security-Policy" in response.headers

        assert (
            "Content-Security-Policy-Report-Only"
            not in response.headers
        )

        assert response.headers["Cache-Control"] == "no-store"

        assert (
            "X-GAIA-Catalogue-Generation"
            not in response.headers
        )

    finally:
        diagnostic_client.close()


def test_security_unhandled_api_500(client, monkeypatch):

    app = client.app

    async def failing_endpoint():
        raise RuntimeError("GAIA API security diagnostic")

    monkeypatch.setattr(
        app.router,
        "routes",
        list(app.router.routes)
    )

    app.add_api_route(
        "/api/__test_security_500",
        failing_endpoint,
        methods=["GET"]
    )

    diagnostic_client = TestClient(
        app,
        raise_server_exceptions=False
    )

    try:

        metadata = diagnostic_client.get("/api/metadata")

        assert metadata.status_code == 200

        generation = metadata.headers[
            "X-GAIA-Catalogue-Generation"
        ]

        response = diagnostic_client.get(
            "/api/__test_security_500",
            headers={
                "X-GAIA-Catalogue-Generation": generation
            }
        )

        assert response.status_code == 500

        assert response.text == "Internal Server Error"

        assert_security_headers(response)

        assert response.headers["Cache-Control"] == "no-store"

        assert response.headers[
            "X-GAIA-Catalogue-Generation"
        ] == generation

        assert response.headers[
            "Content-Security-Policy"
        ] == metadata.headers[
            "Content-Security-Policy"
        ]

        assert (
            "Content-Security-Policy-Report-Only"
            not in response.headers
        )

    finally:
        diagnostic_client.close()


def test_search_suggest_is_local_only(client):

    response = client.get(
        "/api/search/suggest",
        params={"q": "bar"}
    )

    assert response.status_code == 200

    data = response.json()

    assert data["local_only"] is True
    assert data["candidates"] == []
    assert "SIMBAD" in data["notice"]


def test_search_suggest_rejects_blank_query(client):

    response = client.get(
        "/api/search/suggest",
        params={"q": "   "}
    )

    assert response.status_code == 400


def test_search_suggest_rejects_long_query(client):

    response = client.get(
        "/api/search/suggest",
        params={"q": "a" * 121}
    )

    assert response.status_code == 400
