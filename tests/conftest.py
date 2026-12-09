import pytest

from src.api import release_runtime
from src.catalogs import gaia
from src.catalogs.network import CircuitBreaker


@pytest.fixture(autouse=True)
def no_real_enrichment(monkeypatch):
    """No test reads the real ACQ02 file unless it asks for it.

    The enrichment is 21 MB and lives outside the repository: a test that wants
    it builds a small one and patches ``enrichment_path_for`` itself.
    """

    monkeypatch.setattr(
        release_runtime,
        "enrichment_path_for",
        lambda release: None
    )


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