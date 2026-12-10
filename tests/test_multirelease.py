"""Multirelease behaviour: profiles, switching, generations and resources.

Every test works on synthetic catalogues written to a temporary directory. The
real DR3 and DR4 files are never opened, never modified and never required,
which is also what makes these tests runnable on a machine without the data.
"""

from __future__ import annotations

import gc
import weakref

import numpy as np
import pandas as pd
import pytest

from fastapi.testclient import TestClient

from config.releases import CORE_COLUMNS, DR4_COLUMNS
from src.api import server
from src.api.release_runtime import (
    ReleaseManager,
    ReleaseSwitchInProgress
)
from src.science.profiles import evaluate, normalise_custom
from src.storage.cache import load_cache

CORRELATIONS = (
    "ra_dec_corr",
    "ra_parallax_corr",
    "ra_pmra_corr",
    "ra_pmdec_corr",
    "dec_parallax_corr",
    "dec_pmra_corr",
    "dec_pmdec_corr",
    "parallax_pmra_corr",
    "parallax_pmdec_corr",
    "pmra_pmdec_corr"
)

#: Identifiants a 19 chiffres : toute conversion flottante en perd les
#: derniers chiffres, donc les tests les verifient a l'identique.
BIG_IDS = [
    5853498713190525696,
    4056202062637638016,
    4056206112837830019,
    4056206525222293507,
    4056283185914859525,
    4056271641038364032
]


def dr4_frame():
    """Six sources that exercise every branch of the standard profiles."""

    frame = pd.DataFrame(
        {
            "source_id": np.array(BIG_IDS, dtype=np.int64),
            "ra": [10.0, 20.0, 30.0, 40.0, 50.0, 60.0],
            "dec": [-5.0, -4.0, -3.0, -2.0, -1.0, 0.0],
            "parallax": [20.0, 21.0, 22.0, 23.0, 24.0, 25.0],
            "parallax_error": [0.2, 0.2, 0.2, 0.2, 0.2, 0.2],
            "pmra": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
            "pmdec": [-1.0, -2.0, -3.0, -4.0, -5.0, -6.0],
            "radial_velocity": [10.0, np.nan, 12.0, np.nan, 14.0, np.nan],
            "phot_g_mean_mag": [14.0, 15.0, 16.0, 17.0, 18.0, 19.0],
            "bp_rp": [0.5, 1.0, 1.5, 2.0, 2.5, 3.0],
            "parallax_over_error": [100.0, 105.0, 5.0, 115.0, 120.0, 125.0],
            "ra_error": [0.1] * 6,
            "dec_error": [0.1] * 6,
            "pmra_error": [0.1] * 6,
            "pmdec_error": [0.1] * 6,
            "radial_velocity_error": [1.0] * 6,
            "astrometric_excess_noise": [0.1, 0.1, 0.1, 0.1, 0.1, 0.1],
            "ruwe": [1.0, 1.2, 1.3, 1.4, np.nan, 50.0],
            "visibility_periods_used": np.array(
                [20, 8, 12, 20, 20, 20], dtype="int16"
            ),
            "astrometric_n_good_obs_al": np.array([200] * 6, dtype="int16"),
            "astrometric_chi2_al": [100.0] * 6,
            "ipd_frac_multi_peak": np.array([2, 2, 2, 2, 2, 1], dtype="int16"),
            "phot_bp_mean_mag": [14.5, 16.0, 17.5, 19.0, 20.5, 22.0],
            "phot_rp_mean_mag": [14.0, 15.0, 16.0, 17.0, 18.0, 19.0],
            "phot_bp_mean_flux_error": [0.01] * 6,
            "phot_rp_mean_flux_error": [0.01] * 6,
            "ref_epoch": [2017.5, 2017.5, 2017.5, 2017.5, 2017.5, 2016.0]
        }
    )

    for column in CORRELATIONS:
        frame[column] = 0.0

    # Source 4 : covariance inconnue.
    frame.loc[3, "ra_dec_corr"] = np.nan

    return frame[list(DR4_COLUMNS)]


