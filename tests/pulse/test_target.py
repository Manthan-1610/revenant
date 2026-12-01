"""Tests for `revenant.pulse.target`: the requests HttpTarget sends, the Local_Target lifecycle
and the donor check. Every socket is on 127.0.0.1; no Wayback request is sent (Req 8.7)."""

from __future__ import annotations

import shutil
import socket
import subprocess
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote, urlsplit

import httpx
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from revenant.autopsy.contract import load_contract
from revenant.exhume.models import load_tombstone
from revenant.pulse import target as target_module
from revenant.pulse.oracle import Oracle, build_oracle
from revenant.pulse.preflight import DEFAULT_PORTS, parse_url
from revenant.pulse.query import Observed, Query, path_query
from revenant.pulse.record import MAX_BEATS
from revenant.pulse.target import Flatline, HttpTarget, LocalTarget, check_donor, start_local
from revenant.reanimate.check import Limits
from revenant.reanimate.record import DonorIndex
from tests.reanimate.test_check import _slug_dir

SEGMENT = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789-_", min_size=1, max_size=8)
LABEL = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=1, max_size=10)
HOSTS = st.one_of(
    st.lists(LABEL, min_size=1, max_size=3).map(".".join),
    st.tuples(*[st.integers(0, 255)] * 4).map(lambda t: ".".join(map(str, t))),
)
PORTS = st.one_of(st.none(), st.integers(1, 65535))
ENDPOINTS = st.sampled_from(["/table.csv", "/v1/public/yql"])
NAMES = ["s", "a", "b", "c", "d", "e", "f", "g", "ignore"]


class _Endpoint:
    def __init__(self, path: str) -> None:
        self.endpoint_path = path


@st.composite
def base_urls(draw: st.DrawFn) -> tuple[str, str, str, int, str]:
    """(url, scheme, host, port, expected path prefix); with and without a path prefix and a
    trailing slash."""
    scheme = draw(st.sampled_from(["http", "https", "HTTP", "Https"]))
    host = draw(HOSTS)
    port = draw(PORTS)
    prefix = "".join("/" + seg for seg in draw(st.lists(SEGMENT, max_size=3)))
    trailing = draw(st.sampled_from(["", "/", "//"]))
    netloc = host if port is None else f"{host}:{port}"
    url = f"{scheme}://{netloc}{prefix}{trailing}"
    lower = scheme.lower()
    return url, lower, host, port if port is not None else DEFAULT_PORTS[lower], prefix


@st.composite
def values(draw: st.DrawFn, name: str) -> tuple[str, str]:
    """(wire spelling, decoded value); symbols may start with raw `^`, `%5E` or `%5e`."""
    if draw(st.booleans()):
        return "", ""  # empty value
    if name == "s":
        caret = draw(st.sampled_from(["", "^", "%5E", "%5e"]))
        letters = draw(st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ.", min_size=1, max_size=6))
        return caret + letters, ("^" if caret else "") + letters
    if name == "g":
        g = draw(st.sampled_from(["d", "w", "m", "v"]))
        return g, g
    if name == "ignore":
        return ".csv", ".csv"
    number = str(draw(st.integers(0, 2017)))
    return number, number


@st.composite
def queries(draw: st.DrawFn) -> tuple[Query, list[tuple[str, str]]]:
    """A Query over a subset of the Yahoo parameters (others absent), plus decoded values."""
    names = draw(st.lists(st.sampled_from(NAMES), unique=True, max_size=len(NAMES)))
    drawn = [(name, draw(values(name))) for name in names]
    query = Query(tuple((name, wire) for name, (wire, _) in drawn))
    return query, [(name, decoded) for name, (_, decoded) in drawn]


# Feature: pulse, Property 12 (P12): Request URLs reach the Target as generated
@settings(max_examples=100)
@given(base=base_urls(), endpoint=ENDPOINTS, generated=queries())
def test_request_urls_reach_target_as_generated(
    base: tuple[str, str, str, int, str],
    endpoint: str,
    generated: tuple[Query, list[tuple[str, str]]],
) -> None:
    """**Validates: Requirements 2.2, 4.1**"""
    url, scheme, host, port, prefix = base
    query, decoded = generated
    spec = parse_url(url)
    assert spec is not None, url
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=b"")

    with HttpTarget(spec.base(), transport=httpx.MockTransport(handler)) as target:
        observed = target.get(path_query(_Endpoint(endpoint), query), "PL1")
    assert observed is not None and observed.status == 200
    assert len(seen) == 1
    sent = seen[0].url
    assert sent.scheme == scheme
    assert sent.host == host
    assert (sent.port or DEFAULT_PORTS[scheme]) == port
    raw_path, _, raw_query = sent.raw_path.decode("ascii").partition("?")
    assert raw_path == prefix + endpoint
    assert raw_query == query.encode()
    pairs = [part.split("=", 1) for part in raw_query.split("&")] if raw_query else []
    assert [(name, unquote(value)) for name, value in pairs] == decoded


