
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from time import monotonic
import pytest
import requests

from requests.adapters import HTTPAdapter

from src.catalogs.simbad import (
    SimbadResolver,
    SimbadTimeoutAdapter,
    SimbadUnavailableError
)


@pytest.mark.parametrize(
    "timeout",
    [0, -1, True, None, "8", float("inf"), float("nan")]
)
def test_invalid_timeout(timeout):

    with pytest.raises(ValueError):
        SimbadResolver(timeout=timeout)


@pytest.mark.parametrize(
    "limit",
    [0, -1, True, 1.5, None, "2"]
)
def test_invalid_concurrency(limit):

    with pytest.raises(ValueError):
        SimbadResolver(max_concurrent=limit)


@pytest.mark.parametrize("timeout", [8, 3.5])
def test_adapter_default_timeout(monkeypatch, timeout):

    send = Mock()

    monkeypatch.setattr(HTTPAdapter, "send", send)

    adapter = SimbadTimeoutAdapter(timeout)
    request = Mock()

    adapter.send(request)

    send.assert_called_once_with(
        request,
        timeout=(timeout, timeout)
    )


def test_adapter_none_timeout(monkeypatch):

    send = Mock()

    monkeypatch.setattr(HTTPAdapter, "send", send)

    adapter = SimbadTimeoutAdapter(8)
    request = Mock()

    adapter.send(request, timeout=None)

    send.assert_called_once_with(
        request,
        timeout=(8, 8)
    )


@pytest.mark.parametrize("timeout", [3, (2, 4)])
def test_adapter_preserves_explicit_timeout(
    monkeypatch, timeout
):

    send = Mock()

    monkeypatch.setattr(HTTPAdapter, "send", send)

    adapter = SimbadTimeoutAdapter(8)
    request = Mock()

    adapter.send(
        request,
        timeout=timeout,
        stream=True
    )

    send.assert_called_once_with(
        request,
        timeout=timeout,
        stream=True
    )


def test_adapter_disables_retries():

    adapter = SimbadTimeoutAdapter()

    assert adapter.max_retries.total == 0


def test_resolver_installs_adapters(monkeypatch):

    simbad = Mock()

    simbad.query_objectids.return_value = [
        {"id": "Gaia DR3 123"}
    ]

    monkeypatch.setattr(
        "src.catalogs.simbad.Simbad",
        lambda: simbad
    )

    resolver = SimbadResolver(timeout=6)

    result = resolver.resolve("Test")

    assert result["status"] == "resolved"

    calls = simbad._session.mount.call_args_list

    assert len(calls) == 2

    assert {
        call.args[0] for call in calls
    } == {"http://", "https://"}

    for call in calls:

        adapter = call.args[1]

        assert isinstance(
            adapter,
            SimbadTimeoutAdapter
        )

        assert adapter.timeout == 6


def test_slot_released_after_success(monkeypatch):

    resolver = SimbadResolver(max_concurrent=1)

    resolve = Mock(return_value={"status": "resolved"})

    monkeypatch.setattr(resolver, "_resolve", resolve)

    resolver.resolve("First")
    resolver.resolve("Second")

    assert resolve.call_count == 2


def test_slot_released_after_failure(monkeypatch):

    resolver = SimbadResolver(max_concurrent=1)

    resolve = Mock(side_effect=[
        SimbadUnavailableError("Failure"),
        {"status": "resolved"}
    ])

    monkeypatch.setattr(resolver, "_resolve", resolve)

    with pytest.raises(SimbadUnavailableError):
        resolver.resolve("First")

    assert resolver.resolve("Second") == {
        "status": "resolved"
    }


def test_slot_released_after_invalid_name():

    resolver = SimbadResolver(max_concurrent=1)

    for _ in range(3):

        with pytest.raises(ValueError):
            resolver.resolve(" ")


