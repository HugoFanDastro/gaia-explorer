import json
import pytest

from src.storage.name_cache import (
    NameCache,
    normalize_name
)


@pytest.fixture
def cache(tmp_path, monkeypatch):

    monkeypatch.setattr(
        "src.storage.name_cache.check_storage",
        lambda *args, **kwargs: None
    )

    return NameCache(
        tmp_path / "name_index.json"
    )


@pytest.fixture
def result():

    return {
        "query": "Proxima Centauri",
        "status": "resolved",
        "gaia_ids": ["5853498713190525696"],
        "provider": "SIMBAD",
        "server": "test"
    }


def test_normalization():

    assert normalize_name(
        "  PROXIMA   Centauri "
    ) == "proxima centauri"


def test_empty_cache(cache):

    assert len(cache) == 0
    assert cache.get("Unknown") is None


def test_save_and_load(cache, result):

    assert cache.put(result)

    restored = NameCache(cache.path)

    assert len(restored) == 1

    assert restored.get(
        "proxima centauri"
    ) == {
               **result,
               "gaia_release": "DR3"
           }


def test_no_negative_cache(cache):

    assert not cache.put({
        "query": "Unknown",
        "status": "not_found",
        "gaia_ids": []
    })

    assert len(cache) == 0


def test_no_ambiguous_cache(cache):

    assert not cache.put({
        "query": "Unknown",
        "status": "ambiguous",
        "gaia_ids": ["123", "456"]
    })


def test_invalid_id(cache, result):

    result["gaia_ids"] = ["abc"]

    with pytest.raises(ValueError):

        cache.put(result)


def test_corrupted_cache(tmp_path):

    path = tmp_path / "cache.json"

    path.write_text(
        "invalid JSON",
        encoding="utf-8"
    )

    with pytest.raises(RuntimeError):

        NameCache(path)


def test_atomic_write_failure(
    cache,
    result,
    monkeypatch
):

    cache.put(result)

    previous = cache.path.read_bytes()

    def fail(*args, **kwargs):

        raise RuntimeError("Storage failure")

    monkeypatch.setattr(
        "src.storage.name_cache.check_storage",
        fail
    )

    updated = dict(result)

    updated["query"] = "Another star"

    with pytest.raises(RuntimeError):

        cache.put(updated)

    assert cache.path.read_bytes() == previous

    assert len(cache) == 1

    assert cache.get("Another star") is None

def test_legacy_dr3_cache(cache, result):

    cache.path.write_text(
        json.dumps({
            "proxima centauri": result
        }),
        encoding="utf-8"
    )

    previous = cache.path.read_bytes()

    restored = NameCache(cache.path)

    assert restored.get("Proxima Centauri") == result
    assert cache.path.read_bytes() == previous


def test_reject_incompatible_release_on_write(
    cache, result
):

    cache.put(result)

    previous = cache.path.read_bytes()

    incompatible = {
        **result,
        "gaia_release": "DR4"
    }

    with pytest.raises(ValueError, match="Version Gaia"):
        cache.put(incompatible)

    assert cache.path.read_bytes() == previous
    assert len(cache) == 1
    assert cache.get(
        "Proxima Centauri"
    )["gaia_release"] == "DR3"


def test_reject_incompatible_release_on_load(
    cache, result
):

    cache.path.write_text(
        json.dumps({
            "proxima centauri": {
                **result,
                "gaia_release": "DR4"
            }
        }),
        encoding="utf-8"
    )

    previous = cache.path.read_bytes()

    with pytest.raises(RuntimeError, match="Version Gaia"):
        NameCache(cache.path)

    assert cache.path.read_bytes() == previous


def test_put_isolates_input_object(cache, result):

    original_id = result["gaia_ids"][0]

    cache.put(result)

    result["gaia_ids"][0] = "999"
    result["provider"] = "Modified"

    stored = cache.get("Proxima Centauri")

    assert stored["gaia_ids"] == [original_id]
    assert stored["provider"] == "SIMBAD"

    restored = NameCache(cache.path)

    assert restored.get("Proxima Centauri") == stored


def test_get_isolates_returned_object(cache, result):

    cache.put(result)

    retrieved = cache.get("Proxima Centauri")

    retrieved["gaia_ids"][0] = "999"
    retrieved["provider"] = "Modified"

    stored = cache.get("Proxima Centauri")

    assert stored["gaia_ids"] == result["gaia_ids"]
    assert stored["provider"] == "SIMBAD"


def test_release_cache_isolation(
    cache, result, monkeypatch
):

    cache.put(result)

    previous = cache.path.read_bytes()

    monkeypatch.setattr(
        "src.storage.name_cache.GAIA_RELEASE",
        "DR4"
    )

    dr4_cache = NameCache(
        cache.path.with_name("name_index_dr4.json")
    )

    assert len(dr4_cache) == 0

    dr4_result = {
        **result,
        "gaia_ids": ["456"],
        "gaia_release": "DR4"
    }

    assert dr4_cache.put(dr4_result)

    assert dr4_cache.get(
        "Proxima Centauri"
    )["gaia_ids"] == ["456"]

    assert cache.path.read_bytes() == previous

    assert cache.get(
        "Proxima Centauri"
    )["gaia_ids"] == result["gaia_ids"]


def test_dr4_rejects_legacy_dr3_entries(
    cache, result, monkeypatch
):

    cache.path.write_text(
        json.dumps({
            "proxima centauri": result
        }),
        encoding="utf-8"
    )

    monkeypatch.setattr(
        "src.storage.name_cache.GAIA_RELEASE",
        "DR4"
    )

    with pytest.raises(RuntimeError, match="Version Gaia"):
        NameCache(cache.path)
