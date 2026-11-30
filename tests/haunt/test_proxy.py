"""Example tests for the Haunt_Proxy (`addon.py` via mitmdump, `proxy.py`), task 3.3.

Two mitmdump children per module (module-scoped): one routed to a controllable 127.0.0.1
upstream, one routed to a closed port. Both use a 2 s `haunt_upstream_timeout`. Every
connection goes to 127.0.0.1 (Req 5.4); skipped when mitmproxy is missing (Req 5.6).
"""

from __future__ import annotations

import http.client
import os
import socket
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from revenant.haunt.events import UNROUTED, HauntEvent
from revenant.haunt.proxy import (
    ProxyHandle,
    mitmdump_path,
    mitmproxy_available,
    probe_port,
    proxy_argv,
    start_proxy,
    wait_listening,
)
from revenant.reanimate.check import free_port, stop

pytestmark = pytest.mark.skipif(
    not mitmproxy_available() or not mitmdump_path().exists(),
    reason='mitmproxy / mitmdump not installed (pip install -e ".[haunt]")',
)

SLUG = "yahoo-finance-ichart"
ROUTED = "ichart.yahoo.com"
UPSTREAM_TIMEOUT = 2.0
SLACK = 2.0
EVENT_WAIT = 5.0


class _Upstream(BaseHTTPRequestHandler):
    """`/hang` accepts and never answers; any other path echoes the request line and Host."""

    release: threading.Event

    def do_GET(self) -> None:
        if self.path.startswith("/hang"):
            self.release.wait(30)
            self.close_connection = True
            return
        body = f"{self.requestline}\n{self.headers.get('Host')}\n".encode("latin-1")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


@dataclass
class Mitm:
    handle: ProxyHandle
    port: int
    confdir: Path
    home_before: set[str]

    def events_after(self, start: int, count: int) -> list[HauntEvent]:
        """Wait for `count` events after index `start`, then check no extra one arrives."""
        deadline = time.monotonic() + EVENT_WAIT
        while len(self.handle.events) < start + count and time.monotonic() < deadline:
            time.sleep(0.05)
        time.sleep(0.2)
        return [t.event for t in self.handle.events[start:]]


def _home_mitmproxy() -> set[str]:
    folder = Path.home() / ".mitmproxy"
    return {p.name for p in folder.iterdir()} if folder.is_dir() else set()


def _start(tmp: Path, upstream: int) -> Mitm:
    home_before = _home_mitmproxy()
    confdir = tmp / "confdir"
    confdir.mkdir()
    port = free_port()
    argv = proxy_argv(
        mitmdump=mitmdump_path(),
        port=port,
        confdir=confdir,
        slug=SLUG,
        hosts=[ROUTED, "ichart.finance.yahoo.com"],
        upstream_port=upstream,
        upstream_timeout=UPSTREAM_TIMEOUT,
    )
    handle = start_proxy(argv, os.environ)
    try:
        wait_listening(handle.proc, port, 15.0)
    except Exception:
        stop(handle.proc, 10.0)
        raise
    return Mitm(handle, port, confdir, home_before)


@pytest.fixture(scope="module")
def upstream() -> Iterator[int]:
    release = threading.Event()
    handler = type("Upstream", (_Upstream,), {"release": release})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield int(server.server_address[1])
    finally:
        release.set()
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="module")
def mitm(tmp_path_factory: pytest.TempPathFactory, upstream: int) -> Iterator[Mitm]:
    proxy = _start(tmp_path_factory.mktemp("haunt-live"), upstream)
    try:
        yield proxy
    finally:
        stop(proxy.handle.proc, 10.0)


@pytest.fixture(scope="module")
def mitm_closed(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Mitm]:
    proxy = _start(tmp_path_factory.mktemp("haunt-closed"), free_port())  # nothing listens
    try:
        yield proxy
    finally:
        stop(proxy.handle.proc, 10.0)


