
import pytest

from fastapi.testclient import TestClient

from src.api.server import app


@pytest.fixture
def client():
    return TestClient(app)


@pytest.mark.parametrize("url", [
    "/explorer/",
    "/explorer/index.html",
    "/explorer/atlas.css",
    "/explorer/favicon.svg",
    "/explorer/star_projection.js",
    "/explorer/designations.js",
    "/explorer/designations_loader.js",
    "/explorer/fonts/inter.woff2",
    "/explorer/fonts/space-grotesk.woff2",
    "/explorer/fonts/ibm-plex-sans.woff2",
    "/explorer/fonts/ibm-plex-mono-400.woff2",
    "/explorer/atlas_shell.js",
    "/explorer/camera_autopilot.js",
    "/explorer/distance_rings.js",
    "/explorer/star_annotation.js",
    "/explorer/fonts/fraunces-roman.woff2",
    "/explorer/fonts/fraunces-italic.woff2",
    "/explorer/fonts/inter-tight.woff2",
    "/explorer/fonts/jetbrains-mono.woff2",
    "/explorer/explorer.js",
    "/explorer/selection.js",
    "/explorer/search.js",
    "/explorer/navigation.js",
    "/explorer/orbital_navigation.js",
    "/explorer/stellar_material.js",
    "/explorer/stellar_profiles.js",
    "/explorer/scene_scale.js",
    "/explorer/graphics_preferences.js",
    "/explorer/density_state.js",
    "/explorer/photometric_controls.js",
    "/explorer/scientific_filters.js",
    "/explorer/hr_diagram.js",
    "/explorer/hr_science.js",
    "/explorer/distance_tool.js",
    "/explorer/distance_science.js",
    "/explorer/kinematic_data.js",
    "/explorer/time_controller.js",
    "/explorer/time_science.js",
    "/explorer/trajectories.js",
    "/explorer/rankings.js",
    "/vendor/three/build/three.module.js",
    "/vendor/three/build/three.core.js",
    "/vendor/three/examples/jsm/controls/OrbitControls.js",
    "/vendor/three/LICENSE",
])
def test_allowed_static_files(client, url):

    response = client.get(url)

    assert response.status_code == 200
    assert len(response.content) > 0
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("url", [
    "/explorer/package.json",
    "/explorer/package-lock.json",
    "/explorer/tests/hr_science.test.mjs",
    "/explorer/node_modules/three/package.json",
    "/vendor/three/package.json",
    "/explorer/server.py",
    "/explorer/.env",
    "/explorer/.git/config",
    "/explorer/.venv/pyvenv.cfg",
    "/explorer/unknown.js",
    "/explorer/%2e%2e/server.py",
    "/explorer/%2e%2e/config/settings.py",
    "/explorer/%2e%2e%2fserver.py",
    "/explorer/%2e%2e%5cserver.py",
    "/vendor/three/%2e%2e/package.json",
    "/vendor/three/build/unknown.js",
])
def test_forbidden_static_files(client, url):

    response = client.get(url)

    assert response.status_code == 404


def test_javascript_content_type(client):

    response = client.get("/explorer/explorer.js")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith(
        "text/javascript"
    )


def test_html_content_type(client):

    response = client.get("/explorer/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith(
        "text/html"
    )


def test_favicon_content_type(client):

    response = client.get("/explorer/favicon.svg")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert b"<svg" in response.content


def test_css_and_font_content_types(client):

    css = client.get("/explorer/atlas.css")

    assert css.status_code == 200
    assert css.headers["content-type"].startswith("text/css")

    font = client.get("/explorer/fonts/inter-tight.woff2")

    assert font.status_code == 200
    assert font.headers["content-type"].startswith("font/woff2")
    assert len(font.content) > 8000


def test_three_licence_notice_is_served(client):

    response = client.get("/vendor/three/LICENSE")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith(
        "text/plain"
    )
    assert "MIT License" in response.content.decode("utf-8")


def test_javascript_with_version_parameter(client):

    response = client.get(
        "/explorer/stellar_material.js?v=2"
    )

    assert response.status_code == 200
