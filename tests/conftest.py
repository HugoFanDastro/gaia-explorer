import pytest

from src.catalogs import gaia
from src.catalogs.network import CircuitBreaker


@pytest.fixture(autouse=True)
def reset_circuit_breaker(monkeypatch):

    monkeypatch.setattr(
        gaia,
        "CIRCUIT",
        CircuitBreaker()
    )

    token = gaia.ACTIVE_REQUEST_BUDGET.set(None)

    try:
        yield
    finally:
        gaia.ACTIVE_REQUEST_BUDGET.reset(token)