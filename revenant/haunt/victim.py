"""Victim helpers: name check, interpreter path, run, environment and the Alive_Verdict (Req 4.3, 4.4)."""

from __future__ import annotations

import os
import re
import subprocess
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict

from revenant.haunt.events import TimedEvent
from revenant.haunt.routing import RoutingTable, route
from revenant.reanimate.check import stop

VICTIM_TIMEOUT = 120.0
STOP_TIMEOUT = 10.0
ALIVE_SUFFIX = "-alive.json"

_NAME_RE = re.compile(r"[A-Za-z0-9._-]+\Z")

# One message per Req 4.4 condition, in the order of the requirement.
COND_EXIT = "the Victim did not exit on its own within 120 seconds with code 0"
COND_NEW_LOG = "no new *-alive.json Victim_Log appeared"
COND_LOG_ALIVE = "the new Victim_Log does not have status ALIVE and library_unmodified true"
COND_ROUTED_URL = "the new Victim_Log's urls_called holds no URL to a routed host"
COND_RELAYED_200 = "the Haunt_Proxy relayed no status-200 response from the revenant during the run"


class VictimResult(BaseModel):
    """Outcome of one Victim run. `started`/`ended` are `time.monotonic()` values."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    exit_code: int | None  # None when the Victim was terminated
    timed_out: bool
    stdout: str
    stderr: str
    started: float
    ended: float


def valid_name(name: str) -> bool:
    """ASCII letters, digits, `.`, `-` and `_` only; not empty, `.` or `..` (Req 1.5)."""
    return bool(_NAME_RE.match(name)) and name not in (".", "..")


def victim_python(victim_dir: Path) -> Path:
    """The Victim's own interpreter in its `.venv`."""
    if os.name == "nt":
        return victim_dir / ".venv" / "Scripts" / "python.exe"
    return victim_dir / ".venv" / "bin" / "python"


def snapshot(evidence_dir: Path) -> set[str]:
    """File names in the Victim's evidence folder; empty when the folder does not exist."""
    if not evidence_dir.is_dir():
        return set()
    return {p.name for p in evidence_dir.iterdir() if p.is_file()}


def new_alive_logs(before: set[str], evidence_dir: Path) -> list[Path]:
    """`*-alive.json` files whose names were not in `before`, sorted by name (oldest first)."""
    names = sorted(n for n in snapshot(evidence_dir) - before if n.endswith(ALIVE_SUFFIX))
    return [evidence_dir / n for n in names]


def victim_env(base: Mapping[str, str], proxy_url: str) -> dict[str, str]:
    """A copy of `base` with `HTTP_PROXY`/`http_proxy` set and `NO_PROXY`/`no_proxy` removed.

    Keys are compared case-insensitively, because Windows environment names are.
    """
    drop = {"no_proxy", "http_proxy"}
    env = {k: v for k, v in base.items() if k.lower() not in drop}
    env["HTTP_PROXY"] = proxy_url
    env["http_proxy"] = proxy_url
    return env


def _decode(data: bytes | None) -> str:
    return (data or b"").decode("utf-8", errors="replace")


def run_victim(
    python: Path,
    script: Path,
    cwd: Path,
    env: Mapping[str, str],
    timeout: float = VICTIM_TIMEOUT,
    stop_timeout: float = STOP_TIMEOUT,
) -> VictimResult:
    """Run the Victim script, capture its output, terminate then kill it after `timeout` seconds."""
    started = time.monotonic()
    proc = subprocess.Popen(
        [str(python), str(script)],
        cwd=cwd,
        env=dict(env),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    timed_out = False
    try:
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            proc.terminate()
            try:
                out, err = proc.communicate(timeout=stop_timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                out, err = proc.communicate()
    finally:
        if proc.poll() is None:  # an exception (Ctrl+C included) interrupted the wait
            stop(proc, stop_timeout)
    ended = time.monotonic()
    return VictimResult(
        exit_code=None if timed_out else proc.returncode,
        timed_out=timed_out,
        stdout=_decode(out),
        stderr=_decode(err),
        started=started,
        ended=ended,
    )


def _url_host(url: object) -> str | None:
    """The `host[:port]` part of an absolute URL, without userinfo; None if there is none."""
    if not isinstance(url, str):
        return None
    try:
        netloc = urlsplit(url).netloc
    except ValueError:
        return None
    host = netloc.rpartition("@")[2]
    return host or None


def verdict(
    result: VictimResult,
    log_json: Mapping[str, Any] | None,
    events: Sequence[TimedEvent],
    table: RoutingTable,
    window: tuple[float, float],
) -> list[str]:
    """Failed Req 4.4 conditions, each named once; empty means the Alive_Verdict holds.

    `log_json` is the parsed new `*-alive.json` Victim_Log, or None when none appeared (then the
    conditions about that log fail too). `window` is the Victim's (start, exit) monotonic times.
    """
    failed: list[str] = []
    if result.timed_out or result.exit_code != 0:
        failed.append(COND_EXIT)
    if log_json is None:
        failed.extend([COND_NEW_LOG, COND_LOG_ALIVE, COND_ROUTED_URL])
    else:
        if not (log_json.get("status") == "ALIVE" and log_json.get("library_unmodified") is True):
            failed.append(COND_LOG_ALIVE)
        urls = log_json.get("urls_called")
        hosts = [_url_host(u) for u in urls] if isinstance(urls, list) else []
        if not any(h is not None and route(table, h) is not None for h in hosts):
            failed.append(COND_ROUTED_URL)
    start, end = window
    if not any(
        t.event.status == 200 and t.event.slug == table.slug and start <= t.received <= end
        for t in events
    ):
        failed.append(COND_RELAYED_200)
    return failed
