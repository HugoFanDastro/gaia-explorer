import pandas as pd

from src.storage.cache import load_cache


def test_missing_cache(tmp_path):

    path = tmp_path / "missing.parquet"

    assert load_cache(path, ["source_id"]) is None


def test_corrupted_cache(tmp_path):

    path = tmp_path / "corrupted.parquet"

    path.write_bytes(b"INVALID PARQUET FILE")

    assert load_cache(path, ["source_id"]) is None


def test_valid_cache(tmp_path):

    path = tmp_path / "valid.parquet"

    original = pd.DataFrame({
        "source_id": [100, 200, 300],
        "parallax": [10.0, 20.0, 30.0]
    })

    original.to_parquet(path, index=False)

    result = load_cache(
        path,
        ["source_id", "parallax"]
    )

    pd.testing.assert_frame_equal(original, result)


def test_duplicate_sources(tmp_path):

    path = tmp_path / "duplicates.parquet"

    data = pd.DataFrame({
        "source_id": [100, 100, 200]
    })

    data.to_parquet(path, index=False)

    assert load_cache(path, ["source_id"]) is None


def test_missing_columns(tmp_path):

    path = tmp_path / "incomplete.parquet"

    data = pd.DataFrame({
        "source_id": [100, 200]
    })

    data.to_parquet(path, index=False)

    assert load_cache(
        path,
        ["source_id", "parallax"]
    ) is None


def test_missing_source_id(tmp_path):

    path = tmp_path / "missing_id.parquet"

    data = pd.DataFrame({
        "source_id": [100, None, 300]
    })

    data.to_parquet(path, index=False)

    assert load_cache(path, ["source_id"]) is None

import pytest

from unittest.mock import patch
from src.storage.cache import check_storage


def test_storage_limit():

    with patch(
        "src.storage.cache.get_storage_size",
        return_value=21 * 1024**3
    ):

        with pytest.raises(
            RuntimeError,
            match="Limite de stockage"
        ):
            check_storage()


def test_insufficient_disk_space():

    with patch(
        "src.storage.cache.get_storage_size",
        return_value=0
    ):

        with patch(
            "src.storage.cache.shutil.disk_usage"
        ) as disk:

            disk.return_value.free = 1024**3

            with pytest.raises(
                RuntimeError,
                match="Espace disque libre"
            ):
                check_storage()

from unittest.mock import patch

import pandas as pd
import pytest

from src.storage import cache


def test_atomic_write(monkeypatch, tmp_path):

    monkeypatch.setattr(
        cache,
        "check_storage",
        lambda *args, **kwargs: None
    )

    path = tmp_path / "catalogue.parquet"

    data = pd.DataFrame({
        "source_id": [1, 2, 3]
    })

    cache.save_cache(data, path)

    assert path.exists()

    result = pd.read_parquet(path)

    pd.testing.assert_frame_equal(
        result,
        data
    )

    assert not list(tmp_path.glob("*.tmp"))


def test_failed_write_preserves_old_file(
    monkeypatch,
    tmp_path
):

    monkeypatch.setattr(
        cache,
        "check_storage",
        lambda *args, **kwargs: None
    )

    path = tmp_path / "catalogue.parquet"

    original = pd.DataFrame({
        "source_id": [1, 2, 3]
    })

    replacement = pd.DataFrame({
        "source_id": [4, 5, 6]
    })

    cache.save_cache(original, path)

    with patch.object(
        pd.DataFrame,
        "to_parquet",
        side_effect=OSError("Erreur disque simulee")
    ):

        with pytest.raises(OSError):

            cache.save_cache(
                replacement,
                path
            )

    result = pd.read_parquet(path)

    pd.testing.assert_frame_equal(
        result,
        original
    )

    assert not list(tmp_path.glob("*.tmp"))


def test_storage_preflight(monkeypatch, tmp_path):

    path = tmp_path / "catalogue.parquet"

    data = pd.DataFrame({
        "source_id": [1, 2, 3]
    })

    with patch.object(
        cache,
        "check_storage",
        side_effect=RuntimeError(
            "Limite de stockage atteinte"
        )
    ):

        with patch.object(
            pd.DataFrame,
            "to_parquet"
        ) as mock_write:

            with pytest.raises(RuntimeError):

                cache.save_cache(data, path)

            mock_write.assert_not_called()

    assert not path.exists()