@st.composite
def url_like(draw: st.DrawFn) -> str:
    """Strings near the accepted shape: any scheme, optional host, port, path, query, fragment."""
    scheme = draw(st.sampled_from(["http", "https", "HTTP", "ftp", "file", "ws", ""]))
    sep = draw(st.sampled_from(["://", ":", ""]))
    host = draw(st.one_of(st.just(""), HOSTS))
    port = draw(PORTS)
    netloc = host if port is None else f"{host}:{port}"
    path = "".join("/" + seg for seg in draw(st.lists(SEGMENT, max_size=2)))
    query = draw(st.sampled_from(["", "?", "?s=AAPL"]))
    fragment = draw(st.sampled_from(["", "#", "#top"]))
    return f"{scheme}{sep}{netloc}{path}{query}{fragment}"


# Feature: pulse, Property 12 (P12): Request URLs reach the Target as generated
@settings(max_examples=100)
@given(text=st.one_of(url_like(), st.text(max_size=30)))
def test_rejected_urls_lack_scheme_or_host_or_carry_query_or_fragment(text: str) -> None:
    """**Validates: Requirements 2.2, 4.1**"""
    if parse_url(text) is not None:
        return
    try:
        parts = urlsplit(text)
        parts.port  # noqa: B018 - an invalid port is a missing host:port
    except ValueError:
        return
    assert (
        parts.scheme.lower() not in DEFAULT_PORTS
        or not parts.hostname
        or "?" in text
        or "#" in text
    ), text


# --- Examples: deadline and Beats, Local_Target lifecycle, donor check ------------------------

REPO = Path(__file__).resolve().parents[2]
SLUG = "yahoo-finance-ichart"
CRYPT = REPO / "crypt" / SLUG
REANIMATE_FIXTURES = REPO / "tests" / "reanimate" / "fixtures"
DEMO_TARGET = "/table.csv?s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv"


