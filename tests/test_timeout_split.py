from unittest.mock import patch
from src.catalogs.network import (
    RequestBudget,
    RequestBudgetExceededError
)
import pytest
import requests

from src.catalogs.gaia import (
    execute_query,
    RegionTimeoutError
)

from config.settings import MAX_RETRIES


@patch("src.catalogs.gaia.sleep")
@patch("src.catalogs.gaia.requests.post")
def test_timeout_triggers_split(mock_post, mock_sleep):

    mock_post.side_effect = requests.exceptions.ReadTimeout(
        "Timeout simule"
    )

    with pytest.raises(RegionTimeoutError):
        execute_query(
            "SELECT TOP 10 * FROM gaiadr3.gaia_source",
            split_on_timeout=True
        )

    assert mock_post.call_count == 2


@patch("src.catalogs.gaia.sleep")
@patch("src.catalogs.gaia.requests.post")
def test_timeout_without_split(mock_post, mock_sleep):

    mock_post.side_effect = requests.exceptions.ReadTimeout(
        "Timeout simule"
    )

    with pytest.raises(requests.exceptions.ReadTimeout):
        execute_query(
            "SELECT TOP 10 * FROM gaiadr3.gaia_source",
            split_on_timeout=False
        )

    assert mock_post.call_count == MAX_RETRIES


@patch("src.catalogs.gaia.sleep")
@patch("src.catalogs.gaia.requests.post")
def test_connection_error_does_not_split(mock_post, mock_sleep):

    mock_post.side_effect = requests.exceptions.ConnectionError(
        "Connexion indisponible"
    )

    with pytest.raises(requests.exceptions.ConnectionError):
        execute_query(
            "SELECT TOP 10 * FROM gaiadr3.gaia_source",
            split_on_timeout=True
        )

    assert mock_post.call_count == MAX_RETRIES

import pandas as pd

from src.catalogs import gaia


def make_stars(pixel, level):

    factor = 2 ** (59 - 2 * level)

    data = {
        column: [1.0]
        for column in gaia.COLUMNS
    }

    data["source_id"] = [pixel * factor + 1]
    data["parallax"] = [20.0]
    data["parallax_error"] = [1.0]

    return pd.DataFrame(data)


def test_recursive_timeout_split(monkeypatch, tmp_path):

    monkeypatch.setattr(gaia, "CACHE_DIR", tmp_path)

    monkeypatch.setattr(
        gaia,
        "check_storage",
        lambda: None
    )

    saved = []

    monkeypatch.setattr(
        gaia,
        "save_cache",
        lambda data, path: saved.append(data.copy())
    )

    children = [
        make_stars(pixel, 3)
        for pixel in range(40, 44)
    ]

    with patch.object(
        gaia,
        "execute_query",
        side_effect=[
            gaia.RegionTimeoutError("Timeout simule"),
            *children
        ]
    ) as mock_query:

        stars, downloaded, cached = gaia.fetch_region(
            pixel=10,
            level=2,
            radius_pc=100,
            limit=10000
        )

    assert len(stars) == 4
    assert downloaded == 4
    assert cached == 0
    assert mock_query.call_count == 5
    assert len(saved) == 4

    assert not stars["source_id"].duplicated().any()

    expected_ids = {
        int(child["source_id"].iloc[0])
        for child in children
    }

    assert set(stars["source_id"]) == expected_ids

    assert not list(tmp_path.rglob("*.split"))


def test_timeout_depth_limit(monkeypatch, tmp_path):

    monkeypatch.setattr(gaia, "CACHE_DIR", tmp_path)

    monkeypatch.setattr(
        gaia,
        "check_storage",
        lambda: None
    )

    with patch.object(
        gaia,
        "execute_query",
        side_effect=requests.exceptions.ReadTimeout(
            "Timeout simule"
        )
    ) as mock_query:

        with pytest.raises(requests.exceptions.ReadTimeout):

            gaia.fetch_region(
                pixel=10,
                level=2,
                radius_pc=100,
                limit=10000,
                timeout_depth=gaia.MAX_TIMEOUT_SPLITS
            )

    assert mock_query.call_count == 1

    assert mock_query.call_args.kwargs[
        "split_on_timeout"
    ] is False

