"""Suggestions locales de noms : paliers, integrite des identifiants, limites.

Les caches sont simules avec la meme forme que les fichiers reels
(``name_index.json`` et ``designations.json``) pour ne dependre d'aucune donnee
locale ni d'aucun acces reseau.
"""

import json

import pytest

from src.science.name_suggestions import (
    DEFAULT_LIMIT,
    FUZZY_MAX_DISTANCE,
    NameSuggestions,
    edit_distance,
    fold_match,
    match_entry,
    tokens_of
)
from src.science.name_normalization import fold_designation


PROXIMA = "5853498713190525696"

BARNARD = "4472832130942575872"

ROSS = "3796072592206250624"

WOLF = "3864972938605115520"

UNKNOWN = "1234567890123456789"


NAME_ENTRIES = {

    "proxima centauri": {
        "query": "Proxima Centauri",
        "gaia_ids": [PROXIMA],
        "identifiers": []
    },

    "barnard's star": {
        "query": "Barnard's Star",
        "gaia_ids": [BARNARD],
        "identifiers": []
    },

    "ross 128": {
        "query": "Ross 128",
        "gaia_ids": [ROSS],
        "identifiers": []
    },

    "proxima": {
        "query": "Proxima",
        "gaia_ids": [PROXIMA],
        "identifiers": []
    },

    "wolf 359": {
        "query": "Wolf 359",
        "gaia_ids": [WOLF],
        "identifiers": []
    },

    "hip 87937": {
        "query": "HIP 87937",
        "gaia_ids": [BARNARD],
        "identifiers": []
    },

    "objet hors catalogue": {
        "query": "Objet hors catalogue",
        "gaia_ids": [UNKNOWN],
        "identifiers": []
    }
}


DESIGNATION_ENTRIES = {

    BARNARD: {
        "gaia_id": BARNARD,
        "identifiers": ["HIP 87937", "NAME Barnard's star", "NAME Barnard Star"]
    },

    PROXIMA: {
        "gaia_id": PROXIMA,
        "identifiers": [
            "HIP 70890",
            "NAME Proxima Cen",
            "NAME Proxima",
            "NAME Proxima Centauri"
        ]
    },

    ROSS: {
        "gaia_id": ROSS,
        "identifiers": ["NAME Ross 128", "HIP 57548"]
    }
}


class FakeNameCache:

    def __init__(self, entries=None):

        self.entries = dict(NAME_ENTRIES if entries is None else entries)

    def get_loose(self, name):

        folded = fold_match(name)

        for key, entry in self.entries.items():

            if fold_match(key) == folded:
                return json.loads(json.dumps(entry))

        return None


class FakeDesignations:

    def __init__(self, entries=None):

        self.entries = dict(
            DESIGNATION_ENTRIES if entries is None else entries
        )

    def find(self, designation):

        folded = fold_designation(designation)

        matches = set()

        for gaia_id, entry in self.entries.items():

            for identifier in entry["identifiers"]:

                variants = [fold_designation(identifier)]

                if identifier.startswith("NAME "):
                    variants.append(fold_designation(identifier[5:]))

                if folded in variants:
                    matches.add(gaia_id)

        return sorted(matches, key=int)


class FakeCatalogueSearch:

    def __init__(self, ids=None):

        ids = [PROXIMA, BARNARD, ROSS, WOLF] if ids is None else ids

        self.positions = {
            str(gaia_id): index
            for index, gaia_id in enumerate(ids)
        }

    def search(self, value):

        return self.positions.get(str(value))


@pytest.fixture
def service():

    return NameSuggestions(
        FakeNameCache(),
        FakeCatalogueSearch(),
        FakeDesignations()
    )


def labels(response):

    return [candidate["label"] for candidate in response["candidates"]]


def first(response):

    assert response["candidates"]

    return response["candidates"][0]


# --- repliage et distance ------------------------------------------------


def test_fold_removes_apostrophes_not_words():

    assert fold_match("Barnard's Star") == "barnards star"

    assert fold_match("NAME Barnard's star") == "barnards star"

    assert fold_match("Étoile de Barnard") == "etoile de barnard"

    assert tokens_of("barnards star") == ("barnards", "star")


def test_edit_distance_is_bounded():

    assert edit_distance("proxma", "proxima") == 1

    assert edit_distance("barnrd", "barnards") == 2

    assert edit_distance("abc", "xyz", 1) == 2


# --- paliers demandes ----------------------------------------------------


def test_exact_name(service):

    response = service.suggest("Proxima")

    candidate = first(response)

    assert candidate["label"] == "Proxima"
    assert candidate["match"] == "exact"
    assert candidate["gaia_id"] == PROXIMA


def test_exact_french_alias(service):

    response = service.suggest("Étoile de Barnard")

    candidate = first(response)

    assert candidate["gaia_id"] == BARNARD
    assert candidate["match"] == "alias"


def test_alias_without_accent(service):

    assert first(service.suggest("etoile de barnard"))["gaia_id"] == BARNARD


def test_partial_name_barnard(service):

    response = service.suggest("Barnard")

    candidate = first(response)

    assert candidate["gaia_id"] == BARNARD
    assert candidate["match"] == "prefix"


