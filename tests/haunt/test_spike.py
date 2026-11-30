"""Haunt Task 1 spike: mitmproxy 12 on Windows, checks S1-S5 of design Q2.

Talks only to 127.0.0.1 (Req 5.4). Skipped when mitmproxy or mitmdump is missing.
"""

from __future__ import annotations

import importlib.util
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from revenant.reanimate.check import free_port, stop

MITMDUMP = Path(sys.executable).parent / ("mitmdump.exe" if os.name == "nt" else "mitmdump")
ADDON = Path(__file__).resolve().parent / "spike_addon.py"
TARGET_URL = "http://ichart.yahoo.com/table.csv?s=^DJI&x=%5EGSPC"
TARGET_LINE = "GET /table.csv?s=^DJI&x=%5EGSPC HTTP/1.1"
EVENT_PREFIX = "SPIKE-EVENT "

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("mitmproxy") is None or not MITMDUMP.exists(),
    reason="mitmproxy / mitmdump not installed (pip install -e \".[haunt]\")",
)


class _Echo(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = f"{self.requestline}\n{self.headers.get('Host')}\n".encode("latin-1")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def echo_port() -> Iterator[int]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Echo)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield int(server.server_address[1])
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def silent_port() -> Iterator[int]:
    """Accepts TCP connections and never answers."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(8)
    held: list[socket.socket] = []
    done = threading.Event()

    def accept() -> None:
        sock.settimeout(0.2)
        while not done.is_set():
            try:
                conn, _ = sock.accept()
                held.append(conn)
            except OSError:
                continue

    thread = threading.Thread(target=accept, daemon=True)
    thread.start()
    try:
        yield int(sock.getsockname()[1])
    finally:
        done.set()
        thread.join(2)
        for conn in held:
            conn.close()
        sock.close()


@dataclass
class Mitm:
    proc: subprocess.Popen[bytes]
    port: int
    confdir: Path
    lines: list[str] = field(default_factory=list)

    def events(self) -> list[dict[str, object]]:
        return [json.loads(x[len(EVENT_PREFIX) :]) for x in self.lines if x.startswith(EVENT_PREFIX)]


def _argv(port: int, confdir: Path, upstream: int, mode: str, timeout: str) -> list[str]:
    # The design's exact command line (Q1), plus the spike addon's own options.
    return [
        str(MITMDUMP),
        "--mode", "regular",
        "--listen-host", "127.0.0.1",
        "--listen-port", str(port),
        "--set", f"confdir={confdir}",
        "--set", "connection_strategy=lazy",
        "--set", "flow_detail=0",
        "--set", "termlog_verbosity=error",
        "-s", str(ADDON),
        "--set", f"spike_upstream_port={upstream}",
        "--set", f"spike_mode={mode}",
        "--set", f"spike_timeout={timeout}",
    ]  # fmt: skip


def _wait_listening(mitm: Mitm, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if mitm.proc.poll() is not None:
            break
        try:
            with socket.create_connection(("127.0.0.1", mitm.port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)
    tail = "\n".join(mitm.lines[-20:])
    pytest.fail(f"mitmdump not listening (exit {mitm.proc.poll()}); last output:\n{tail}")


@pytest.fixture
def start_mitm(tmp_path: Path) -> Iterator:
    started: list[Mitm] = []

    def start(upstream: int, mode: str = "primary", timeout: str = "10") -> Mitm:
        confdir = tmp_path / f"confdir{len(started)}"
        confdir.mkdir()
        port = free_port()
        proc = subprocess.Popen(
            _argv(port, confdir, upstream, mode, timeout),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        mitm = Mitm(proc, port, confdir)
        started.append(mitm)

        def read() -> None:
            assert proc.stdout is not None
            for raw in proc.stdout:
                mitm.lines.append(raw.decode("utf-8", errors="replace").rstrip("\r\n"))

        threading.Thread(target=read, daemon=True).start()
        _wait_listening(mitm)
        return mitm

    try:
        yield start
    finally:
        for mitm in started:
            stop(mitm.proc, 10.0)


def _get(proxy_port: int, timeout: float) -> tuple[int, dict[str, str], bytes]:
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": f"http://127.0.0.1:{proxy_port}"})
    )
    try:
        with opener.open(TARGET_URL, timeout=timeout) as resp:
            return resp.status, dict(resp.headers.items()), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers.items()), exc.read()


def _home_mitmproxy() -> set[str]:
    folder = Path.home() / ".mitmproxy"
    return {p.name for p in folder.iterdir()} if folder.is_dir() else set()


def test_s1_s2_s3_forward_keeps_host_and_raw_target(start_mitm, echo_port: int) -> None:
    before = _home_mitmproxy()
    mitm = start_mitm(echo_port)  # S2: mitmdump starts and listens with every flag
    status, _, body = _get(mitm.port, 10.0)
    request_line, host = body.decode("latin-1").splitlines()
    assert status == 200
    assert request_line == TARGET_LINE  # S1: origin-form, raw `^` and `%5E` bytes
    assert host == "ichart.yahoo.com"  # S1: original Host restored
    assert {"mitmproxy-ca.pem", "mitmproxy-ca-cert.pem"} <= {p.name for p in mitm.confdir.iterdir()}
    assert _home_mitmproxy() == before  # S3: nothing new under ~/.mitmproxy


def test_s4_primary_error_hook_response_is_ignored(start_mitm) -> None:
    """S4 fails on mitmproxy 12.3.1: `error(flow)` fires, but the client gets mitmproxy's own 502."""
    mitm = start_mitm(free_port())  # nothing listens there
    status, headers, body = _get(mitm.port, 15.0)
    assert status == 502
    assert "X-Spike-Error" not in headers  # the response set in error(flow) never arrives
    assert headers["Content-Type"] == "text/html"
    assert b"haunt-spike" not in body
    assert [e["hook"] for e in mitm.events()] == ["request", "error"]


