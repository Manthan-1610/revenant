"""The Haunt_Runner: `revenant haunt <slug> [--port n] [--victim name]` (Req 1, 3, 4, 5).

Preflight (Req 1.7 order) -> Revenant_Server (`check.serve` + `wait_ready`) -> temp confdir ->
mitmdump (`start_proxy` + `wait_listening`) -> Serve_Mode loop or Victim run -> `finally`: stop
every child, delete the confdir, and in Victim_Mode write the Haunt_Record.

Never imports mitmproxy (Req 1.6) and never touches `os.environ` (Req 3.4): child environments
are copies of `HauntDeps.environ`. Every collaborator that starts a process or waits for one is
a `HauntDeps` field, so tests can swap in stub children and short limits.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from revenant.exhume.models import TombstoneError, load_tombstone
from revenant.haunt import proxy, victim
from revenant.haunt.errors import HauntError, Stage
from revenant.haunt.events import TimedEvent, format_haunt_line
from revenant.haunt.record import HauntRecord, write_record
from revenant.haunt.routing import RoutingTable
from revenant.reanimate import check
from revenant.reanimate.errors import ReanimateError
from revenant.reanimate.redact import Redactor

PORT_MIN, PORT_MAX = 1, 65535
DEFAULT_PORT = 8080
INSTALL_HINT = 'pip install -e ".[haunt]"'
CONFDIR_PREFIX = "revenant-haunt-"
SERVER_NAME = "server.py"
VICTIM_SCRIPT = "call_dead_api.py"
TAIL_SHOWN = 20  # mitmdump lines printed with a proxy failure


@dataclass(frozen=True)
class HauntLimits:
    """Time limits in seconds; tests inject short ones."""

    ready: float = check.READY_TIMEOUT  # wait_ready, Req 4.1
    listen: float = proxy.LISTEN_TIMEOUT  # proxy accepts TCP, Req 4.1
    stop: float = check.STOP_TIMEOUT  # stop -> kill grace, Req 4.9
    victim: float = victim.VICTIM_TIMEOUT  # Req 4.3
    upstream: float = 10.0  # addon's forward timeout, Req 2.4
    cleanup: float = 5.0  # confdir removal retries, Req 3.3
    poll: float = 0.2  # Serve_Mode child-liveness poll
    exit_grace: float = 0.5  # lets a pending Ctrl+C land before a child exit is reported


def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class HauntDeps:
    """Injected collaborators. Defaults run the real thing from the repo root."""

    repo_root: Path = Path(".")
    victims_dir: Path | None = None  # default <repo_root>/victims
    crypt_dir: Path | None = None  # default <repo_root>/crypt; Haunt_Record goes here
    tombstones_dir: Path | None = None  # default <repo_root>/tombstones
    victim_script: Path | None = None  # override: a byte-for-byte copy in tmp (Req 5.5)
    victim_evidence_dir: Path | None = None  # default: <script folder>/evidence
    victim_python: Path | None = None  # override the Victim_Python (stub Victims)
    redactor: Callable[[str], str] = field(default_factory=Redactor.from_env)
    print_line: Callable[[str], None] = print
    print_error: Callable[[str], None] = field(
        default_factory=lambda: lambda line: print(line, file=sys.stderr)
    )
    environ: Mapping[str, str] = field(default_factory=lambda: dict(os.environ))
    limits: HauntLimits = field(default_factory=HauntLimits)
    # Process starters and waiters (stub children in tests).
    serve: Callable[[Path, int, Path], subprocess.Popen[bytes]] = check.serve
    wait_ready: Callable[[subprocess.Popen[bytes], int, float], None] = check.wait_ready
    proxy_argv: Callable[..., list[str]] = proxy.proxy_argv
    start_proxy: Callable[..., proxy.ProxyHandle] = proxy.start_proxy
    wait_listening: Callable[[subprocess.Popen[bytes], int, float], None] = proxy.wait_listening
    run_victim: Callable[..., victim.VictimResult] = victim.run_victim
    # Preflight probes (Req 1.3, 1.4).
    mitmproxy_available: Callable[[], bool] = proxy.mitmproxy_available
    mitmdump_path: Callable[[], Path] = proxy.mitmdump_path
    probe_port: Callable[[int], bool] = proxy.probe_port
    free_port: Callable[[], int] = check.free_port
    sleep: Callable[[float], None] = time.sleep
    now: Callable[[], str] = _now_iso

    def victims(self) -> Path:
        return self.victims_dir or self.repo_root / "victims"

    def crypt(self) -> Path:
        return self.crypt_dir or self.repo_root / "crypt"

    def tombstones(self) -> Path:
        return self.tombstones_dir or self.repo_root / "tombstones"


@dataclass
class HauntOutcome:
    """Exit code plus every (redacted) line printed, stdout and stderr in print order."""

    code: int
    lines: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Plan:
    """Everything the preflight resolved."""

    slug: str
    port: int
    table: RoutingTable
    slug_dir: Path
    mitmdump: Path
    victim: str | None = None
    victim_python: Path | None = None
    victim_script: Path | None = None
    victim_evidence: Path | None = None


# --------------------------------------------------------------------------- preflight


def parse_port(value: int | str) -> int | None:
    """The Proxy_Port, or None unless `value` is an integer from 1 to 65535 (Req 1.1)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        number = value
    else:
        text = value.strip()
        if not text.isascii() or not text.isdigit():
            return None
        number = int(text)
    return number if PORT_MIN <= number <= PORT_MAX else None