def test_prefix_barn(service):

    assert first(service.suggest("barn"))["gaia_id"] == BARNARD


def test_prefix_ross(service):

    candidate = first(service.suggest("Ross"))

    assert candidate["gaia_id"] == ROSS
    assert candidate["match"] == "prefix"


def test_exact_designation_hip(service):

    response = service.suggest("HIP 70890")

    candidate = first(response)

    assert candidate["gaia_id"] == PROXIMA
    assert candidate["match"] == "exact"


def test_typo_proxma(service):

    candidate = first(service.suggest("proxma"))

    assert candidate["gaia_id"] == PROXIMA
    assert candidate["match"] == "approximate"


def test_typo_barnrd(service):

    candidate = first(service.suggest("barnrd"))

    assert candidate["gaia_id"] == BARNARD
    assert candidate["match"] == "approximate"


def test_two_words_partial(service):

    candidate = first(service.suggest("barnard star"))

    assert candidate["gaia_id"] == BARNARD
    assert candidate["match"] in ("prefix", "partial", "exact")


# --- classement ----------------------------------------------------------


def test_exact_ranks_before_prefix_and_alias(service):

    response = service.suggest("proxima")

    order = [
        (candidate["match"], candidate["label"])
        for candidate in response["candidates"]
    ]

    tiers = [match for match, _ in order]

    assert tiers == sorted(
        tiers,
        key=lambda tier: ["exact", "alias", "prefix", "partial",
                          "approximate"].index(tier)
    )


def test_results_are_deduplicated_by_source(service):

    response = service.suggest("Barnard")

    ids = [candidate["gaia_id"] for candidate in response["candidates"]]

    assert ids.count(BARNARD) == 1


def test_limit_is_applied(service):

    response = service.suggest("p", limit=3)

    assert response["candidates"] == []

    response = service.suggest("pro", limit=1)

    assert len(response["candidates"]) == 1
    assert response["limit"] == 1


def test_limit_is_clamped(service):

    assert service.suggest("pro", limit=0)["limit"] == 1
    assert service.suggest("pro", limit=999)["limit"] == 20
    assert service.suggest("pro")["limit"] == DEFAULT_LIMIT


# --- integrite des identifiants -----------------------------------------


def test_gaia_id_stays_textual(service):

    response = service.suggest("Barnard")

    candidate = first(response)

    assert isinstance(candidate["gaia_id"], str)
    assert candidate["gaia_id"] == BARNARD
    assert int(candidate["gaia_id"]) == int(BARNARD)

    payload = json.dumps(response)

    # Une conversion flottante perdrait les derniers chiffres.
    assert BARNARD in payload
    assert "4472832130942575872.0" not in payload
    assert PROXIMA == "5853498713190525696"
    assert float(PROXIMA) != int(PROXIMA)

    index = candidate["index"]

    assert isinstance(index, int)
    assert not isinstance(index, bool)


# --- garde-fous ----------------------------------------------------------


def test_digits_are_not_suggested(service):

    assert service.suggest(PROXIMA)["candidates"] == []
    assert service.suggest("44728")["candidates"] == []


def test_short_query_returns_nothing(service):

    assert service.suggest("b")["candidates"] == []


def test_empty_query_is_rejected(service):

    with pytest.raises(ValueError):

        service.suggest("   ")


def test_response_is_explicitly_local(service):

    response = service.suggest("barn")

    assert response["status"] == "ok"
    assert response["local_only"] is True
    assert "SIMBAD" in response["notice"]
    assert response["count"] == len(response["candidates"])

    # Aucune selection automatique : le service ne renvoie que des candidats.
    assert "index" not in response
    assert all("index" in candidate for candidate in response["candidates"])


def test_source_outside_catalogue_is_hidden(service):

    assert service.suggest("objet hors")["candidates"] == []


def test_suggestions_do_not_touch_caches(service):

    before = (
        json.dumps(service.name_cache.entries, sort_keys=True),
        json.dumps(service.designations.entries, sort_keys=True)
    )

    service.suggest("barn")
    service.suggest("proxma")

    after = (
        json.dumps(service.name_cache.entries, sort_keys=True),
        json.dumps(service.designations.entries, sort_keys=True)
    )

    assert before == after


def test_index_follows_cache_growth(service):

    assert service.suggest("kapteyn")["candidates"] == []

    service.name_cache.entries["kapteyn's star"] = {
        "query": "Kapteyn's Star",
        "gaia_ids": ["3864972938605115520"],
        "identifiers": []
    }

    response = service.suggest("kapteyn")

    assert first(response)["label"] == "Kapteyn's Star"


def test_fuzzy_needs_matching_initial():

    entry = {
        "label": "Barnard's Star",
        "folded": "barnards star",
        "variants": ("barnards star",),
        "gaia_id": BARNARD,
        "kind": "name",
        "origin": "cache",
        "alias": None
    }

    # Meme longueur, une lettre d'ecart, mais autre initiale : refuse.
    assert match_entry("yarnards", entry) is None
    assert match_entry("barnards star", entry) == ("exact", 0)
    assert match_entry("barnards", entry) == ("prefix", 5)
    assert match_entry("barnads", entry)[0] == "approximate"
    assert FUZZY_MAX_DISTANCE == 2