def test_s5_primary_silent_upstream_never_errors(start_mitm, silent_port: int) -> None:
    """S5 fails: an upstream that accepts and never answers gives no error(flow) within 12 s."""
    mitm = start_mitm(silent_port)
    with pytest.raises((TimeoutError, urllib.error.URLError)):
        _get(mitm.port, 12.0)
    assert [e["hook"] for e in mitm.events()] == ["request"]


def test_fallback_f_forwards_keeps_host_and_raw_target(start_mitm, echo_port: int) -> None:
    mitm = start_mitm(echo_port, mode="self")
    status, headers, body = _get(mitm.port, 10.0)
    request_line, host = body.decode("latin-1").splitlines()
    assert (status, request_line, host) == (200, TARGET_LINE, "ichart.yahoo.com")
    assert headers["Content-Type"] == "text/plain"
    assert [e["hook"] for e in mitm.events()] == ["self"]


def test_fallback_f_owns_502_when_upstream_closed(start_mitm) -> None:
    mitm = start_mitm(free_port(), mode="self")
    status, headers, body = _get(mitm.port, 15.0)
    assert (status, headers.get("X-Spike-Error"), headers["Content-Type"]) == (
        502,
        "self",
        "text/plain",
    )
    assert body == b"haunt-spike: revenant unavailable\n"


def test_fallback_f_times_out_silent_upstream(start_mitm, silent_port: int) -> None:
    # A 2 s limit stands in for the design's 10 s to keep the suite fast.
    mitm = start_mitm(silent_port, mode="self", timeout="2")
    started = time.monotonic()
    status, headers, _ = _get(mitm.port, 15.0)
    elapsed = time.monotonic() - started
    assert (status, headers.get("X-Spike-Error")) == (502, "self")
    assert elapsed < 6.0
    assert [e["hook"] for e in mitm.events()] == ["self-error"]
