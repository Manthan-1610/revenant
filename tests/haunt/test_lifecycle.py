"""Lifecycle examples for the Haunt_Runner with stub children (Req 3.3, 3.4, 4.2, 4.7-4.9, 5.1).

The Revenant_Server and the Haunt_Proxy are `sys.executable -c` stubs on free 127.0.0.1 ports:
a tiny `http.server` that answers 200, and for the proxy also prints one `HAUNT-EVENT` line per
answered request. The real `wait_ready`, `start_proxy`, `wait_listening` and `check.stop` run
against them, with the short limits of `FAST`. mitmproxy is not needed. Ctrl+C is simulated by
an injected `sleep` (Serve_Mode) or `run_victim` (Victim_Mode) that raises KeyboardInterrupt.
"""

from __future__ import annotations

import http.client
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from revenant.haunt import proxy
from revenant.haunt.events import HauntEvent, encode, format_haunt_line
from revenant.haunt.runner import HauntDeps, haunt
from revenant.reanimate import check
from revenant.reanimate.check import free_port

from .conftest import FAST, SLUG, VICTIM, World, tree

HTTP_STUB = r"""
import http.server, sys
port, event = int(sys.argv[1]), (sys.argv[2] if len(sys.argv) > 2 else "")
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"ok\n"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        if event:
            print(event, flush=True)
    def log_message(self, *args):
        pass
http.server.HTTPServer(("127.0.0.1", port), H).serve_forever()
"""
SILENT_STUB = "import time; time.sleep(60)"
EARLY_EXIT_STUB = "print('proxy stub giving up', flush=True); raise SystemExit(3)"
EVENT = HauntEvent(host="ichart.yahoo.com", slug=SLUG, status=200, bytes=3)


class _Stubborn(subprocess.Popen):  # type: ignore[type-arg]
    """A child whose `terminate()` is ignored, as a process that ignores SIGTERM would."""

    terminate_calls = 0
    killed = False

    def terminate(self) -> None:
        self.terminate_calls += 1

    def kill(self) -> None:
        self.killed = True
        super().kill()