def test_concurrent_resolution_limit(monkeypatch):

    resolver = SimbadResolver(max_concurrent=2)

    started = {
        "First": Event(),
        "Second": Event()
    }

    release = Event()

    def fake_resolve(name):

        started[name].set()

        if not release.wait(timeout=10):
            raise RuntimeError("Test synchronization timeout")

        return {"query": name}

    monkeypatch.setattr(
        resolver,
        "_resolve",
        fake_resolve
    )

    with ThreadPoolExecutor(max_workers=2) as pool:

        first = pool.submit(resolver.resolve, "First")
        second = pool.submit(resolver.resolve, "Second")

        try:

            assert started["First"].wait(timeout=5)
            assert started["Second"].wait(timeout=5)

            with pytest.raises(
                SimbadUnavailableError,
                match="sature"
            ):
                resolver.resolve("Third")

        finally:

            release.set()

        assert first.result(timeout=5) == {
            "query": "First"
        }

        assert second.result(timeout=5) == {
            "query": "Second"
        }

    assert resolver.resolve("First") == {
        "query": "First"
    }


def test_failover_after_http_timeout(monkeypatch):

    first = Mock()
    second = Mock()

    first.query_objectids.side_effect = (
        requests.exceptions.ReadTimeout("Timeout")
    )

    second.query_objectids.return_value = [
        {"id": "Gaia DR3 123"}
    ]

    instances = iter([first, second])

    monkeypatch.setattr(
        "src.catalogs.simbad.Simbad",
        lambda: next(instances)
    )

    resolver = SimbadResolver(
        servers=("first", "second")
    )

    result = resolver.resolve("Test")

    assert result["server"] == "second"
    assert result["gaia_ids"] == ["123"]

    first.query_objectids.assert_called_once()
    second.query_objectids.assert_called_once()

def test_real_http_read_timeout():

    release = Event()
    received = Event()

    class SlowHandler(BaseHTTPRequestHandler):

        def do_GET(self):

            received.set()
            release.wait(timeout=10)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        SlowHandler
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True
    )

    thread.start()

    try:

        with requests.Session() as session:

            session.trust_env = False

            session.mount(
                "http://",
                SimbadTimeoutAdapter(0.5)
            )

            url = (
                f"http://127.0.0.1:"
                f"{server.server_port}/"
            )

            start = monotonic()

            with pytest.raises(
                requests.exceptions.ReadTimeout
            ):

                session.get(url)

            elapsed = monotonic() - start

            assert received.is_set()
            assert 0.4 <= elapsed < 3

            print(
                f"\nTimeout HTTP reel : "
                f"{elapsed:.3f} s"
            )

    finally:

        release.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    assert not thread.is_alive()

def test_local_search_during_simbad_saturation(
    monkeypatch
):

    import pandas as pd

    from src.science.search import SourceSearch
    from src.science.name_search import (
        AstronomicalNameSearch
    )

    resolver = SimbadResolver(max_concurrent=1)

    started = Event()
    release = Event()

    def blocked_resolve(name):

        started.set()

        if not release.wait(timeout=10):
            raise RuntimeError("Test timeout")

        return {
            "status": "not_found",
            "gaia_ids": []
        }

    monkeypatch.setattr(
        resolver,
        "_resolve",
        blocked_resolve
    )

    cache = Mock()

    def cached_result(name):

        if name == "Cached star":

            return {
                "status": "resolved",
                "gaia_ids": ["123"]
            }

        return None

    cache.get.side_effect = cached_result

    engine = AstronomicalNameSearch(
        SourceSearch(
            pd.DataFrame({"source_id": [123]})
        ),
        resolver,
        cache
    )

    with ThreadPoolExecutor(max_workers=1) as pool:

        pending = pool.submit(
            engine.search,
            "Remote star"
        )

        try:

            assert started.wait(timeout=5)

            cached = engine.search("Cached star")

            assert cached["status"] == "found"
            assert cached["index"] == 0
            assert cached["from_cache"]

            offline = engine.search(
                "Unknown star",
                offline=True
            )

            assert offline["status"] == (
                "offline_unavailable"
            )

            with pytest.raises(
                SimbadUnavailableError,
                match="sature"
            ):

                engine.search("Another remote star")

        finally:

            release.set()

        assert pending.result(timeout=5)["status"] == (
            "not_found"
        )

    cache.put.assert_not_called()
