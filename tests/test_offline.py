from contextlib import contextmanager

from src.storage.acquisition_lock import (
    AcquisitionAlreadyRunningError
)
import sys
from unittest.mock import Mock

import pandas as pd
import pytest

import main as app


@pytest.fixture
def mocks(monkeypatch):
    fetch = Mock(
        side_effect=AssertionError("Acquisition reseau interdite")
    )
    save = Mock(
        side_effect=AssertionError("Ecriture interdite")
    )
    load = Mock()
    show = Mock()

    monkeypatch.setattr(app, "fetch_nearby_stars", fetch)
    monkeypatch.setattr(app, "save_cache", save)
    monkeypatch.setattr(app, "load_cache", load)
    monkeypatch.setattr(app, "show_map", show)

    monkeypatch.setattr(
        app,
        "cleanup_acquisition_temporary_files",
        Mock(
            side_effect=AssertionError(
                "Nettoyage interdit en mode hors ligne"
            )
        )
    )

    monkeypatch.setattr(
        app,
        "acquisition_lock",
        Mock(
            side_effect=AssertionError(
                "Verrou interdit en mode hors ligne"
            )
        )
    )

    return fetch, save, load, show


def test_offline_existing_catalogue(monkeypatch, mocks):
    fetch, save, load, show = mocks

    load.return_value = pd.DataFrame({
        "source_id": [123, 456]
    })

    monkeypatch.setattr(sys, "argv", [
        "main.py",
        "--full-sky",
        "--offline",
        "--no-map"
    ])

    app.main()

    load.assert_called_once()
    fetch.assert_not_called()
    save.assert_not_called()
    show.assert_not_called()

    path = load.call_args.args[0]

    assert path.name == "gaia_dr3_full_sky_100pc.parquet"


def test_offline_missing_catalogue(monkeypatch, mocks):
    fetch, save, load, show = mocks

    load.return_value = None

    monkeypatch.setattr(sys, "argv", [
        "main.py",
        "--full-sky",
        "--offline",
        "--radius", "101",
        "--no-map"
    ])

    with pytest.raises(SystemExit) as error:
        app.main()

    assert error.value.code == 1

    fetch.assert_not_called()
    save.assert_not_called()
    show.assert_not_called()


def test_offline_sample_catalogue(monkeypatch, mocks):
    fetch, save, load, show = mocks

    load.return_value = pd.DataFrame({
        "source_id": [123]
    })

    monkeypatch.setattr(sys, "argv", [
        "main.py",
        "--offline",
        "--no-map"
    ])

    app.main()

    path = load.call_args.args[0]

    assert path.name == "gaia_dr3_sample_100pc.parquet"

    fetch.assert_not_called()
    save.assert_not_called()
    show.assert_not_called()


def test_offline_visualization(monkeypatch, mocks):
    fetch, save, load, show = mocks

    load.return_value = pd.DataFrame({
        "source_id": [123],
        "ra": [0.0],
        "dec": [0.0],
        "parallax": [10.0]
    })

    monkeypatch.setattr(sys, "argv", [
        "main.py",
        "--full-sky",
        "--offline"
    ])

    app.main()

    fetch.assert_not_called()
    save.assert_not_called()
    show.assert_called_once()

    stars = show.call_args.args[0]

    assert stars.iloc[0]["distance_pc"] == pytest.approx(100)
    assert stars.iloc[0]["x"] == pytest.approx(100)
    assert stars.iloc[0]["y"] == pytest.approx(0)
    assert stars.iloc[0]["z"] == pytest.approx(0)

def test_online_acquisition_order(monkeypatch, tmp_path):

    events = []
    locked = False

    stars = pd.DataFrame({
        "source_id": [123, 456]
    })

    @contextmanager
    def fake_lock(lock_path=None):
        nonlocal locked

        locked = True
        events.append("lock")

        try:
            yield
        finally:
            locked = False
            events.append("unlock")

    def cleanup(**kwargs):
        assert locked
        assert str(kwargs.get("raw_dir")) == str(tmp_path)
        events.append("cleanup")
        return 2

    def fetch(**kwargs):
        assert locked
        events.append("fetch")
        return stars

    def save(data, path):
        assert locked
        assert data is stars
        assert path.parent == tmp_path
        events.append("save")

    monkeypatch.setattr(
        app, "acquisition_lock", fake_lock
    )

    monkeypatch.setattr(
        app, "cleanup_acquisition_temporary_files", cleanup
    )

    monkeypatch.setattr(
        app, "fetch_nearby_stars", fetch
    )

    monkeypatch.setattr(
        app, "save_cache", save
    )

    monkeypatch.setattr(app, "RAW_DIR", tmp_path)

    monkeypatch.setattr(sys, "argv", [
        "main.py",
        "--full-sky",
        "--no-map"
    ])

    app.main()

    assert events == [
        "lock",
        "cleanup",
        "fetch",
        "save",
        "unlock"
    ]

    assert not locked


def test_online_refused_before_cleanup(monkeypatch):

    @contextmanager
    def refused_lock(lock_path=None):

        raise AcquisitionAlreadyRunningError(
            "Acquisition deja en cours"
        )

        yield

    cleanup = Mock()
    fetch = Mock()
    save = Mock()

    monkeypatch.setattr(
        app, "acquisition_lock", refused_lock
    )

    monkeypatch.setattr(
        app, "cleanup_acquisition_temporary_files", cleanup
    )

    monkeypatch.setattr(
        app, "fetch_nearby_stars", fetch
    )

    monkeypatch.setattr(
        app, "save_cache", save
    )

    monkeypatch.setattr(sys, "argv", [
        "main.py",
        "--full-sky",
        "--no-map"
    ])

    with pytest.raises(SystemExit) as error:
        app.main()

    assert error.value.code == 1

    cleanup.assert_not_called()
    fetch.assert_not_called()
    save.assert_not_called()
