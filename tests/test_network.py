from unittest.mock import patch
from src.catalogs.network import (
    RequestBudget,
    RequestBudgetExceededError
)
import pytest

from src.catalogs.network import (
    CircuitBreaker,
    ServerUnavailableError
)


def test_initial_state():

    circuit = CircuitBreaker()

    assert circuit.state == "CLOSED"
    assert circuit.failures == 0


def test_success_resets_failures():

    circuit = CircuitBreaker()

    circuit.record_failure()
    circuit.record_failure()

    circuit.record_success()

    assert circuit.failures == 0
    assert circuit.state == "CLOSED"


def test_circuit_opens():

    circuit = CircuitBreaker(max_failures=5)

    for _ in range(5):
        circuit.record_failure()

    assert circuit.state == "OPEN"


@patch("src.catalogs.network.sleep")
def test_recovery(mock_sleep):

    circuit = CircuitBreaker(
        max_failures=2,
        cooldown=120
    )

    circuit.record_failure()
    circuit.record_failure()

    circuit.before_request()

    mock_sleep.assert_called_once_with(120)

    assert circuit.state == "HALF_OPEN"

    circuit.record_success()

    assert circuit.state == "CLOSED"
    assert circuit.failures == 0


@patch("src.catalogs.network.sleep")
def test_persistent_failure(mock_sleep):

    circuit = CircuitBreaker(max_failures=2)

    circuit.record_failure()
    circuit.record_failure()

    circuit.before_request()

    with pytest.raises(ServerUnavailableError):
        circuit.record_failure()

    assert circuit.state == "STOPPED"

    with pytest.raises(ServerUnavailableError):
        circuit.before_request()

import requests

from src.catalogs import gaia


@patch("src.catalogs.gaia.sleep")
@patch("src.catalogs.network.sleep")
@patch("src.catalogs.gaia.requests.post")
def test_integrated_circuit_breaker(
    mock_post,
    mock_cooldown,
    mock_retry_sleep
):

    mock_post.side_effect = (
        requests.exceptions.ConnectionError(
            "Serveur indisponible"
        )
    )

    gaia.CIRCUIT = CircuitBreaker(
        max_failures=2,
        cooldown=120
    )

    with pytest.raises(ServerUnavailableError):

        gaia.execute_query(
            "SELECT TOP 10 * FROM gaiadr3.gaia_source"
        )

    assert mock_post.call_count == 3

    assert gaia.CIRCUIT.state == "STOPPED"

    mock_cooldown.assert_called_once_with(120)


@patch("src.catalogs.gaia.requests.post")
def test_stopped_circuit_blocks_requests(mock_post):

    gaia.CIRCUIT.state = "STOPPED"

    with pytest.raises(ServerUnavailableError):

        gaia.execute_query(
            "SELECT TOP 10 * FROM gaiadr3.gaia_source"
        )

    mock_post.assert_not_called()

def test_request_budget():

    budget = RequestBudget(2)

    assert budget.used == 0
    assert budget.remaining == 2

    budget.consume()
    budget.consume()

    assert budget.used == 2
    assert budget.remaining == 0

    with pytest.raises(RequestBudgetExceededError):
        budget.consume()

    assert budget.used == 2


@pytest.mark.parametrize(
    "maximum",
    [0, -1, True, 1.5, None, "10"]
)
def test_invalid_request_budget(maximum):

    with pytest.raises(ValueError):
        RequestBudget(maximum)


def test_budget_counts_network_retries(monkeypatch):

    budget = RequestBudget(2)

    gaia.ACTIVE_REQUEST_BUDGET.set(budget)

    monkeypatch.setattr(
        gaia,
        "sleep",
        lambda seconds: None
    )

    with patch.object(
        gaia.requests,
        "post",
        side_effect=requests.exceptions.ConnectionError(
            "Erreur simulee"
        )
    ) as post:

        with pytest.raises(RequestBudgetExceededError):

            gaia.execute_query("SELECT TOP 1 source_id")

        assert post.call_count == 2

    assert budget.used == 2


def test_stopped_circuit_preserves_budget():

    budget = RequestBudget(10)

    gaia.ACTIVE_REQUEST_BUDGET.set(budget)

    gaia.CIRCUIT.state = "STOPPED"

    with patch.object(
        gaia.requests,
        "post"
    ) as post:

        with pytest.raises(ServerUnavailableError):

            gaia.execute_query("SELECT TOP 1 source_id")

        post.assert_not_called()

    assert budget.used == 0


def test_acquisition_resets_budget_and_circuit(
    monkeypatch
):

    budgets = []

    monkeypatch.setattr(
        gaia,
        "MAX_ACQUISITION_REQUESTS",
        10
    )

    def fake_acquisition(**kwargs):

        budget = gaia.ACTIVE_REQUEST_BUDGET.get()

        assert budget.used == 0
        assert budget.maximum == 10

        assert gaia.CIRCUIT.state == "CLOSED"
        assert gaia.CIRCUIT.failures == 0

        budget.consume()

        budgets.append(budget)

        gaia.CIRCUIT.state = "STOPPED"

        return "catalogue"

    monkeypatch.setattr(
        gaia,
        "_fetch_nearby_stars",
        fake_acquisition
    )

    gaia.CIRCUIT.state = "STOPPED"

    for _ in range(2):

        assert gaia.fetch_nearby_stars() == "catalogue"

        assert gaia.ACTIVE_REQUEST_BUDGET.get() is None

    assert budgets[0] is not budgets[1]
    assert all(b.used == 1 for b in budgets)


def test_budget_restored_after_interruption(
    monkeypatch
):

    def interrupted(**kwargs):

        budget = gaia.ACTIVE_REQUEST_BUDGET.get()

        budget.consume()

        raise KeyboardInterrupt()

    monkeypatch.setattr(
        gaia,
        "_fetch_nearby_stars",
        interrupted
    )

    with pytest.raises(KeyboardInterrupt):

        gaia.fetch_nearby_stars()

    assert gaia.ACTIVE_REQUEST_BUDGET.get() is None