class Stubs:
    """Stub children for one run; records every process and confdir it saw."""

    def __init__(self, world: World) -> None:
        self.world = world
        self.procs: list[subprocess.Popen[bytes]] = []
        self.confdirs: list[Path] = []
        self.handles: list[proxy.ProxyHandle] = []
        self.serve_script = HTTP_STUB
        self.proxy_script = HTTP_STUB
        self.popen: type[subprocess.Popen[bytes]] = subprocess.Popen
        self.proxy_port = free_port()

    def serve(self, slug_dir: Path, port: int, repo_root: Path) -> subprocess.Popen[bytes]:
        proc = self.popen(
            [sys.executable, "-c", self.serve_script, str(port)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.procs.append(proc)
        return proc

    def proxy_argv(self, *, port: int, confdir: Path, **_: object) -> list[str]:
        self.confdirs.append(confdir)
        return [sys.executable, "-c", self.proxy_script, str(port), encode(EVENT)]

    def start_proxy(self, argv: list[str], env: dict[str, str], **kwargs: Any) -> proxy.ProxyHandle:
        handle = proxy.start_proxy(argv, env, **kwargs)
        self.procs.append(handle.proc)
        self.handles.append(handle)
        return handle

    def deps(self, **overrides: Any) -> HauntDeps:
        fields: dict[str, Any] = {
            "serve": self.serve,
            "wait_ready": check.wait_ready,
            "proxy_argv": self.proxy_argv,
            "start_proxy": self.start_proxy,
            "wait_listening": proxy.wait_listening,
            "probe_port": proxy.probe_port,
            "free_port": free_port,
        }
        fields.update(overrides)
        return self.world.deps(**fields)

    def assert_clean(self) -> None:
        """Req 4.9 and 3.3: no child is left running and every confdir is gone."""
        assert self.procs, "no child was started"
        assert all(p.poll() is not None for p in self.procs)
        assert all(not d.exists() for d in self.confdirs)


def _interrupt(*_: object, **__: object) -> None:
    raise KeyboardInterrupt


@pytest.fixture
def stubs(world: World) -> Stubs:
    return Stubs(world)


def _record(world: World) -> Path:
    return world.slug_dir / "haunt.json"


# --- Req 4.8: a child that fails ---------------------------------------------------------


def test_revenant_that_never_answers_fails_revenant_stage(world: World, stubs: Stubs) -> None:
    stubs.serve_script = SILENT_STUB
    deps = stubs.deps(limits=replace(FAST, ready=1.0))
    outcome = haunt(SLUG, stubs.proxy_port, None, deps)
    assert outcome.code == 1
    assert any(line.startswith("error: revenant: ") for line in outcome.lines)
    assert stubs.handles == [] and stubs.confdirs == []  # the proxy never started
    stubs.assert_clean()
    assert not _record(world).exists()


def test_proxy_that_exits_early_fails_proxy_stage(world: World, stubs: Stubs) -> None:
    stubs.proxy_script = EARLY_EXIT_STUB
    outcome = haunt(SLUG, stubs.proxy_port, None, stubs.deps())
    assert outcome.code == 1
    errors = [line for line in outcome.lines if line.startswith("error: proxy: ")]
    assert len(errors) == 1 and "exited with code 3" in errors[0]
    assert len(stubs.confdirs) == 1
    stubs.assert_clean()
    assert not _record(world).exists()


def test_child_ignoring_terminate_is_killed_after_grace(world: World, stubs: Stubs) -> None:
    stubs.popen = _Stubborn
    grace = 0.5
    deps = stubs.deps(sleep=_interrupt, limits=replace(FAST, stop=grace))
    began = time.monotonic()
    outcome = haunt(SLUG, stubs.proxy_port, None, deps)
    assert outcome.code == 0
    stubborn = stubs.procs[0]
    assert isinstance(stubborn, _Stubborn)
    assert stubborn.terminate_calls == 1 and stubborn.killed
    assert time.monotonic() - began >= grace
    stubs.assert_clean()


# --- Req 4.2, 2.7: Serve_Mode ------------------------------------------------------------


def test_ctrl_c_in_serve_mode_exits_0_without_record(world: World, stubs: Stubs) -> None:
    env_before = dict(os.environ)
    files_before = tree(world.root)
    outcome = haunt(SLUG, stubs.proxy_port, None, stubs.deps(sleep=_interrupt))
    assert outcome.code == 0
    assert f'$env:HTTP_PROXY = "http://127.0.0.1:{stubs.proxy_port}"' in outcome.lines
    assert not any(line.startswith("error:") for line in outcome.lines)
    assert tree(world.root) == files_before  # Serve_Mode writes no file (Req 5.3)
    assert not _record(world).exists()
    assert dict(os.environ) == env_before  # Req 3.4
    stubs.assert_clean()


def _send_then_interrupt(world: World, stubs: Stubs, count: int) -> Callable[[float], None]:
    def sleep(_: float) -> None:
        for _ in range(count):
            conn = http.client.HTTPConnection("127.0.0.1", stubs.proxy_port, timeout=5)
            try:
                conn.request("GET", "http://ichart.yahoo.com/table.csv?s=AAPL")
                assert conn.getresponse().read() == b"ok\n"
            finally:
                conn.close()
        deadline = time.monotonic() + 5
        while sum(line.startswith("HAUNT ") for line in world.printed) < count:
            if time.monotonic() > deadline:
                break
            time.sleep(0.02)
        time.sleep(0.2)  # an extra line would arrive now
        raise KeyboardInterrupt

    return sleep


def test_serve_mode_prints_one_haunt_line_per_request(world: World, stubs: Stubs) -> None:
    outcome = haunt(
        SLUG, stubs.proxy_port, None, stubs.deps(sleep=_send_then_interrupt(world, stubs, 2))
    )
    assert outcome.code == 0
    haunt_lines = [line for line in outcome.lines if line.startswith("HAUNT ")]
    assert haunt_lines == [format_haunt_line(EVENT)] * 2
    assert not _record(world).exists()
    stubs.assert_clean()


# --- Req 4.7, 5.1: Victim_Mode -----------------------------------------------------------


def test_ctrl_c_in_victim_mode_exits_1_and_writes_dead_record(world: World, stubs: Stubs) -> None:
    victims_before = tree(world.root / "victims")
    outcome = haunt(SLUG, stubs.proxy_port, VICTIM, stubs.deps(run_victim=_interrupt))
    assert outcome.code == 1
    assert any("interrupted" in line for line in outcome.lines)
    assert not any(f"{VICTIM} ALIVE" in line for line in outcome.lines)
    record = json.loads(_record(world).read_text(encoding="utf-8"))
    assert record["slug"] == SLUG and record["victim"] == VICTIM
    assert record["status"] == "dead"
    assert record["victim_exit_code"] is None and record["victim_log"] is None
    assert record["urls_called"] == [] and record["requests"] == []
    assert sorted(p.name for p in world.slug_dir.iterdir()) == ["haunt.json", "server.py"]
    assert tree(world.root / "victims") == victims_before
    stubs.assert_clean()
