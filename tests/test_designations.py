"""Designations multiples : cache, classement, etats et verification d'association."""

import json

import pandas as pd
import pytest

from src.catalogs.simbad import SimbadUnavailableError
from src.science.designations import (
    AstronomicalDesignations,
    build_designations,
    classify,
    common_name
)
from src.storage.designation_cache import DesignationCache


PROXIMA_IDENTIFIERS = [
    "NAME Proxima Centauri",
    "NAME Proxima Cen",
    "GJ 551",
    "HIP 70890",
    "Gaia DR3 5853498713190525696",
    "2MASS J1430_DA_VERIFIER",
    "V* V645 Cen"
]


def make_catalogue():

    return pd.DataFrame({"source_id": [5853498713190525696, 4472832130942575872]})


def make_cache(tmp_path):
    return DesignationCache(tmp_path / "designations.json")


def make_payload(identifiers=None, gaia_id="5853498713190525696"):

    return {
        "gaia_id": gaia_id,
        "identifiers": list(
            PROXIMA_IDENTIFIERS if identifiers is None else identifiers
        ),
        "provider": "SIMBAD",
        "server": "simbad.cds.unistra.fr",
        "fetched_at": "2026-12-03T20:00:00+00:00"
    }


def test_classement_des_designations():

    designations = build_designations(PROXIMA_IDENTIFIERS)

    kinds = [item["kind"] for item in designations]

    assert kinds[0] == "name"
    assert kinds[1] == "name"

    values = [item["value"] for item in designations]

    assert values.index("HIP 70890") < values.index("2MASS J1430_DA_VERIFIER")

    assert common_name(designations) == "Proxima Centauri"


def test_classement_des_prefixes_specialises():

    assert classify("NAME Barnard's Star")["kind"] == "name"
    assert classify("HIP 87937")["catalog"] == "Hipparcos"
    assert classify("GJ 699")["catalog"] == "Gliese-Jahreiss"
    assert classify("V* V2500 Oph")["catalog"] == "Étoile variable"
    assert classify("Gaia DR2 4472832130942575872")["catalog"] == "Gaia DR2"
    assert classify("** BUG 1")["catalog"] == "Système double (WDS)"
    assert classify("Identifiant inconnu")["catalog"] == "Autre catalogue"


def test_doublons_exacts_elimines_sans_fusion():

    designations = build_designations(
        ["HIP 70890", "HIP 70890", "GJ 551", "GJ 552"]
    )

    values = [item["value"] for item in designations]

    assert values.count("HIP 70890") == 1
    assert "GJ 551" in values and "GJ 552" in values


def test_cache_persistant_et_recherche(tmp_path):

    path = tmp_path / "designations.json"

    cache = DesignationCache(path)

    cache.put("5853498713190525696", make_payload())

    assert path.exists()

    reloaded = DesignationCache(path)

    assert len(reloaded) == 1

    entry = reloaded.get("5853498713190525696")

    assert entry["provider"] == "SIMBAD"
    assert "NAME Proxima Centauri" in entry["identifiers"]

    # Repliage : casse, accents, apostrophes, article initial.
    assert reloaded.find("hip 70890") == ["5853498713190525696"]
    assert reloaded.find("HIP 70890") == ["5853498713190525696"]


def test_cache_indexe_les_noms_replies(tmp_path):

    cache = make_cache(tmp_path)

    cache.put(
        "4472832130942575872",
        {
            **make_payload(
                ["NAME Barnard's Star", "GJ 699"],
                gaia_id="4472832130942575872"
            )
        }
    )

    assert cache.find("etoile de barnard") == []
    assert cache.find("Barnard\u2019s Star") == ["4472832130942575872"]


def test_cache_refuse_une_entree_invalide(tmp_path):

    cache = make_cache(tmp_path)

    with pytest.raises(ValueError):
        cache.put("5853498713190525696", make_payload([]))

    with pytest.raises(ValueError):
        cache.put("5853498713190525696", {**make_payload(), "provider": "Autre"})

    with pytest.raises(ValueError):
        cache.put("abc", make_payload())


def test_cache_corrompu_signale(tmp_path):

    path = tmp_path / "designations.json"

    path.write_text(json.dumps({"5853498713190525696": {"gaia_id": "1"}}), encoding="utf-8")

    with pytest.raises(RuntimeError):
        DesignationCache(path)


def test_designations_depuis_le_cache(tmp_path):

    cache = make_cache(tmp_path)

    cache.put("5853498713190525696", make_payload())

    service = AstronomicalDesignations(
        make_catalogue(),
        cache,
        resolver=pytest.fail
    )

    result = service.for_index(0)

    assert result["status"] == "ok"
    assert result["from_cache"] is True
    assert result["common_name"] == "Proxima Centauri"
    assert result["count"] == len(PROXIMA_IDENTIFIERS)


def test_hors_ligne_sans_cache(tmp_path):

    service = AstronomicalDesignations(
        make_catalogue(),
        make_cache(tmp_path),
        resolver=pytest.fail
    )

    result = service.for_index(1, offline=True)

    assert result["status"] == "offline_unavailable"
    assert result["designations"] == []


def test_service_indisponible_n_est_pas_une_absence(tmp_path):

    class Resolver:

        def resolve_designations(self, source_id):
            raise SimbadUnavailableError("hors ligne")

    service = AstronomicalDesignations(
        make_catalogue(),
        make_cache(tmp_path),
        Resolver()
    )

    result = service.for_index(0)

    assert result["status"] == "service_unavailable"
    assert result["count"] == 0


def test_reponse_non_verifiee_n_est_pas_stockee(tmp_path):

    class Resolver:

        def resolve_designations(self, source_id):
            return {
                "status": "unverified",
                "identifiers": []
            }

    cache = make_cache(tmp_path)

    service = AstronomicalDesignations(make_catalogue(), cache, Resolver())

    result = service.for_index(0)

    assert result["status"] == "unverified"
    assert len(cache) == 0


def test_reponse_verifiee_est_stockee_et_servie(tmp_path):

    class Resolver:

        def resolve_designations(self, source_id):

            assert source_id == "5853498713190525696"

            return {
                "status": "ok",
                "identifiers": list(PROXIMA_IDENTIFIERS),
                "server": "simbad.cds.unistra.fr",
                "fetched_at": "2026-12-03T20:00:00+00:00"
            }

    cache = make_cache(tmp_path)

    service = AstronomicalDesignations(make_catalogue(), cache, Resolver())

    first = service.for_index(0)

    assert first["status"] == "ok"
    assert first["from_cache"] is False
    assert len(cache) == 1

    second = service.for_index(0)

    assert second["status"] == "ok"
    assert second["from_cache"] is True


def test_index_hors_bornes(tmp_path):

    service = AstronomicalDesignations(make_catalogue(), make_cache(tmp_path), pytest.fail)

    with pytest.raises(IndexError):
        service.for_index(5)


def test_identifiant_gaia_reste_exact(tmp_path):
    """Un identifiant ne doit jamais transiter par un float64."""

    # Une colonne flottante reproduit le catalogue reel : `iloc[ligne]`
    # convertit alors l'identifiant en float64 et perd ses derniers chiffres.
    catalogue = pd.DataFrame({
        "source_id": [5853498713190525696, 4472832130942575872],
        "distance_pc": [1.3, 5.6]
    })

    service = AstronomicalDesignations(
        catalogue,
        make_cache(tmp_path),
        resolver=pytest.fail
    )

    assert service.source_id_for(0) == "5853498713190525696"
    assert service.source_id_for(1) == "4472832130942575872"