def test_failed_post_write_check_preserves_old_file(
    monkeypatch,
    tmp_path
):
    path = tmp_path / "catalogue.parquet"

    original = pd.DataFrame({
        "source_id": [1, 2, 3]
    })

    replacement = pd.DataFrame({
        "source_id": [4, 5, 6]
    })

    original.to_parquet(path, index=False)

    with patch.object(
        cache,
        "check_storage",
        side_effect=[
            None,
            RuntimeError("Budget disque depasse")
        ]
    ) as storage_check:

        with pytest.raises(
            RuntimeError,
            match="Budget disque depasse"
        ):
            cache.save_cache(replacement, path)

        assert storage_check.call_count == 2

    pd.testing.assert_frame_equal(
        pd.read_parquet(path),
        original
    )

    assert not list(tmp_path.glob("*.tmp"))


def test_subdivision_marker(monkeypatch, tmp_path):

    monkeypatch.setattr(
        cache,
        "check_storage",
        lambda *args, **kwargs: None
    )

    path = tmp_path / "pixel_00010.parquet"

    assert not cache.is_subdivided(path)

    cache.mark_subdivided(path)

    assert cache.is_subdivided(path)
    assert path.with_suffix(".split").read_bytes() == b"1"
    assert not list(tmp_path.glob("*.tmp"))


def test_subdivision_marker_idempotent(
    monkeypatch,
    tmp_path
):
    monkeypatch.setattr(
        cache,
        "check_storage",
        lambda *args, **kwargs: None
    )

    path = tmp_path / "pixel_00010.parquet"

    for _ in range(3):
        cache.mark_subdivided(path)

    assert cache.is_subdivided(path)
    assert len(list(tmp_path.glob("*.split"))) == 1
    assert not list(tmp_path.glob("*.tmp"))

def test_cleanup_acquisition_temporary_files(tmp_path):

    raw = tmp_path / "raw"
    cache_dir = tmp_path / "cache"

    region = (
        cache_dir
        / "gaia_dr3"
        / "level_2"
        / "radius_100_snr10_limit_10000"
    )

    raw.mkdir()
    region.mkdir(parents=True)

    token = "a" * 32

    temporary_files = [
        raw / f"gaia_dr3_full_sky_100pc.parquet.{token}.tmp",
        region / f"pixel_00010.parquet.{token}.tmp",
        region / f"pixel_00011.split.{token}.tmp"
    ]

    for path in temporary_files:
        path.write_bytes(b"partial")

    assert cache.cleanup_acquisition_temporary_files(
        raw,
        cache_dir
    ) == 3

    assert all(
        not path.exists()
        for path in temporary_files
    )


def test_cleanup_preserves_valid_and_unrelated_files(
    tmp_path
):

    raw = tmp_path / "raw"
    cache_dir = tmp_path / "cache"

    region = (
        cache_dir
        / "gaia_dr3"
        / "level_2"
        / "radius_100_snr10_limit_10000"
    )

    simbad = cache_dir / "simbad"

    raw.mkdir()
    region.mkdir(parents=True)
    simbad.mkdir()

    token = "b" * 32

    preserved = [
        raw / "gaia_dr3_full_sky_100pc.parquet",
        raw / "unknown.tmp",
        region / "pixel_00010.parquet",
        region / "pixel_00010.split",
        region / "pixel_00010.parquet.invalid.tmp",
        simbad / f"name_index.json.{token}.tmp"
    ]

    for path in preserved:
        path.write_bytes(b"preserve")

    assert cache.cleanup_acquisition_temporary_files(
        raw,
        cache_dir
    ) == 0

    for path in preserved:
        assert path.read_bytes() == b"preserve"


def test_cleanup_is_idempotent(tmp_path):

    raw = tmp_path / "raw"
    raw.mkdir()

    token = "c" * 32

    temporary = (
        raw
        / f"gaia_dr3_sample_100pc.parquet.{token}.tmp"
    )

    temporary.write_bytes(b"partial")

    assert cache.cleanup_acquisition_temporary_files(
        raw,
        tmp_path / "cache"
    ) == 1

    assert cache.cleanup_acquisition_temporary_files(
        raw,
        tmp_path / "cache"
    ) == 0


def test_cleanup_preserves_other_release(tmp_path):

    region = (
        tmp_path
        / "cache"
        / "gaia_dr4"
        / "level_2"
        / "radius_100_snr10_limit_10000"
    )

    region.mkdir(parents=True)

    token = "d" * 32

    temporary = (
        region
        / f"pixel_00010.parquet.{token}.tmp"
    )

    temporary.write_bytes(b"preserve")

    assert cache.cleanup_acquisition_temporary_files(
        tmp_path / "raw",
        tmp_path / "cache"
    ) == 0

    assert temporary.read_bytes() == b"preserve"