@pytest.fixture
def silent_socket() -> Iterator[int]:
    """A 127.0.0.1 listener that the kernel accepts connections on and that never answers."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen(8)
        yield int(sock.getsockname()[1])


def test_silent_socket_gives_none_after_the_deadline_and_a_null_beat(silent_socket: int) -> None:
    """Req 2.6, 7.4: no response within the (injected, short) deadline is None, Beat status null."""
    with HttpTarget(f"http://127.0.0.1:{silent_socket}", deadline=0.3) as target:
        observed = target.get(DEMO_TARGET, "PL1")
    assert observed is None
    assert len(target.beats) == 1
    beat = target.beats[0].model_dump(mode="json")
    assert beat["property"] == "PL1"
    assert beat["status_code"] is None


def _ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, content=b"")


def test_beats_stop_at_300_and_the_demo_request_adds_none() -> None:
    """Req 7.4: Beats for the first 300 requests only; the Demo_Request never adds one."""
    sent: list[tuple[str, str]] = []
    with HttpTarget(
        "http://127.0.0.1:1",
        transport=httpx.MockTransport(_ok),
        on_send=lambda prop, target: sent.append((prop, target)),
    ) as target:
        assert target.send_demo(DEMO_TARGET) is not None
        assert target.beats == []
        for _ in range(MAX_BEATS):
            target.get(DEMO_TARGET, "PL2")
        assert len(target.beats) == MAX_BEATS == 300
        assert target.get(DEMO_TARGET, "PL3") is not None  # the 301st request
        assert len(target.beats) == 300
        assert target.send_demo(DEMO_TARGET) is not None
        assert len(target.beats) == 300
    assert all(b.property == "PL2" and b.status_code == 200 for b in target.beats)
    assert sent[0] == ("demo", DEMO_TARGET) and sent[-1] == ("demo", DEMO_TARGET)
    assert len(sent) == MAX_BEATS + 3


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> list[subprocess.Popen[bytes]]:
    """Every process `start_local` starts, so a test can assert none remains (Req 2.5, 2.7)."""
    procs: list[subprocess.Popen[bytes]] = []
    original = target_module.serve

    def spy(*args, **kwargs):
        procs.append(original(*args, **kwargs))
        return procs[-1]

    monkeypatch.setattr(target_module, "serve", spy)
    return procs


def test_silent_local_target_is_a_flatline_and_leaves_no_process(
    tmp_path: Path, served: list[subprocess.Popen[bytes]]
) -> None:
    """Req 2.1, 2.5: a Local_Target that never answers within the limit is a Flatline."""
    slug_dir = tmp_path / "crypt" / SLUG
    slug_dir.mkdir(parents=True)
    shutil.copyfile(REANIMATE_FIXTURES / "server_silent.py", slug_dir / "server.py")

    result = start_local(slug_dir, tmp_path, Limits(ready=1.0, request=1.0, stop=5.0))

    assert result == Flatline("Revenant_Server did not answer within 1 seconds")
    assert len(served) == 1 and served[0].poll() is not None


def test_fixture_local_target_answers_and_exits_after_stop(
    tmp_path: Path, served: list[subprocess.Popen[bytes]]
) -> None:
    """Req 2.1, 2.7: the reanimate fixture server answers; after `stop` its process has exited."""
    slug_dir = _slug_dir(tmp_path)
    local = start_local(slug_dir, REPO, Limits(ready=20.0, request=5.0, stop=5.0))
    assert isinstance(local, LocalTarget)
    try:
        assert local.base == f"http://127.0.0.1:{local.port}"
        with HttpTarget(local.base, deadline=5.0) as target:
            observed = target.get(DEMO_TARGET, "PL1")
        assert observed is not None and observed.status == 200
        assert target.beats[0].status_code == 200
    finally:
        local.stop()
    assert served == [local.proc]
    assert local.proc.poll() is not None


@pytest.fixture(scope="module")
def oracle() -> Oracle:
    """The Oracle of the committed inputs (read only)."""
    index = DonorIndex.model_validate_json((CRYPT / "donor" / "index.json").read_bytes())
    return build_oracle(
        load_contract(CRYPT / "contract.json"),
        load_tombstone(SLUG, REPO / "tombstones"),
        index,
        {sym: (CRYPT / "donor" / e.file).read_bytes() for sym, e in sorted(index.entries.items())},
        (CRYPT / "error-404.html").read_bytes(),
    )


def _demo_response(*donor_values: str) -> Observed:
    headers = (("content-type", "text/csv"),) + tuple(
        ("X-Revenant-Donor", value) for value in donor_values
    )
    return Observed(status=200, headers=headers, body=b"")


def _want(oracle: Oracle) -> str:
    symbol = oracle.demo.get("s")
    assert symbol is not None
    return oracle.donors[symbol].header_value


def test_check_donor_passes_a_matching_header(oracle: Oracle) -> None:
    """Req 2.4"""
    assert check_donor(_demo_response(_want(oracle)), oracle) is None


def test_check_donor_reports_a_missing_header_as_absent(oracle: Oracle) -> None:
    """Req 2.4"""
    assert check_donor(_demo_response(), oracle) == (
        "target serves different donor data: expected X-Revenant-Donor "
        f"{_want(oracle)}, observed absent"
    )


def test_check_donor_reports_both_values_for_a_different_header(oracle: Oracle) -> None:
    """Req 2.4"""
    other = "wayback:example.org/20000101000000"
    message = check_donor(_demo_response(other), oracle)
    assert message == (
        "target serves different donor data: expected X-Revenant-Donor "
        f"{_want(oracle)}, observed {other}"
    )
