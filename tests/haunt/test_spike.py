"""Haunt Task 1 spike: mitmproxy 12 on Windows, checks S1-S3 of design Q2.

S4 and S5 (mitmproxy's `error` hook) failed and were removed once fallback F replaced that
path; fallback F is covered by test_proxy.py. The results are recorded in design.md.
Talks only to 127.0.0.1 (Req 5.4). Skipped when mitmproxy or mitmdump is missing.
"""

from __future__ import annotations

import importlib.util
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from revenant.reanimate.check import free_port, stop

MITMDUMP = Path(sys.executable).parent / ("mitmdump.exe" if os.name == "nt" else "mitmdump")
ADDON = Path(__file__).resolve().parent / "spike_addon.py"
TARGET_URL = "http://ichart.yahoo.com/table.csv?s=^DJI&x=%5EGSPC"
TARGET_LINE = "GET /table.csv?s=^DJI&x=%5EGSPC HTTP/1.1"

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


@dataclass
class Mitm:
    proc: subprocess.Popen[bytes]
    port: int
    confdir: Path
    lines: list[str]


def _argv(port: int, confdir: Path, upstream: int) -> list[str]:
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

    def start(upstream: int) -> Mitm:
        confdir = tmp_path / f"confdir{len(started)}"
        confdir.mkdir()
        port = free_port()
        proc = subprocess.Popen(
            _argv(port, confdir, upstream),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        mitm = Mitm(proc, port, confdir, [])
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
