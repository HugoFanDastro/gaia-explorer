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

    # Aucun test n'ecrit dans le repertoire de donnees reel : la journalisation
    # est coupee ici et reactivee explicitement par les tests qui la testent.
    monkeypatch.setenv("GAIA_JOURNAL", "0")

    token = gaia.ACTIVE_REQUEST_BUDGET.set(None)

    try:
        yield
    finally:
        gaia.ACTIVE_REQUEST_BUDGET.reset(token)