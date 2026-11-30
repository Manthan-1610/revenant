"""Example tests for the HAUNT-EVENT channel and the Haunt_Line (Req 2.7)."""

from __future__ import annotations

from revenant.haunt.events import (
    PREFIX,
    UNROUTED,
    HauntEvent,
    encode,
    format_haunt_line,
    parse,
)

ROUTED = HauntEvent(host="ichart.yahoo.com", slug="yahoo-finance-ichart", status=200, bytes=390)
UNROUTED_EVENT = HauntEvent(host="nohost.invalid", slug=UNROUTED, status=502, bytes=36)


def test_encode_parse_round_trip() -> None:
    for event in (ROUTED, UNROUTED_EVENT):
        line = encode(event)
        assert line.startswith(PREFIX)
        assert "\n" not in line
        assert parse(line) == event


def test_parse_accepts_line_endings() -> None:
    assert parse(encode(ROUTED) + "\r\n") == ROUTED
    assert parse(encode(ROUTED) + "\n") == ROUTED


def test_parse_non_event_mitmdump_line_is_none() -> None:
    assert parse("[12:00:00.000] HTTP(S) proxy listening at 127.0.0.1:8080.") is None
    assert parse("") is None
    assert parse("HAUNT ichart.yahoo.com -> yahoo-finance-ichart  200  390 B") is None


def test_parse_malformed_json_is_none() -> None:
    assert parse(PREFIX + "{not json") is None
    assert parse(PREFIX) is None
    assert parse(PREFIX + '{"host": "ichart.yahoo.com"}') is None
    assert (
        parse(PREFIX + '{"host": "h", "slug": "s", "status": 200, "bytes": 1, "extra": 1}')
        is None
    )


def test_format_haunt_line_routed() -> None:
    assert format_haunt_line(ROUTED) == "HAUNT ichart.yahoo.com -> yahoo-finance-ichart  200  390 B"


def test_format_haunt_line_unrouted() -> None:
    assert format_haunt_line(UNROUTED_EVENT) == "HAUNT nohost.invalid -> unrouted  502  36 B"