def test_budget_shared_across_subdivision(
    monkeypatch,
    tmp_path
):

    monkeypatch.setattr(gaia, "CACHE_DIR", tmp_path)

    monkeypatch.setattr(
        gaia,
        "check_storage",
        lambda: None
    )

    monkeypatch.setattr(
        gaia,
        "sleep",
        lambda seconds: None
    )

    budget = RequestBudget(3)

    gaia.ACTIVE_REQUEST_BUDGET.set(budget)

    with patch.object(
        gaia.requests,
        "post"
    ) as post:

        post.return_value.iter_content.return_value = [
            b"simulated response"
        ]

        with patch.object(
            gaia,
            "parse_tap_response",
            side_effect=[
                gaia.RegionOverflowError(
                    "Subdivision simulee"
                ),
                make_stars(40, 3),
                make_stars(41, 3)
            ]
        ):

            with pytest.raises(
                RequestBudgetExceededError
            ):

                gaia.fetch_region(
                    pixel=10,
                    level=2,
                    radius_pc=100,
                    limit=10000
                )

        assert post.call_count == 3

    assert budget.used == 3
    assert budget.remaining == 0

    files = sorted(tmp_path.rglob("*.parquet"))

    assert len(files) == 2

    assert [file.name for file in files] == [
        "pixel_00040.parquet",
        "pixel_00041.parquet"
    ]

    for file, pixel in zip(files, [40, 41]):

        pd.testing.assert_frame_equal(
            pd.read_parquet(file),
            make_stars(pixel, 3)
        )

    assert len(list(tmp_path.rglob("*.split"))) == 1

    assert not list(tmp_path.rglob("*.tmp"))

def test_cached_region_with_exhausted_budget(
    monkeypatch,
    tmp_path
):

    monkeypatch.setattr(gaia, "CACHE_DIR", tmp_path)

    expected = make_stars(10, 2)

    path = (
        tmp_path
        / gaia.GAIA_CATALOGUE_PREFIX
        / "level_2"
        / "radius_100_snr10_limit_10000"
        / "pixel_00010.parquet"
    )

    path.parent.mkdir(parents=True)

    expected.to_parquet(path, index=False)

    budget = RequestBudget(1)
    budget.consume()

    gaia.ACTIVE_REQUEST_BUDGET.set(budget)

    with patch.object(
        gaia.requests,
        "post"
    ) as post:

        stars, downloaded, cached = gaia.fetch_region(
            pixel=10,
            level=2,
            radius_pc=100,
            limit=10000
        )

        post.assert_not_called()

    assert downloaded == 0
    assert cached == 1

    assert budget.used == 1
    assert budget.remaining == 0

    pd.testing.assert_frame_equal(
        stars,
        expected
    )

def write_recovery_cache(
    tmp_path,
    pixel,
    level,
    stars,
    limit=10000
):

    directory = (
        tmp_path
        / gaia.GAIA_CATALOGUE_PREFIX
        / f"level_{level}"
        / f"radius_100_snr10_limit_{limit}"
    )

    directory.mkdir(
        parents=True,
        exist_ok=True
    )

    path = directory / f"pixel_{pixel:05d}.parquet"

    stars.to_parquet(
        path,
        index=False
    )

    return path


def test_recover_complete_subdivision(
    monkeypatch,
    tmp_path
):

    monkeypatch.setattr(
        gaia, "CACHE_DIR", tmp_path
    )

    children = []

    for pixel in range(40, 44):

        stars = make_stars(pixel, 3)
        children.append(stars)

        write_recovery_cache(
            tmp_path, pixel, 3, stars
        )

    with patch.object(
        gaia, "execute_query"
    ) as query:

        with patch.object(
            gaia, "save_cache"
        ) as save:

            stars, downloaded, cached = (
                gaia.fetch_region(
                    pixel=10,
                    level=2,
                    radius_pc=100,
                    limit=10000
                )
            )

    query.assert_not_called()
    save.assert_not_called()

    assert downloaded == 0
    assert cached == 4

    pd.testing.assert_frame_equal(
        stars,
        pd.concat(
            children,
            ignore_index=True
        )
    )

    assert not list(tmp_path.rglob("*.split"))


@pytest.mark.parametrize(
    "problem",
    ["missing", "invalid", "saturated"]
)
def test_reject_incomplete_subdivision(
    monkeypatch,
    tmp_path,
    problem
):

    monkeypatch.setattr(
        gaia, "CACHE_DIR", tmp_path
    )

    for pixel in range(40, 44):

        stars = make_stars(pixel, 3)

        if pixel == 43:

            if problem == "missing":
                continue

            if problem == "invalid":
                stars["dec"] = 100.0

            if problem == "saturated":

                stars = pd.concat(
                    [stars] * 2,
                    ignore_index=True
                )

                stars.loc[1, "source_id"] += 1

        write_recovery_cache(
            tmp_path,
            pixel,
            3,
            stars,
            limit=2
        )

    with patch.object(
        gaia, "execute_query"
    ) as query:

        result = gaia.recover_cached_subtree(
            pixel=10,
            level=2,
            radius_pc=100,
            limit=2
        )

    assert result is None

    query.assert_not_called()


