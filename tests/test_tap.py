import pytest
from src.catalogs.tap import (
    TAPQueryError,
    TAPProtocolError
)
from src.catalogs.tap import (
    parse_tap_response,
    TAPResponseError,
    RegionOverflowError
)


def make_response(
    initial="OK",
    final=None,
    empty=False
):

    initial_info = ""

    if initial is not None:

        initial_info = (
            f'<INFO name="QUERY_STATUS" '
            f'value="{initial}"/>'
        )

    final_info = ""

    if final is not None:

        final_info = (
            f'<INFO name="QUERY_STATUS" '
            f'value="{final}"/>'
        )

    rows = ""

    if not empty:

        rows = """
        <TR>
            <TD>1234567890123456789</TD>
            <TD>20.0</TD>
        </TR>
        """

    return f"""
    <?xml version="1.0" encoding="UTF-8"?>
    <VOTABLE version="1.3"
        xmlns="http://www.ivoa.net/xml/VOTable/v1.3">

        <RESOURCE type="results">

            {initial_info}

            <TABLE>

                <FIELD
                    name="source_id"
                    datatype="long"
                />

                <FIELD
                    name="parallax"
                    datatype="double"
                />

                <DATA>
                    <TABLEDATA>
                        {rows}
                    </TABLEDATA>
                </DATA>

            </TABLE>

            {final_info}

        </RESOURCE>

    </VOTABLE>
    """.strip().encode("utf-8")


def test_valid_tap_response():

    stars = parse_tap_response(
        make_response()
    )

    assert len(stars) == 1

    assert int(stars["source_id"].iloc[0]) == (
        1234567890123456789
    )


def test_initial_overflow():

    with pytest.raises(RegionOverflowError):

        parse_tap_response(
            make_response(initial="OVERFLOW")
        )


def test_final_overflow():

    with pytest.raises(RegionOverflowError):

        parse_tap_response(
            make_response(final="OVERFLOW")
        )


def test_initial_error():

    with pytest.raises(TAPResponseError):

        parse_tap_response(
            make_response(initial="ERROR")
        )


def test_final_error():

    with pytest.raises(TAPResponseError):

        parse_tap_response(
            make_response(final="ERROR")
        )


def test_missing_status():

    with pytest.raises(TAPResponseError):

        parse_tap_response(
            make_response(initial=None)
        )


def test_unknown_status():

    with pytest.raises(TAPResponseError):

        parse_tap_response(
            make_response(initial="UNKNOWN")
        )


def test_empty_valid_response():

    stars = parse_tap_response(
        make_response(empty=True)
    )

    assert stars.empty

    assert str(stars["source_id"].dtype) == "int64"


def test_html_response():

    with pytest.raises(Exception):

        parse_tap_response(
            b"<html>Maintenance</html>"
        )

def test_query_error_classification():

    with pytest.raises(TAPQueryError):

        parse_tap_response(
            make_response(initial="ERROR")
        )


def test_protocol_error_classification():

    with pytest.raises(TAPProtocolError):

        parse_tap_response(
            make_response(initial=None)
        )


def test_invalid_xml_classification():

    with pytest.raises(TAPProtocolError):

        parse_tap_response(
            b"<VOTABLE><INVALID>"
        )

def test_empty_float_source_id_rejected():

    content = make_response(
        empty=True
    ).replace(
        b'datatype="long"',
        b'datatype="double"'
    )

    with pytest.raises(TAPProtocolError):

        parse_tap_response(content)
