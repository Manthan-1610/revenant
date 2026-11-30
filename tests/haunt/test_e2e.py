"""End-to-end Haunt chain offline (task 6.1): real revenant + real mitmdump, both on 127.0.0.1.

One revenant (`check.serve` on `free_port`) and one mitmdump (Haunt addon routed to it) serve
the whole module. Clients send absolute-form requests to the proxy, so no DNS lookup is made
(Req 5.4). Skipped when mitmproxy or the built revenant is missing (Req 5.6).
"""

from __future__ import annotations

import http.client
import os
import tomllib
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from revenant.haunt.proxy import (
    ProxyHandle,
    mitmdump_path,
    mitmproxy_available,
    proxy_argv,
    start_proxy,
    wait_listening,
)
from revenant.reanimate.check import DEMO_PATH, HEADER_LINE, free_port, serve, stop, wait_ready

REPO = Path(__file__).resolve().parents[2]
SLUG = "yahoo-finance-ichart"
SLUG_DIR = REPO / "crypt" / SLUG
HOSTS: list[str] = tomllib.loads((REPO / "tombstones" / f"{SLUG}.toml").read_text("utf-8"))[
    "hosts"
]
DONOR_SYMBOLS = ["AAPL", "MSFT", "YHOO", "^GSPC"]  # keys of crypt/<slug>/donor/index.json
EXCLUDED = {"date", "connection", "transfer-encoding"}  # HTTP/1 framing may change these

pytestmark = pytest.mark.skipif(
    not mitmproxy_available()
    or not mitmdump_path().exists()
    or not (SLUG_DIR / "server.py").exists(),
    reason="needs mitmproxy (pip install -e \".[haunt]\") and crypt/yahoo-finance-ichart/server.py",
)

Reply = tuple[int, list[tuple[str, str]], bytes]


@dataclass
class Chain:
    revenant_port: int
    proxy_port: int
    proxy: ProxyHandle


@pytest.fixture(scope="module")
def chain(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Chain]:
    revenant_port = free_port()
    revenant = serve(SLUG_DIR, revenant_port, REPO)
    proxy: ProxyHandle | None = None
    try:
        wait_ready(revenant, revenant_port, 30.0)
        confdir = tmp_path_factory.mktemp("haunt-e2e") / "confdir"
        confdir.mkdir()
        proxy_port = free_port()
        argv = proxy_argv(
            mitmdump=mitmdump_path(),
            port=proxy_port,
            confdir=confdir,
            slug=SLUG,
            hosts=HOSTS,
            upstream_port=revenant_port,
        )
        proxy = start_proxy(argv, os.environ)
        wait_listening(proxy.proc, proxy_port, 15.0)
        yield Chain(revenant_port, proxy_port, proxy)
    finally:
        if proxy is not None:
            stop(proxy.proc, 10.0)
        stop(revenant, 10.0)


def _get(port: int, target: str, host: str) -> Reply:
    """One GET to 127.0.0.1:<port> with exactly the headers `Host` and `Accept-Encoding: identity`."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15.0)
    try:
        conn.putrequest("GET", target, skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", host)
        conn.putheader("Accept-Encoding", "identity")
        conn.endheaders()
        resp = conn.getresponse()
        return resp.status, resp.getheaders(), resp.read()
    finally:
        conn.close()


def _compared(headers: list[tuple[str, str]]) -> list[tuple[str, str]]:
    return sorted((k.lower(), v) for k, v in headers if k.lower() not in EXCLUDED)


def test_demo_request_through_proxy(chain: Chain) -> None:
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": f"http://127.0.0.1:{chain.proxy_port}"})
    )
    with opener.open(f"http://ichart.yahoo.com{DEMO_PATH}", timeout=15.0) as resp:
        status = resp.status
        haunt = resp.headers.get_all("X-Revenant-Haunt")
        donor = resp.headers.get_all("X-Revenant-Donor")
        body = resp.read()
    assert status == 200
    lines = body.rstrip(b"\n").split(b"\n")
    assert lines[0] == HEADER_LINE
    assert len(lines[1:]) == 5
    assert haunt == [SLUG]
    assert donor is not None and len(donor) == 1


# --- Property 3 (H3) -----------------------------------------------------------------------

_symbols = st.one_of(
    st.sampled_from(DONOR_SYMBOLS),
    st.sampled_from(["NODONOR", "ZZZZ", "^DJI", "aapl", ""]),
)
_encoded_symbol = st.tuples(_symbols, st.booleans()).map(
    lambda p: quote(p[0], safe="" if p[1] else "^")
)
_month = st.one_of(st.integers(0, 11).map(str), st.integers(-3, 40).map(str), st.just(""), st.none())
_day = st.one_of(st.integers(1, 31).map(str), st.integers(-3, 99).map(str), st.just(""), st.none())
_year = st.one_of(
    st.integers(1990, 2017).map(str), st.integers(0, 12000).map(str), st.just(""), st.none()
)
_interval = st.sampled_from(["d", "w", "", None])


@st.composite
def daily_targets(draw: st.DrawFn) -> str:
    pairs: list[tuple[str, str | None]] = [
        ("s", draw(_encoded_symbol)),
        ("a", draw(_month)),
        ("b", draw(_day)),
        ("c", draw(_year)),
        ("d", draw(_month)),
        ("e", draw(_day)),
        ("f", draw(_year)),
        ("g", draw(_interval)),
        ("ignore", draw(st.sampled_from([".csv", None]))),
    ]
    return "/table.csv?" + "&".join(f"{k}={v}" for k, v in pairs if v is not None)


# Feature: haunt, Property 3 (H3): A routed response equals the direct response plus one header
@settings(max_examples=25, deadline=None)
@given(target=daily_targets(), host=st.sampled_from(HOSTS))
def test_routed_response_equals_direct_plus_one_header(
    chain: Chain, target: str, host: str
) -> None:
    """**Validates: Requirements 2.2, 2.3**"""
    d_status, d_headers, d_body = _get(chain.revenant_port, target, host)
    p_status, p_headers, p_body = _get(chain.proxy_port, f"http://{host}{target}", host)

    assert p_status == d_status
    assert p_body == d_body
    assert _compared(p_headers) == _compared(d_headers + [("X-Revenant-Haunt", SLUG)])
    assert [v for k, v in p_headers if k.lower() == "x-revenant-donor"] == [
        v for k, v in d_headers if k.lower() == "x-revenant-donor"
    ]