def test_recover_multilevel_subdivision(
    monkeypatch,
    tmp_path
):

    monkeypatch.setattr(
        gaia, "CACHE_DIR", tmp_path
    )

    children = []

    for pixel in range(40, 43):

        stars = make_stars(pixel, 3)
        children.append(stars)

        write_recovery_cache(
            tmp_path, pixel, 3, stars
        )

    for pixel in range(172, 176):

        stars = make_stars(pixel, 4)
        children.append(stars)

        write_recovery_cache(
            tmp_path, pixel, 4, stars
        )

    with patch.object(
        gaia, "execute_query"
    ) as query:

        stars, downloaded, cached = (
            gaia.fetch_region(
                pixel=10,
                level=2,
                radius_pc=100,
                limit=10000
            )
        )

    query.assert_not_called()

    assert downloaded == 0
    assert cached == 7

    pd.testing.assert_frame_equal(
        stars,
        pd.concat(
            children,
            ignore_index=True
        )
    )


def test_recover_empty_subdivision(
    monkeypatch,
    tmp_path
):

    monkeypatch.setattr(
        gaia, "CACHE_DIR", tmp_path
    )

    for pixel in range(40, 44):

        stars = make_stars(
            pixel, 3
        ).iloc[:0]

        write_recovery_cache(
            tmp_path, pixel, 3, stars
        )

    with patch.object(
        gaia, "execute_query"
    ) as query:

        stars, downloaded, cached = (
            gaia.fetch_region(
                pixel=10,
                level=2,
                radius_pc=100,
                limit=10000
            )
        )

    query.assert_not_called()

    assert stars.empty
    assert downloaded == 0
    assert cached == 4

    assert stars["source_id"].dtype == "int64"

def test_incomplete_subdivision_falls_back_to_query(
    monkeypatch,
    tmp_path
):

    monkeypatch.setattr(
        gaia, "CACHE_DIR", tmp_path
    )

    monkeypatch.setattr(
        gaia, "check_storage", lambda: None
    )

    for pixel in range(40, 43):

        write_recovery_cache(
            tmp_path,
            pixel,
            3,
            make_stars(pixel, 3)
        )

    expected = make_stars(10, 2)

    with patch.object(
        gaia,
        "execute_query",
        return_value=expected
    ) as query:

        with patch.object(
            gaia, "save_cache"
        ) as save:

            stars, downloaded, cached = (
                gaia.fetch_region(
                    pixel=10,
                    level=2,
                    radius_pc=100,
                    limit=10000
                )
            )

    query.assert_called_once()
    save.assert_called_once()

    assert downloaded == 1
    assert cached == 0

    pd.testing.assert_frame_equal(
        stars, expected
    )


def test_mixed_region_contributes_to_eta(
    monkeypatch,
    capsys
):

    monkeypatch.setattr(
        gaia, "TEST_PIXELS", 2
    )

    monkeypatch.setattr(
        gaia,
        "get_storage_size",
        lambda: 0
    )

    pixels = [
        0,
        (12 * 4**gaia.HEALPIX_LEVEL) // 2
    ]

    with patch.object(
        gaia,
        "fetch_region",
        side_effect=[
            (
                make_stars(
                    pixels[0],
                    gaia.HEALPIX_LEVEL
                ),
                1,
                1
            ),
            (
                make_stars(
                    pixels[1],
                    gaia.HEALPIX_LEVEL
                ),
                0,
                1
            )
        ]
    ):

        with patch.object(
            gaia,
            "perf_counter",
            side_effect=[
                0.0,
                0.0,
                10.0,
                10.0,
                10.0,
                11.0,
                11.0,
                11.0
            ]
        ):

            stars = gaia._fetch_nearby_stars(
                full_sky=False
            )

    output = capsys.readouterr().out

    assert len(stars) == 2

    mixed_line = next(
        line
        for line in output.splitlines()
        if "| MIXTE |" in line
    )

    assert "Restant : ~0min 10s" in mixed_line
    assert "Debit : N/A" in mixed_line
