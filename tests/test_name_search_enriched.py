"""Recherche enrichie : alias verifies, designations en cache, ambiguites, hors ligne."""

import pandas as pd
import pytest

from src.catalogs.simbad import SimbadResolver, SimbadUnavailableError
from src.science.designations import AstronomicalDesignations
from src.science.name_search import AstronomicalNameSearch
from src.science.search import SourceSearch
from src.storage.designation_cache import DesignationCache
from src.storage.name_cache import NameCache


PROXIMA = "5853498713190525696"
BARNARD = "4472832130942575872"


class FakeResolver:

    def __init__(self, responses=None):

        self.calls = []
        self.responses = responses or {}

    def resolve(self, name):

        self.calls.append(name)

        return self.responses.get(
            name,
            {"status": "not_found", "gaia_ids": []}
        )


def make_catalogue():

    return pd.DataFrame({"source_id": [int(PROXIMA), int(BARNARD)]})


def make_engine(tmp_path, resolver):

    cache = DesignationCache(tmp_path / "designations.json")
    names = NameCache(tmp_path / "names.json")

    catalogue = make_catalogue()

    designations = AstronomicalDesignations(
        catalogue,
        cache,
        resolver
    )

    return AstronomicalNameSearch(
        SourceSearch(catalogue),
        resolver,
        names,
        designations=designations
    )


def resolved(source_id, name):

    return {
        "query": name,
        "status": "resolved",
        "gaia_ids": [source_id],
        "identifiers": [
            f"NAME {name}",
            "Gaia DR3 " + source_id,
            "HIP 70890"
        ],
        "provider": "SIMBAD",
        "gaia_release": "DR3",
        "server": "simbad.cds.unistra.fr",
        "resolved_at": "2026-12-03T20:00:00+00:00"
    }


def test_alias_francais_interroge_le_bon_nom(tmp_path):

    resolver = FakeResolver({
        "Proxima Centauri": resolved(PROXIMA, "Proxima Centauri")
    })

    engine = make_engine(tmp_path, resolver)

    result = engine.search("Proxima du Centaure")

    assert resolver.calls == ["Proxima Centauri"]
    assert result["status"] == "found"
    assert result["index"] == 0
    assert result["alias_of"] == "Proxima Centauri"
    assert result["alias_note"]


def test_alias_reutilise_le_cache_ensuite(tmp_path):

    resolver = FakeResolver({
        "Proxima Centauri": resolved(PROXIMA, "Proxima Centauri")
    })

    engine = make_engine(tmp_path, resolver)

    engine.search("Proxima du Centaure")

    resolver.calls.clear()

    offline = engine.search("Proxima du Centaure", offline=True)

    assert resolver.calls == []
    assert offline["status"] == "found"
    assert offline["from_cache"] is True


def test_alias_hors_ligne_sans_cache(tmp_path):

    resolver = FakeResolver()

    engine = make_engine(tmp_path, resolver)

    result = engine.search("etoile de Barnard", offline=True)

    assert result["status"] == "offline_unavailable"
    assert resolver.calls == []


def test_designation_en_cache_trouve_la_source_hors_ligne(tmp_path):

    resolver = FakeResolver()

    engine = make_engine(tmp_path, resolver)

    engine.designations.remember(
        PROXIMA,
        ["NAME Proxima Centauri", "HIP 70890", "GJ 551"],
        "2026-12-03T20:00:00+00:00",
        "simbad.cds.unistra.fr"
    )

    for query in ("HIP 70890", "hip 70890", "GJ 551"):

        result = engine.search(query, offline=True)

        assert result["status"] == "found", query
        assert result["index"] == 0
        assert result["origin"] == "designations"

    assert resolver.calls == []


def test_nom_usuel_sans_prefixe_est_recherchable(tmp_path):

    resolver = FakeResolver()

    engine = make_engine(tmp_path, resolver)

    engine.designations.remember(
        PROXIMA,
        ["NAME Proxima Centauri"],
        "2026-12-03T20:00:00+00:00"
    )

    result = engine.search("proxima centauri", offline=True)

    assert result["status"] == "found"
    assert result["index"] == 0