def _show(path: Path) -> str:
    return path.as_posix()


def preflight(slug: str, port: int | str, victim_name: str | None, deps: HauntDeps) -> _Plan:
    """Req 1.7: run the checks in order; raise HauntError(code 2) with every finding of the
    first failing check. Starts no process and writes no file; the only socket is the probe."""
    # 1.1 port range
    number = parse_port(port)
    if number is None:
        _fail([f"--port must be an integer from {PORT_MIN} to {PORT_MAX}, got {port!r}"])
    assert number is not None
    # 1.2 Tombstone and server.py
    findings: list[str] = []
    table: RoutingTable | None = None
    try:
        table = RoutingTable.from_tombstone(load_tombstone(slug, deps.tombstones()))
    except TombstoneError as exc:
        findings.append(str(exc))
    slug_dir = deps.crypt() / slug
    server = slug_dir / SERVER_NAME
    if not server.is_file():
        findings.append(f"{_show(server)}: revenant server not found (run `revenant reanimate`)")
    if findings:
        _fail(findings)
    assert table is not None
    # 1.3 mitmproxy (find_spec + executable; nothing imported)
    mitmdump = deps.mitmdump_path()
    if not deps.mitmproxy_available():
        findings.append(f"the mitmproxy package is not installed; run {INSTALL_HINT}")
    if not mitmdump.is_file():
        findings.append(f"{_show(mitmdump)}: mitmdump executable not found; run {INSTALL_HINT}")
    if findings:
        _fail(findings)
    # 1.4 bind probe
    if not deps.probe_port(number):
        _fail([f"Proxy_Port {number} on 127.0.0.1 is in use; pick another with --port"])
    plan = _Plan(slug=slug, port=number, table=table, slug_dir=slug_dir, mitmdump=mitmdump)
    # 1.5 Victim (Victim_Mode only)
    if victim_name is None:
        return plan
    if not victim.valid_name(victim_name):
        _fail([f"--victim {victim_name!r}: use only ASCII letters, digits, '.', '-' and '_'"])
    victim_dir = deps.victims() / victim_name
    script = deps.victim_script or victim_dir / VICTIM_SCRIPT
    python = deps.victim_python or victim.victim_python(victim_dir)
    if not victim_dir.is_dir():
        findings.append(f"{_show(victim_dir)}: victim folder not found")
    if not script.is_file():
        findings.append(f"{_show(script)}: victim script not found")
    if not python.is_file():
        findings.append(f"{_show(python)}: victim interpreter not found")
    if findings:
        _fail(findings)
    evidence = deps.victim_evidence_dir or script.parent / "evidence"
    return _Plan(
        slug=slug,
        port=number,
        table=table,
        slug_dir=slug_dir,
        mitmdump=mitmdump,
        victim=victim_name,
        victim_python=python,
        victim_script=script,
        victim_evidence=evidence,
    )


class _PreflightError(HauntError):
    def __init__(self, findings: list[str]) -> None:
        super().__init__("preflight", "; ".join(findings), 2)
        self.findings = findings


def _fail(findings: list[str]) -> None:
    raise _PreflightError(findings)


# --------------------------------------------------------------------------- run