def _send(
    proxy_port: int, method: str, target: str, timeout: float = 15.0
) -> tuple[int, http.client.HTTPMessage, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", proxy_port, timeout=timeout)
    try:
        conn.request(method, target)
        resp = conn.getresponse()
        return resp.status, resp.headers, resp.read()
    finally:
        conn.close()


def test_unrouted_host_gets_502_without_forwarding(mitm: Mitm) -> None:
    start = len(mitm.handle.events)
    status, headers, body = _send(mitm.port, "GET", "http://nohost.invalid:8000/table.csv?s=X")
    assert status == 502
    assert headers["X-Revenant-Haunt"] == UNROUTED
    assert headers["Content-Type"] == "text/plain"
    assert body.count(b"\n") == 1 and b"nohost.invalid" in body
    assert mitm.events_after(start, 1) == [
        HauntEvent(host="nohost.invalid", slug=UNROUTED, status=502, bytes=len(body))
    ]


def test_connect_gets_502_and_no_tunnel(mitm: Mitm) -> None:
    start = len(mitm.handle.events)
    status, headers, body = _send(mitm.port, "CONNECT", "nohost.invalid:443")
    assert status == 502
    assert headers["X-Revenant-Haunt"] == UNROUTED
    assert mitm.events_after(start, 1) == [
        HauntEvent(host="nohost.invalid", slug=UNROUTED, status=502, bytes=len(body))
    ]


def test_routed_request_reaches_upstream_with_one_event(mitm: Mitm) -> None:
    start = len(mitm.handle.events)
    status, headers, body = _send(mitm.port, "GET", f"http://{ROUTED}/table.csv?s=^DJI")
    assert status == 200
    assert headers["X-Revenant-Haunt"] == SLUG
    assert body.decode("latin-1").splitlines() == ["GET /table.csv?s=^DJI HTTP/1.1", ROUTED]
    assert mitm.events_after(start, 1) == [
        HauntEvent(host=ROUTED, slug=SLUG, status=200, bytes=len(body))
    ]


def test_silent_upstream_times_out_without_blocking_other_requests(mitm: Mitm) -> None:
    start = len(mitm.handle.events)
    result: dict[str, object] = {}

    def hang() -> None:
        began = time.monotonic()
        result["reply"] = _send(mitm.port, "GET", f"http://{ROUTED}/hang?s=AAPL")
        result["elapsed"] = time.monotonic() - began

    pending = threading.Thread(target=hang)
    pending.start()
    time.sleep(0.3)  # let the hanging request reach the upstream first
    status, _, body = _send(mitm.port, "GET", f"http://{ROUTED}/table.csv?s=AAPL")
    assert status == 200
    assert pending.is_alive()  # answered while the silent request was still pending
    pending.join(UPSTREAM_TIMEOUT + SLACK + 5)

    hang_status, hang_headers, hang_body = result["reply"]  # type: ignore[misc]
    assert hang_status == 502
    assert hang_headers["X-Revenant-Haunt"] == SLUG
    assert hang_headers["Content-Type"] == "text/plain"
    assert SLUG.encode() in hang_body and hang_body.count(b"\n") == 1
    assert result["elapsed"] < UPSTREAM_TIMEOUT + SLACK  # type: ignore[operator]
    assert mitm.events_after(start, 2) == [
        HauntEvent(host=ROUTED, slug=SLUG, status=200, bytes=len(body)),
        HauntEvent(host=ROUTED, slug=SLUG, status=502, bytes=len(hang_body)),
    ]


def test_closed_upstream_gets_502_naming_slug(mitm_closed: Mitm) -> None:
    start = len(mitm_closed.handle.events)
    began = time.monotonic()
    status, headers, body = _send(mitm_closed.port, "GET", f"http://{ROUTED}:80/table.csv")
    assert time.monotonic() - began < UPSTREAM_TIMEOUT + SLACK
    assert status == 502
    assert headers["X-Revenant-Haunt"] == SLUG
    assert headers["Content-Type"] == "text/plain"
    assert SLUG.encode() in body and body.count(b"\n") == 1
    assert mitm_closed.events_after(start, 1) == [
        HauntEvent(host=ROUTED, slug=SLUG, status=502, bytes=len(body))
    ]


def test_confdir_holds_ca_and_home_is_untouched(mitm: Mitm) -> None:
    names = {p.name for p in mitm.confdir.iterdir()}
    assert {"mitmproxy-ca.pem", "mitmproxy-ca-cert.pem"} <= names
    assert _home_mitmproxy() == mitm.home_before


def test_probe_port_fails_on_bound_port(mitm: Mitm) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        assert probe_port(int(sock.getsockname()[1])) is False
    assert probe_port(mitm.port) is False  # held by mitmdump
    assert probe_port(free_port()) is True
