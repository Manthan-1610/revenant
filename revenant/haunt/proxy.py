"""Start and watch the `mitmdump` child that runs the Haunt_Proxy addon (design Q1).

Imports nothing from mitmproxy (Req 1.3, 1.6): availability is checked with `find_spec`, and
the addon runs only inside the separate mitmdump process.
"""

from __future__ import annotations

import importlib.util
import os
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from revenant.haunt.errors import HauntError
from revenant.haunt.events import TimedEvent, parse

ADDON_PATH = Path(__file__).resolve().parent / "addon.py"
REPO_ROOT = Path(__file__).resolve().parents[2]  # holds the `revenant` package the addon imports
LISTEN_HOST = "127.0.0.1"
LISTEN_TIMEOUT = 10.0
TAIL_LINES = 50
POLL_INTERVAL = 0.1


def mitmproxy_available() -> bool:
    """True when the mitmproxy package is installed; imports nothing from it."""
    return importlib.util.find_spec("mitmproxy") is not None


def mitmdump_path() -> Path:
    """The `mitmdump` executable next to this interpreter (it may not exist)."""
    return Path(sys.executable).parent / ("mitmdump.exe" if os.name == "nt" else "mitmdump")


def probe_port(port: int) -> bool:
    """True when a TCP socket can bind 127.0.0.1:<port>; the socket is closed again (Req 1.4)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        if os.name == "nt":
            # Without this, Windows lets a second socket bind a port another program holds.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind((LISTEN_HOST, port))
        except OSError:
            return False
    return True


def proxy_argv(
    *,
    mitmdump: Path,
    port: int,
    confdir: Path,
    slug: str,
    hosts: Iterable[str],
    upstream_port: int,
    upstream_timeout: float = 10.0,
    addon: Path = ADDON_PATH,
) -> list[str]:
    """The design Q1 command line: regular mode on 127.0.0.1 only (Req 3.1), temp confdir."""
    return [
        str(mitmdump),
        "--mode", "regular",
        "--listen-host", LISTEN_HOST,
        "--listen-port", str(port),
        "--set", f"confdir={confdir}",
        "--set", "connection_strategy=lazy",
        "--set", "flow_detail=0",
        "--set", "termlog_verbosity=error",
        "-s", str(addon),
        "--set", f"haunt_slug={slug}",
        "--set", f"haunt_hosts={','.join(sorted(hosts))}",
        "--set", f"haunt_upstream_port={upstream_port}",
        "--set", f"haunt_upstream_timeout={upstream_timeout:g}",
    ]  # fmt: skip


def child_env(base: Mapping[str, str]) -> dict[str, str]:
    """A copy of `base` with the repo root first on `PYTHONPATH` and UTF-8 stdio."""
    env = dict(base)
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(REPO_ROOT) + (os.pathsep + existing if existing else "")
    env["PYTHONIOENCODING"] = "utf-8"
    return env


@dataclass
class ProxyHandle:
    proc: subprocess.Popen[bytes]
    thread: threading.Thread
    events: list[TimedEvent] = field(default_factory=list)
    tail: deque[str] = field(default_factory=lambda: deque(maxlen=TAIL_LINES))


def start_proxy(
    argv: list[str],
    env: Mapping[str, str],
    on_event: Callable[[TimedEvent], None] | None = None,
    on_line: Callable[[str], None] | None = None,
) -> ProxyHandle:
    """Start mitmdump; a reader thread splits its output into events and a bounded tail.

    `env` is copied (`child_env`); the caller's environment and `os.environ` stay unchanged.
    """
    proc = subprocess.Popen(
        argv,
        env=child_env(env),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    handle = ProxyHandle(proc=proc, thread=threading.Thread())

    def read() -> None:
        assert proc.stdout is not None
        for raw in proc.stdout:
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            event = parse(line)
            if event is None:
                handle.tail.append(line)
                if on_line is not None:
                    on_line(line)
                continue
            timed = TimedEvent(event=event, received=time.monotonic())
            handle.events.append(timed)
            if on_event is not None:
                on_event(timed)

    handle.thread = threading.Thread(target=read, name="haunt-proxy-reader", daemon=True)
    handle.thread.start()
    return handle


def wait_listening(
    proc: subprocess.Popen[bytes], port: int, timeout: float = LISTEN_TIMEOUT
) -> None:
    """Return once 127.0.0.1:<port> accepts a TCP connection; raise if mitmdump exits first
    or the port stays closed for `timeout` seconds (Req 4.1, 4.8)."""
    deadline = time.monotonic() + timeout
    while True:
        code = proc.poll()
        if code is not None:
            raise HauntError("proxy", f"Haunt_Proxy exited with code {code} before listening", 1)
        try:
            with socket.create_connection((LISTEN_HOST, port), timeout=0.5):
                return
        except OSError:
            pass
        if time.monotonic() >= deadline:
            raise HauntError(
                "proxy", f"Haunt_Proxy did not accept a connection within {timeout:g} seconds", 1
            )
        time.sleep(POLL_INTERVAL)
