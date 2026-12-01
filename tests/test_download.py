from unittest.mock import patch, Mock
from src.catalogs import gaia
from src.catalogs.tap import (
    TAPQueryError,
    TAPProtocolError
)
from src.catalogs.network import (
    read_limited_response,
    ResponseTooLargeError
)

from urllib3.exceptions import (
    ReadTimeoutError as Urllib3ReadTimeoutError
)
import pytest
import requests

from src.catalogs.gaia import execute_query


def test_network_failure():

    with patch(
        "src.catalogs.gaia.requests.post",
        side_effect=requests.exceptions.ConnectionError(
            "Connexion interrompue"
        )
    ) as post:

        with patch("src.catalogs.gaia.sleep"):

            with pytest.raises(
                requests.exceptions.ConnectionError
            ):
                execute_query("SELECT TOP 1 source_id FROM tests")

        assert post.call_count == 3


def test_network_timeout():

    with patch(
        "src.catalogs.gaia.requests.post",
        side_effect=requests.exceptions.Timeout(
            "Delai depasse"
        )
    ) as post:

        with patch("src.catalogs.gaia.sleep"):

            with pytest.raises(requests.exceptions.Timeout):
                execute_query("SELECT TOP 1 source_id FROM tests")

        assert post.call_count == 3
        assert post.call_args.kwargs["timeout"] == 60


def test_http_error():

    response = Mock()

    response.raise_for_status.side_effect = (
        requests.exceptions.HTTPError("503")
    )

    with patch(
        "src.catalogs.gaia.requests.post",
        return_value=response
    ) as post:

        with patch("src.catalogs.gaia.sleep"):

            with pytest.raises(requests.exceptions.HTTPError):
                execute_query("SELECT TOP 1 source_id FROM tests")

        assert post.call_count == 3

def test_limited_response_valid():

    response = Mock()

    response.iter_content.return_value = [
        b"abc",
        b"",
        b"def"
    ]

    content = read_limited_response(
        response,
        maximum_bytes=10,
        chunk_bytes=3
    )

    assert content == b"abcdef"

    response.iter_content.assert_called_once_with(
        chunk_size=3
    )


def test_limited_response_exact_boundary():

    response = Mock()

    response.iter_content.return_value = [
        b"1234",
        b"5678"
    ]

    assert read_limited_response(
        response,
        maximum_bytes=8,
        chunk_bytes=4
    ) == b"12345678"


def test_limited_response_stops_immediately():

    response = Mock()

    consumed = []

    def chunks():

        for chunk in [
            b"1234",
            b"5678",
            b"9",
            b"never read"
        ]:

            consumed.append(chunk)

            yield chunk

    response.iter_content.return_value = chunks()

    with pytest.raises(ResponseTooLargeError):

        read_limited_response(
            response,
            maximum_bytes=8,
            chunk_bytes=4
        )

    assert consumed == [
        b"1234",
        b"5678",
        b"9"
    ]


def test_oversized_response_no_retry(
    monkeypatch
):

    monkeypatch.setattr(
        gaia,
        "MAX_RESPONSE_BYTES",
        8
    )

    response = Mock()

    response.iter_content.return_value = [
        b"1234",
        b"56789"
    ]

    with patch.object(
        gaia.requests,
        "post",
        return_value=response
    ) as post:

        with patch.object(
            gaia,
            "parse_tap_response"
        ) as parser:

            with pytest.raises(
                ResponseTooLargeError
            ):

                execute_query("SELECT TOP 1 source_id")

            parser.assert_not_called()

        assert post.call_count == 1

        assert post.call_args.kwargs["stream"] is True

    response.close.assert_called_once()

    assert gaia.CIRCUIT.failures == 0


def test_streamed_response_success():

    response = Mock()

    response.iter_content.return_value = [
        b"abc",
        b"def"
    ]

    expected = object()

    with patch.object(
        gaia.requests,
        "post",
        return_value=response
    ):

        with patch.object(
            gaia,
            "parse_tap_response",
            return_value=expected
        ) as parser:

            assert execute_query(
                "SELECT TOP 1 source_id"
            ) is expected

            parser.assert_called_once_with(
                b"abcdef"
            )

    response.close.assert_called_once()


def test_stream_timeout_preserves_subdivision(
    monkeypatch
):

    monkeypatch.setattr(
        gaia,
        "sleep",
        lambda seconds: None
    )

    response = Mock()

    response.iter_content.side_effect = (
        requests.exceptions.ConnectionError(
            Urllib3ReadTimeoutError(
                None,
                "/sync",
                "Timeout simule"
            )
        )
    )

    with patch.object(
        gaia.requests,
        "post",
        return_value=response
    ) as post:

        with pytest.raises(
            gaia.RegionTimeoutError
        ):

            execute_query(
                "SELECT TOP 1 source_id",
                split_on_timeout=True
            )

        assert post.call_count == 2

    assert response.close.call_count == 2

    assert gaia.CIRCUIT.failures == 2

@pytest.mark.parametrize(
    "error_type, expected_failures",
    [
        (TAPQueryError, 0),
        (TAPProtocolError, 2)
    ]
)
def test_tap_error_circuit_classification(
    error_type,
    expected_failures
):

    gaia.CIRCUIT.record_failure()

    response = Mock()

    response.iter_content.return_value = [
        b"simulated response"
    ]

    with patch.object(
        gaia.requests,
        "post",
        return_value=response
    ) as post:

        with patch.object(
            gaia,
            "parse_tap_response",
            side_effect=error_type(
                "Erreur simulee"
            )
        ):

            with pytest.raises(error_type):

                execute_query(
                    "SELECT TOP 1 source_id"
                )

        assert post.call_count == 1

    assert (
        gaia.CIRCUIT.failures
        == expected_failures
    )

    response.close.assert_called_once()