class _Run:
    """State of one run after preflight; the `finally` in `haunt` tears it down."""

    def __init__(self, plan: _Plan, deps: HauntDeps, out: HauntOutcome) -> None:
        self.plan = plan
        self.deps = deps
        self.out = out
        self.server: subprocess.Popen[bytes] | None = None
        self.handle: proxy.ProxyHandle | None = None
        self.confdir: Path | None = None
        self.result: victim.VictimResult | None = None
        self.log_path: Path | None = None
        self.log_json: dict[str, Any] | None = None
        self.failed: list[str] = []
        self.judged = False  # an unexpected exception before judging leaves the run "dead"
        self.interrupted = False
        self.started_at = deps.now()

    # ---- output (always redacted, Req 5.2)
    def say(self, line: str) -> None:
        text = self.deps.redactor(line)
        self.out.lines.append(text)
        self.deps.print_line(text)

    def err(self, line: str) -> None:
        text = self.deps.redactor(line)
        self.out.lines.append(text)
        self.deps.print_error(text)

    def error(self, exc: HauntError) -> None:
        self.err(f"error: {exc.stage}: {exc.message}")
        if exc.stage == "proxy" and self.handle is not None:
            for line in list(self.handle.tail)[-TAIL_SHOWN:]:
                self.err(f"  mitmdump: {line}")

    def on_event(self, timed: TimedEvent) -> None:
        self.say(format_haunt_line(timed.event))  # Req 2.7

    # ---- lifecycle
    def start(self) -> None:
        deps, plan, limits = self.deps, self.plan, self.deps.limits
        upstream = deps.free_port()
        self.server = deps.serve(plan.slug_dir.resolve(), upstream, deps.repo_root.resolve())
        try:
            deps.wait_ready(self.server, upstream, limits.ready)
        except ReanimateError as exc:
            raise HauntError("revenant", exc.message, 1) from exc
        self.confdir = Path(tempfile.mkdtemp(prefix=CONFDIR_PREFIX))
        argv = deps.proxy_argv(
            mitmdump=plan.mitmdump,
            port=plan.port,
            confdir=self.confdir,
            slug=plan.slug,
            hosts=plan.table.hosts,
            upstream_port=upstream,
            upstream_timeout=limits.upstream,
        )
        self.handle = deps.start_proxy(argv, dict(deps.environ), on_event=self.on_event)
        deps.wait_listening(self.handle.proc, plan.port, limits.listen)
        self._check_children()

    def _check_children(self) -> None:
        """Req 4.8: a child that exited while still needed is a failure."""
        children: tuple[tuple[Stage, str, subprocess.Popen[bytes] | None], ...] = (
            ("revenant", "Revenant_Server", self.server),
            ("proxy", "Haunt_Proxy", self.handle.proc if self.handle else None),
        )
        for stage, label, proc in children:
            if proc is None:
                continue
            code = proc.poll()
            if code is not None:
                raise HauntError(stage, f"{label} exited with code {code}", 1)

    def proxy_url(self) -> str:
        return check.base_url(self.plan.port)

    def serve_forever(self) -> None:
        """Req 4.2: print the readiness line, then poll the children until Ctrl+C."""
        self.say(f"haunting {self.plan.slug}: {', '.join(sorted(self.plan.table.hosts))}")
        self.say(f'$env:HTTP_PROXY = "{self.proxy_url()}"')
        self.say("press Ctrl+C to stop")
        while True:
            try:
                self._check_children()
            except HauntError:
                # On Windows Ctrl+C reaches the children too; let a pending interrupt land first.
                self.deps.sleep(self.deps.limits.exit_grace)
                raise
            self.deps.sleep(self.deps.limits.poll)

    def run_victim(self) -> None:
        """Req 4.3: run the Victim through the proxy, then judge it (4.4)."""
        plan, deps = self.plan, self.deps
        assert plan.victim_python and plan.victim_script and plan.victim_evidence
        before = victim.snapshot(plan.victim_evidence)
        env = victim.victim_env(deps.environ, self.proxy_url())
        self.result = deps.run_victim(
            plan.victim_python,
            plan.victim_script,
            deps.repo_root.resolve(),
            env,
            timeout=deps.limits.victim,
            stop_timeout=deps.limits.stop,
        )
        new = victim.new_alive_logs(before, plan.victim_evidence)
        if new:
            self.log_path = new[-1]
            try:
                data = json.loads(self.log_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = None
            self.log_json = data if isinstance(data, dict) else {}

    def judge(self) -> None:
        self.judged = True
        result = self.result
        if result is None:  # never started or interrupted before it returned
            self.failed = [victim.COND_EXIT, victim.COND_NEW_LOG]
            self.failed += [victim.COND_LOG_ALIVE, victim.COND_ROUTED_URL, victim.COND_RELAYED_200]
            return
        events = list(self.handle.events) if self.handle else []
        self.failed = victim.verdict(
            result, self.log_json, events, self.plan.table, (result.started, result.ended)
        )

    def print_victim(self) -> None:
        """Req 4.5: the Victim's captured stdout and stderr, each line redacted."""
        if self.result is None:
            return
        for text in (self.result.stdout, self.result.stderr):
            for line in text.splitlines():
                self.say(line)

    def report(self) -> int:
        """Req 4.6, 4.7."""
        name = self.plan.victim
        if not self.failed and not self.interrupted:
            self.say(f"victim {name} ALIVE through Haunt ({self.plan.slug})")
            return 0
        result = self.result
        if self.interrupted and result is None:
            self.err(f"victim {name}: interrupted (Ctrl+C)")
        elif result is None:
            self.err(f"victim {name}: did not run")
        elif result.timed_out:
            self.err(f"victim {name}: terminated after {self.deps.limits.victim:g} seconds")
        else:
            self.err(f"victim {name}: exited with code {result.exit_code}")
        for condition in self.failed:
            self.err(f"  failed: {condition}")
        return 1

    # ---- teardown
    def stop_children(self) -> None:
        """Req 4.9: proxy, then revenant; each terminate -> 10 s -> kill. (run_victim stops
        the Victim itself, also on Ctrl+C.)"""
        grace = self.deps.limits.stop
        if self.handle is not None:
            check.stop(self.handle.proc, grace)
            self.handle.thread.join(timeout=grace)
        if self.server is not None:
            check.stop(self.server, grace)

    def remove_confdir(self) -> HauntError | None:
        """Req 3.3: delete the temp confdir, retrying while Windows still holds its files."""
        if self.confdir is None:
            return None
        deadline = time.monotonic() + self.deps.limits.cleanup
        while True:
            shutil.rmtree(self.confdir, ignore_errors=True)
            if not self.confdir.exists():
                return None
            if time.monotonic() >= deadline:
                return HauntError("cleanup", f"could not delete {_show(self.confdir)}", 1)
            time.sleep(0.2)

    def write_record(self) -> None:
        """Req 5.1: Victim_Mode only, whenever the Revenant_Server started."""
        plan = self.plan
        assert plan.victim is not None
        urls: list[str] = []
        if self.log_json is not None and isinstance(self.log_json.get("urls_called"), list):
            urls = [u for u in self.log_json["urls_called"] if isinstance(u, str)]
        result = self.result
        record = HauntRecord(
            slug=plan.slug,
            victim=plan.victim,
            status="alive" if self.judged and not (self.failed or self.interrupted) else "dead",
            victim_exit_code=None if result is None or result.timed_out else result.exit_code,
            victim_log=self._log_rel(),
            urls_called=urls,
            requests=[t.event for t in (self.handle.events if self.handle else [])],
            started_at=self.started_at,
            ended_at=self.deps.now(),
        )
        write_record(record, plan.slug_dir, self.deps.redactor)

    def _log_rel(self) -> str | None:
        """The new Victim_Log relative to the repo root (or to the Victim script's folder when
        a test moved the script outside the repo); never absolute (Req 5.2)."""
        if self.log_path is None:
            return None
        path = self.log_path.resolve()
        assert self.plan.victim_script is not None
        for base in (self.deps.repo_root, self.plan.victim_script.parent):
            try:
                return path.relative_to(base.resolve()).as_posix()
            except ValueError:
                continue
        return path.name


def haunt(
    slug: str,
    port: int | str = DEFAULT_PORT,
    victim_name: str | None = None,
    deps: HauntDeps | None = None,
) -> HauntOutcome:
    """Run Haunt in Serve_Mode (`victim_name` None) or Victim_Mode and return the exit code."""
    deps = deps or HauntDeps()
    out = HauntOutcome(code=0)
    try:
        plan = preflight(slug, port, victim_name, deps)
    except _PreflightError as exc:
        for finding in exc.findings:
            line = deps.redactor(f"error: preflight: {finding}")
            out.lines.append(line)
            deps.print_error(line)
        out.code = 2
        return out

    run = _Run(plan, deps, out)
    victim_mode = plan.victim is not None
    code = 0
    try:
        try:
            run.start()
            if victim_mode:
                run.run_victim()
                run._check_children()  # Req 4.8: a child died during the Victim run
            else:
                run.serve_forever()
        except KeyboardInterrupt:
            if victim_mode:
                run.interrupted = True
        except HauntError as exc:
            run.error(exc)
            code = 1
        if victim_mode:
            run.judge()
            run.print_victim()
            code = max(code, run.report())
    finally:
        run.stop_children()
        leftover = run.remove_confdir()
        if leftover is not None:
            run.error(leftover)
            code = 1
        if victim_mode and run.server is not None:
            try:
                run.write_record()
            except OSError as exc:
                run.error(HauntError("cleanup", f"could not write the Haunt_Record ({exc})", 1))
                code = 1
    out.code = code
    return out