def dr3_frame():
    return pd.DataFrame(
        {
            "source_id": np.array([123, 456], dtype=np.int64),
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
    )[list(CORE_COLUMNS)]


@pytest.fixture
def catalogues(tmp_path):

    dr3_path = tmp_path / "gaia_dr3_full_sky_100pc.parquet"
    dr4_path = tmp_path / "gaia_dr4_full_sky_100pc.parquet"

    dr3_frame().to_parquet(dr3_path, index=False)
    dr4_frame().to_parquet(dr4_path, index=False)

    return {"DR3": dr3_path, "DR4": dr4_path}


@pytest.fixture
def manager(catalogues):
    return ReleaseManager(
        loader=load_cache,
        paths=catalogues,
        record_benchmarks=False
    )


@pytest.fixture
def client(monkeypatch, manager):

    monkeypatch.setattr(server, "create_manager", lambda: manager)

    with TestClient(server.app) as test_client:
        yield test_client


# --------------------------------------------------------------- profiles


def test_standard_profile_counts_only_documented_criteria():
    report = evaluate(dr4_frame(), "standard")

    assert report["available"] is True
    assert report["total"] == 6

    # La source sans RUWE reste retenue : le profil standard n'exige aucun
    # indicateur optionnel, sinon il exclurait pour indisponibilite.
    assert report["kept"] == 3
    assert report["excluded"] == 3


def test_strict_profile_labels_quality_and_missing_exclusions():
    report = evaluate(dr4_frame(), "strict")

    assert report["kept"] == 1
    assert report["excluded"] == 5

    # Deux exclusions viennent d'une donnee non publiee (covariance inconnue,
    # RUWE absent) et trois d'un indicateur publie qui echoue.
    assert report["excluded_missing"] == 2
    assert report["excluded_quality"] == 3


def test_profiles_are_unavailable_without_dr4_indicators():
    report = evaluate(dr3_frame(), "strict")

    assert report["available"] is False
    assert report["mask"] is None
    assert "ruwe" in report["reason"]


def test_custom_profile_is_really_configurable():
    strict_ruwe = evaluate(dr4_frame(), "custom")
    loose_ruwe = evaluate(
        dr4_frame(),
        "custom",
        {"ruwe_max": 100.0, "excess_noise_max": 100.0}
    )

    assert loose_ruwe["kept"] > strict_ruwe["kept"]


def test_custom_configuration_is_validated():
    with pytest.raises(ValueError):
        normalise_custom({"ruse_max": 1.0})

    with pytest.raises(ValueError):
        normalise_custom({"visibility_periods_min": -1})

    with pytest.raises(ValueError):
        normalise_custom({"require_covariance": "oui"})


def test_profile_warns_about_measured_thresholds():
    report = evaluate(dr4_frame(), "strict")

    assert any("experimentaux" in warning for warning in report["warnings"])


# --------------------------------------------------------------- switching


def test_manager_starts_on_dr3_and_switches_to_dr4(manager):

    first = manager.activate("DR3", "raw")

    assert first.release == "DR3"
    assert first.metadata["source_count"] == 2

    second = manager.activate("DR4", "raw")

    assert second.release == "DR4"
    assert second.metadata["source_count"] == 6
    assert second.generation != first.generation
    assert manager.active is second


def test_switch_keeps_at_most_one_previous_state_within_budget(manager):
    """DR4-08 : au plus un etat inactif, dans le budget mesure.

    Le contrat n'est plus « l'ancien catalogue est libere immediatement » mais
    « au plus un etat inactif est garde, et seulement s'il tient dans le
    budget ». Un troisieme basculement ne peut donc pas accumuler trois
    catalogues en memoire.
    """

    manager.activate("DR3", "raw")
    previous = manager.active.catalogue
    reference = weakref.ref(previous)

    manager.activate("DR4", "raw")

    del previous
    gc.collect()

    # Un etat inactif au plus, mesurables : l'ancien est garde pour un retour
    # immediat, et le nombre d'entrees vaut 0 ou 1.
    assert reference() is not None
    assert manager.cache_stats()["entries"] <= 1
    assert manager.cache_stats()["bytes"] <= manager.cache_stats()["budget_bytes"]

    # Un troisieme basculement remplace l'entree, il ne l'ajoute pas.
    manager.activate("DR3", "raw")

    assert manager.cache_stats()["entries"] <= 1


def test_switch_releases_the_previous_catalogue_without_cache(
    monkeypatch,
    catalogues
):
    """Le cache se desactive : l'ancien catalogue est alors libere."""

    monkeypatch.setattr(
        "src.api.release_runtime.STATE_CACHE_ENABLED",
        False
    )

    manager = ReleaseManager(
        loader=load_cache,
        paths=catalogues,
        record_benchmarks=False
    )

    manager.activate("DR3", "raw")

    previous = manager.active.catalogue
    reference = weakref.ref(previous)

    manager.activate("DR4", "raw")

    del previous
    gc.collect()

    assert reference() is None
    assert manager.cache_stats()["entries"] == 0


def test_a_repeated_selection_does_not_rebuild(manager):
    """Meme release et meme profil : aucun travail, meme objet."""

    first = manager.activate("DR4", "raw")
    second = manager.activate("DR4", "raw")

    assert second is first
    assert manager.cache_stats()["hits"] >= 1


def test_profiles_are_refused_for_dr3(manager):

    with pytest.raises(ValueError, match="DR4"):
        manager.activate("DR3", "standard")


def test_unknown_release_is_refused(manager):

    with pytest.raises(ValueError):
        manager.activate("EDR3", "raw")


def test_second_switch_is_refused_while_one_runs(manager):

    manager.activate("DR3", "raw")

    assert manager._lock.acquire(blocking=False)

    try:
        with pytest.raises(ReleaseSwitchInProgress):
            manager.activate("DR4", "raw")
    finally:
        manager._lock.release()


def test_available_releases_never_advertise_historical_ones(manager):

    names = {entry["name"] for entry in manager.available()}

    assert names == {"DR3", "DR4"}
    assert "EDR3" not in names


def test_generation_changes_with_profile(manager):

    raw = manager.activate("DR4", "raw")
    strict = manager.activate("DR4", "strict")

    assert raw.generation != strict.generation
    assert strict.metadata["source_count"] == 1


# ------------------------------------------------------------------ epochs


def test_reference_epoch_is_read_per_source(manager):

    state = manager.activate("DR4", "raw")

    assert state.metadata["epoch_per_source"] is True
    assert state.metadata["reference_epoch_min"] == pytest.approx(2016.0)
    assert state.metadata["reference_epoch_max"] == pytest.approx(2017.5)

    catalogue = state.catalogue

    assert catalogue["reference_epoch_year"].iloc[0] == pytest.approx(2017.5)
    assert catalogue["reference_epoch_year"].iloc[5] == pytest.approx(2016.0)


def test_dr3_keeps_its_uniform_epoch(manager):

    state = manager.activate("DR3", "raw")

    assert state.metadata["epoch_per_source"] is False
    assert state.metadata["reference_epoch"] == pytest.approx(2016.0)


# --------------------------------------------------------------------- API


def test_api_lists_releases_and_profiles(client):

    releases = client.get("/api/releases").json()

    assert [entry["name"] for entry in releases["releases"]] == ["DR3", "DR4"]
    assert releases["active"]["release"] == "DR3"

    profiles = client.get("/api/profiles").json()

    assert profiles["active"] == "raw"

    standard = next(
        entry for entry in profiles["profiles"]
        if entry["name"] == "standard"
    )

    assert standard["available_for_release"] is False


def test_api_switches_to_dr4_and_publishes_new_metadata(client):

    response = client.post(
        "/api/release",
        json={"release": "DR4", "profile": "raw"}
    )

    assert response.status_code == 200

    payload = response.json()

    assert payload["release"] == "DR4"
    assert payload["source_count"] == 6
    assert payload["epoch_per_source"] is True

    metadata = client.get("/api/metadata").json()

    assert metadata["release"] == "DR4"
    assert metadata["catalogue_generation"] == payload["catalogue_generation"]


def test_api_switch_rejects_unknown_release_and_profile(client):

    assert client.post(
        "/api/release",
        json={"release": "EDR3"}
    ).status_code == 400

    assert client.post(
        "/api/release",
        json={"release": "DR4", "profile": "inconnu"}
    ).status_code == 400

    assert client.post(
        "/api/release",
        json={"release": "DR3", "profile": "standard"}
    ).status_code == 400


def test_api_rejects_custom_block_on_fixed_profile(client):

    response = client.post(
        "/api/release",
        json={
            "release": "DR4",
            "profile": "standard",
            "custom": {"ruwe_max": 2.0}
        }
    )

    assert response.status_code == 400


def test_api_custom_profile_accepts_thresholds(client):

    response = client.post(
        "/api/release",
        json={
            "release": "DR4",
            "profile": "custom",
            "custom": {"ruwe_max": 100.0, "excess_noise_max": 100.0}
        }
    )

    assert response.status_code == 200
    assert response.json()["profile"] == "custom"


def test_api_refuses_obsolete_generation(client):

    generation = client.get("/api/metadata").json()["catalogue_generation"]

    client.post("/api/release", json={"release": "DR4"})

    response = client.get(
        "/api/positions",
        headers={"X-GAIA-Catalogue-Generation": generation}
    )

    assert response.status_code == 409


def test_stream_urls_carry_the_active_generation(client):

    payload = client.post(
        "/api/release",
        json={"release": "DR4", "profile": "raw"}
    ).json()

    generation = payload["catalogue_generation"]

    for name, entry in payload["streams"].items():

        assert entry["url"] == f"/api/catalogue/{generation}/{name}"

    stream = client.get(payload["streams"]["positions"]["url"])

    assert stream.status_code == 200
    assert len(stream.content) == 6 * 12


def test_source_details_keep_identifiers_exact(client):

    client.post("/api/release", json={"release": "DR4"})

    details = client.get("/api/source/0").json()

    assert details["source_id"] == "5853498713190525696"
    assert details["release"] == "DR4"
    assert details["quality"]["values"]["ruwe"] == pytest.approx(1.0)


def test_source_details_report_missing_indicators(client):

    client.post("/api/release", json={"release": "DR4"})

    details = client.get("/api/source/4").json()

    assert details["quality"]["values"]["ruwe"] is None
    assert "ruwe" in details["quality"]["unavailable"]


def test_source_details_give_the_source_epoch(client):

    client.post("/api/release", json={"release": "DR4"})

    first = client.get("/api/source/0").json()
    last = client.get("/api/source/5").json()

    assert first["reference_epoch_year"] == pytest.approx(2017.5)
    assert last["reference_epoch_year"] == pytest.approx(2016.0)


def test_search_uses_the_active_release(client):

    client.post("/api/release", json={"release": "DR4"})

    found = client.get("/api/search", params={"q": "4056206112837830019"})

    assert found.status_code == 200
    assert found.json()["source_id"] == "4056206112837830019"

    # La source DR3 123 n'existe pas dans DR4 : elle ne doit pas etre servie
    # depuis un index de l'ancienne release.
    assert client.get("/api/search", params={"q": "123"}).status_code == 404


def test_encounters_report_the_active_release_and_epoch(client):

    client.post("/api/release", json={"release": "DR4"})

    payload = client.get("/api/encounters").json()

    assert payload["release"] == "DR4"
    assert payload["reference_epoch"] == pytest.approx(2017.5)


def test_overdensities_are_measured_and_caveated(client):

    payload = client.get("/api/overdensities").json()

    assert "caveat" in payload
    assert "distance_caveat" in payload

    if payload["available"]:
        assert len(payload["regions"]) == 10


def test_dr3_stays_the_initial_release(client):

    assert client.get("/api/metadata").json()["release"] == "DR3"

    assert client.get("/api/metadata").json()["source_count"] == 2


# --------------------------------------------------------------------- DR4-05


def test_the_four_profiles_keep_their_declared_thresholds():
    """Non-regression of the four profiles and of their numbers."""

    from config.profiles import (  # local import: the test is about values
        COVARIANCE_COLUMNS,
        CUSTOM_DEFAULTS,
        get_profile
    )

    standard = {
        criterion.key: (criterion.minimum, criterion.maximum)
        for criterion in get_profile("standard").criteria
    }

    assert standard == {
        "visibility_periods": (10, None),
        "parallax_over_error": (10, None),
        "covariance": (None, None)
    }

    strict = {
        criterion.key: (criterion.minimum, criterion.maximum)
        for criterion in get_profile("strict").criteria
    }

    assert strict["visibility_periods_strict"] == (15, None)
    assert strict["parallax_over_error_strict"] == (20, None)
    assert strict["ruwe"] == (None, 8.211439180374134)
    assert strict["astrometric_excess_noise"] == (None, 0.9306409895420095)
    assert strict["ipd_frac_multi_peak"] == (None, 12)

    assert get_profile("raw").criteria == ()
    assert get_profile("custom").configurable is True

    assert CUSTOM_DEFAULTS["visibility_periods_min"] == 10
    assert CUSTOM_DEFAULTS["parallax_over_error_min"] == 10.0
    assert CUSTOM_DEFAULTS["ruwe_max"] == 30.941323661804166
    assert CUSTOM_DEFAULTS["excess_noise_max"] == 25.421445884704497
    assert CUSTOM_DEFAULTS["ipd_multi_peak_max"] is None
    assert CUSTOM_DEFAULTS["require_covariance"] is True

    covariance = get_profile("standard").required_columns

    for column in COVARIANCE_COLUMNS:
        assert column in covariance


def test_metadata_publishes_the_distance_qualification(client):

    client.post("/api/release", json={"release": "DR4", "profile": "raw"})

    metadata = client.get("/api/metadata").json()
    qualification = metadata["distance_quality"]

    assert qualification["available"] is True
    assert qualification["calibrated"] is False
    assert sum(qualification["counts"].values()) == metadata["source_count"]
    assert qualification["thresholds"]["ruwe_max"] == pytest.approx(
        8.211439180374134
    )


def test_source_details_expose_the_distance_qualification(client):

    client.post("/api/release", json={"release": "DR4", "profile": "raw"})

    qualified = client.get("/api/source/0").json()["distance_quality"]
    insufficient = client.get("/api/source/1").json()["distance_quality"]
    caution = client.get("/api/source/4").json()["distance_quality"]

    assert qualified["key"] == "qualified"
    assert insufficient["key"] == "insufficient"
    assert caution["key"] == "caution"
    assert "probabilite" not in caution["definition"].lower()


def test_dr3_publishes_no_distance_qualification(client):

    metadata = client.get("/api/metadata").json()

    assert metadata["distance_quality"]["available"] is False

    details = client.get("/api/source/0").json()

    assert details.get("distance_quality") is None