def test_accents_et_casse_du_cache(tmp_path):

    resolver = FakeResolver({
        "Betelgeuse": resolved(BARNARD, "Betelgeuse")
    })

    engine = make_engine(tmp_path, resolver)

    assert engine.search("Betelgeuse")["status"] == "found"

    result = engine.search("BETELGEUSE", offline=True)

    assert result["status"] == "found"
    assert result["from_cache"] is True


def test_designation_ambigue_propose_des_candidats(tmp_path):

    resolver = FakeResolver()

    engine = make_engine(tmp_path, resolver)

    engine.designations.remember(
        PROXIMA,
        ["GJ 1", "NAME Proxima Centauri"],
        "2026-12-03T20:00:00+00:00"
    )

    engine.designations.remember(
        BARNARD,
        ["GJ 1", "NAME Barnard's Star"],
        "2026-12-03T20:00:00+00:00"
    )

    result = engine.search("GJ 1", offline=True)

    assert result["status"] == "ambiguous"
    assert len(result["candidates"]) == 2
    assert {candidate["index"] for candidate in result["candidates"]} == {0, 1}


def test_designation_hors_catalogue_local(tmp_path):

    resolver = FakeResolver()

    engine = make_engine(tmp_path, resolver)

    engine.designations.remember(
        "1234567890123456789",
        ["HIP 1"],
        "2026-12-03T20:00:00+00:00"
    )

    result = engine.search("HIP 1", offline=True)

    assert result["status"] == "not_in_local_catalogue"
    assert result["index"] is None


def test_recherches_successives_independantes(tmp_path):

    resolver = FakeResolver({
        "Proxima Centauri": resolved(PROXIMA, "Proxima Centauri"),
        "Barnard's Star": resolved(BARNARD, "Barnard's Star")
    })

    engine = make_engine(tmp_path, resolver)

    first = engine.search("Proxima du Centaure")
    second = engine.search("etoile de Barnard")

    assert first["index"] == 0
    assert second["index"] == 1
    assert first["query"] == "Proxima du Centaure"
    assert second["query"] == "etoile de Barnard"


def test_simbad_indisponible_remonte(tmp_path):

    class DownResolver(FakeResolver):

        def resolve(self, name):
            raise SimbadUnavailableError("indisponible")

    engine = make_engine(tmp_path, DownResolver())

    with pytest.raises(SimbadUnavailableError):
        engine.search("Objet inconnu")


class MonkeyResolver(SimbadResolver):

    def __init__(self, identifiers, error=None):

        super().__init__(servers=("test",), timeout=1, max_concurrent=1)

        self.identifiers = identifiers
        self.error = error
        self.queried = []

    def _query_identifiers(self, identifier):

        self.queried.append(identifier)

        if self.error is not None:
            raise self.error

        return self.identifiers, "test"


def test_resolve_designations_verifie_l_identifiant():

    resolver = MonkeyResolver([
        "NAME Proxima Centauri",
        "Gaia DR3 " + PROXIMA
    ])

    result = resolver.resolve_designations(PROXIMA)

    assert resolver.queried == ["Gaia DR3 " + PROXIMA]
    assert result["status"] == "ok"
    assert "Gaia DR3 " + PROXIMA in result["identifiers"]
    assert result["fetched_at"]


def test_resolve_designations_refuse_une_reponse_etrangere():

    resolver = MonkeyResolver(["NAME Autre Etoile"])

    result = resolver.resolve_designations(PROXIMA)

    assert result["status"] == "unverified"
    assert result["identifiers"] == []


def test_resolve_designations_identifiant_invalide():

    resolver = MonkeyResolver([])

    with pytest.raises(ValueError):
        resolver.resolve_designations("abc")

    with pytest.raises(ValueError):
        resolver.resolve_designations("0")


def test_resolve_designations_remonte_l_indisponibilite():

    resolver = MonkeyResolver(
        [],
        error=SimbadUnavailableError("hors ligne")
    )

    with pytest.raises(SimbadUnavailableError):
        resolver.resolve_designations(PROXIMA)
