
import numpy as np
import pytest

from src.science.encounters import (
    rank_velocities,
    PC_KM,
    YEAR_SECONDS,
)


def catalogue():

    ids = np.array([
        5853498713190525696,
        123,
        456,
        789,
        999,
    ], dtype=np.int64)

    velocities = np.array([
        [30, 40, 0],
        [100, 0, 0],
        [200, 0, 0],
        [0, 0, 0],
        [500, 0, 0],
    ], dtype=float)

    velocities *= YEAR_SECONDS / PC_KM

    statuses = np.array([2, 2, 2, 2, 1])

    return ids, velocities, statuses


def test_complete_only():
    result = rank_velocities(*catalogue())
    assert len(result) == 4


def test_fastest_source():
    result = rank_velocities(*catalogue())
    assert result.iloc[0]["source_id"] == "456"


def test_speed_conversion():
    result = rank_velocities(*catalogue())
    assert result.iloc[0]["speed_km_s"] == pytest.approx(200)


def test_vector_norm():
    result = rank_velocities(*catalogue())
    row = result.loc[result["index"] == 0].iloc[0]
    assert row["speed_km_s"] == pytest.approx(50)


def test_exact_identifier():
    result = rank_velocities(*catalogue())
    row = result.loc[result["index"] == 0].iloc[0]
    assert row["source_id"] == "5853498713190525696"


def test_sorted():
    result = rank_velocities(*catalogue())
    assert result["speed_km_s"].is_monotonic_decreasing


def test_zero_velocity():
    result = rank_velocities(*catalogue())
    assert result.iloc[-1]["speed_km_s"] == 0


def test_limit():
    result = rank_velocities(*catalogue(), limit=2)
    assert len(result) == 2


def test_invalid_limit():
    with pytest.raises(ValueError):
        rank_velocities(*catalogue(), limit=0)


def test_nonfinite_velocity():
    ids, velocities, statuses = catalogue()
    velocities[2, 0] = np.inf

    result = rank_velocities(
        ids, velocities, statuses
    )

    assert 2 not in result["index"].tolist()


def test_invalid_shape():
    ids, velocities, statuses = catalogue()

    with pytest.raises(ValueError):
        rank_velocities(
            ids, velocities[:, :2], statuses
        )


def test_empty_catalogue():
    result = rank_velocities(
        np.array([], dtype=np.int64),
        np.empty((0, 3)),
        np.array([])
    )

    assert result.empty


def test_equal_velocities():
    result = rank_velocities(
        np.array([123, 456]),
        np.array([[1, 0, 0], [1, 0, 0]]),
        np.array([2, 2])
    )

    assert result["index"].tolist() == [0, 1]


def test_unavailable_motion():
    result = rank_velocities(
        np.array([123]),
        np.array([[1, 0, 0]]),
        np.array([0])
    )

    assert result.empty
