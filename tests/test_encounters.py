
import numpy as np
import pytest

from src.science.encounters import rank_encounters


def catalogue():
    ids = np.array([
        5853498713190525696,
        123,
        456,
        789,
        999,
    ], dtype=np.int64)

    positions = np.array([
        [10, 1, 0],
        [5, 2, 0],
        [10, 0, 0],
        [1, 0, 0],
        [3, 0, 0],
    ], dtype=float)

    velocities = np.array([
        [-0.001, 0, 0],
        [0.001, 0, 0],
        [-0.001, 0, 0],
        [0, 0, 0],
        [-0.001, 0, 0],
    ], dtype=float)

    status = np.array([2, 2, 2, 2, 1])

    return ids, positions, velocities, status


def test_complete_only():
    result = rank_encounters(*catalogue())
    assert len(result) == 3


def test_exact_collision():
    result = rank_encounters(*catalogue())
    assert result.iloc[0]["closest_distance_pc"] == pytest.approx(0)


def test_future_encounter():
    result = rank_encounters(
        *catalogue(), direction="future"
    )
    assert len(result) == 2
    assert (result["closest_time_years"] > 0).all()


def test_past_encounter():
    result = rank_encounters(
        *catalogue(), direction="past"
    )
    assert len(result) == 1
    assert result.iloc[0]["closest_time_years"] == pytest.approx(-5000)


def test_closest_time():
    result = rank_encounters(*catalogue())
    row = result.loc[result["index"] == 0].iloc[0]
    assert row["closest_time_years"] == pytest.approx(10000)


def test_closest_distance():
    result = rank_encounters(*catalogue())
    row = result.loc[result["index"] == 0].iloc[0]
    assert row["closest_distance_pc"] == pytest.approx(1)


def test_reference_epoch():
    result = rank_encounters(*catalogue())
    row = result.loc[result["index"] == 0].iloc[0]
    assert row["closest_epoch"] == pytest.approx(12016)


def test_horizon():
    result = rank_encounters(
        *catalogue(), max_years=6000
    )
    assert len(result) == 1


def test_horizon_boundary():
    result = rank_encounters(
        *catalogue(), max_years=10000
    )
    assert len(result) == 3


def test_limit():
    result = rank_encounters(*catalogue(), limit=1)
    assert len(result) == 1


def test_sorted_distances():
    result = rank_encounters(*catalogue())
    assert result["closest_distance_pc"].is_monotonic_increasing


def test_exact_identifier():
    result = rank_encounters(*catalogue())
    row = result.loc[result["index"] == 0].iloc[0]
    assert row["source_id"] == "5853498713190525696"


def test_invalid_direction():
    with pytest.raises(ValueError):
        rank_encounters(*catalogue(), direction="invalid")


def test_invalid_horizon():
    with pytest.raises(ValueError):
        rank_encounters(*catalogue(), max_years=-1)


def test_invalid_limit():
    with pytest.raises(ValueError):
        rank_encounters(*catalogue(), limit=0)


def test_nonfinite_velocity():
    ids, positions, velocities, status = catalogue()
    velocities[0, 0] = np.nan

    result = rank_encounters(
        ids, positions, velocities, status
    )

    assert 0 not in result["index"].tolist()


def test_empty_catalogue():
    result = rank_encounters(
        np.array([], dtype=np.int64),
        np.empty((0, 3)),
        np.empty((0, 3)),
        np.array([]),
    )

    assert result.empty


def test_invalid_shape():
    ids, positions, velocities, status = catalogue()

    with pytest.raises(ValueError):
        rank_encounters(
            ids, positions[:, :2], velocities, status
        )
