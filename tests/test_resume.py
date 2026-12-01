from unittest.mock import patch

import pandas as pd
import pytest

from src.catalogs import gaia
from src.storage import cache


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


def test_resume_after_interruption(monkeypatch, tmp_path):

    monkeypatch.setattr(gaia, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(gaia, "HEALPIX_LEVEL", 2)
    monkeypatch.setattr(gaia, "TEST_PIXELS", 4)

    monkeypatch.setattr(
        gaia,
        "check_storage",
        lambda: None
    )

    monkeypatch.setattr(
        cache,
        "check_storage",
        lambda *args, **kwargs: None
    )

    monkeypatch.setattr(
        gaia,
        "get_storage_size",
        lambda: 0
    )

    pixels = [0, 48, 96, 144]

    expected = [
        make_stars(pixel, 2)
        for pixel in pixels
    ]

    # Premiere execution : interruption
    # pendant la troisieme region.

    with patch.object(
        gaia,
        "execute_query",
        side_effect=[
            expected[0],
            expected[1],
            KeyboardInterrupt()
        ]
    ) as mock_query:

        with pytest.raises(KeyboardInterrupt):

            gaia.fetch_nearby_stars(
                limit=10000,
                radius_pc=100,
                full_sky=False
            )

        assert mock_query.call_count == 3

    # Les deux premieres regions doivent
    # etre sauvegardees sur le disque.

    files = list(tmp_path.rglob("*.parquet"))

    assert len(files) == 2

    assert not list(tmp_path.rglob("*.tmp"))

    # Deuxieme execution : reprise.

    with patch.object(
        gaia,
        "execute_query",
        side_effect=[
            expected[2],
            expected[3]
        ]
    ) as mock_query:

        result = gaia.fetch_nearby_stars(
            limit=10000,
            radius_pc=100,
            full_sky=False
        )

        assert mock_query.call_count == 2

    assert len(result) == 4

    assert not result["source_id"].duplicated().any()

    reference = pd.concat(
        expected,
        ignore_index=True
    )

    pd.testing.assert_frame_equal(
        result.sort_values("source_id").reset_index(drop=True),
        reference.sort_values("source_id").reset_index(drop=True)
    )

    assert len(list(tmp_path.rglob("*.parquet"))) == 4

    # Troisieme execution : tout est en cache.

    with patch.object(
        gaia,
        "execute_query"
    ) as mock_query:

        cached_result = gaia.fetch_nearby_stars(
            limit=10000,
            radius_pc=100,
            full_sky=False
        )

        mock_query.assert_not_called()

    pd.testing.assert_frame_equal(
        result,
        cached_result
    )
