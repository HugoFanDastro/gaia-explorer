import numpy as np
import pandas as pd
import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.rankings import router


@pytest.fixture
def client():

    app = FastAPI()

    app.state.catalogue = pd.DataFrame({
        "source_id": np.array([
            5853498713190525696,
            123,
            456,
        ], dtype=np.int64),

        "ra": [0.0, 0.0, 0.0],
        "dec": [0.0, 0.0, 0.0],
        "distance_pc": [10.0, 5.0, 2.0],

        "vx_pc_year": [-0.001, 0.001, -0.01],
        "vy_pc_year": [0.0, 0.0, 0.0],
        "vz_pc_year": [0.0, 0.0, 0.0],

        "motion_status": [2, 2, 1],
    })

    app.include_router(router)

    with TestClient(app) as test_client:
        yield test_client


def test_encounters(client):

    response = client.get("/api/encounters")

    assert response.status_code == 200
    assert response.json()["count"] == 2


def test_future(client):

    data = client.get(
        "/api/encounters?direction=future"
    ).json()

    assert data["count"] == 1

    assert data["results"][0]["source_id"] == (
        "5853498713190525696"
    )


def test_past(client):

    data = client.get(
        "/api/encounters?direction=past"
    ).json()

    assert data["count"] == 1
    assert data["results"][0]["source_id"] == "123"


def test_horizon(client):

    data = client.get(
        "/api/encounters?max_years=6000"
    ).json()

    assert data["count"] == 1


def test_encounter_distance(client):

    data = client.get(
        "/api/encounters?direction=future"
    ).json()

    row = data["results"][0]

    assert row["closest_distance_pc"] == pytest.approx(0)

    assert row["closest_time_years"] == pytest.approx(
        10000
    )


def test_velocities(client):

    response = client.get("/api/velocities")

    assert response.status_code == 200
    assert response.json()["count"] == 2


def test_velocity_limit(client):

    data = client.get(
        "/api/velocities?limit=1"
    ).json()

    assert data["count"] == 1


def test_exact_identifier(client):

    data = client.get("/api/velocities").json()

    assert data["results"][0]["source_id"] == (
        "5853498713190525696"
    )


def test_scientific_metadata(client):

    data = client.get("/api/encounters").json()

    assert data["reference_epoch"] == 2016.0
    assert data["complete_motion_only"] is True
    assert data["uncertainties_propagated"] is False
    assert data["quality_validated"] is False
    assert data["eligible_source_count"] == 2


@pytest.mark.parametrize("url", [
    "/api/encounters?direction=invalid",
    "/api/encounters?max_years=0",
    "/api/encounters?max_years=100001",
    "/api/encounters?limit=0",
    "/api/encounters?limit=1001",
    "/api/velocities?limit=0",
    "/api/velocities?limit=1001",
])
def test_invalid_parameters(client, url):

    assert client.get(url).status_code == 422
