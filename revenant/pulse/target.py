"""The Target under test: HTTP requests with Beats, and the Local_Target lifecycle (design D5).

The Local_Target is started only with Reanimate's `free_port`, `serve`, `wait_ready` and stopped
with its `stop`; this module contains no second server launcher (Req 2.1).
"""

from __future__ import annotations

import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Self

import httpx

from revenant.exhume.models import Index
from revenant.pulse.oracle import Oracle
from revenant.pulse.query import Observed
from revenant.pulse.record import MAX_BEATS, Beat
from revenant.reanimate.check import Limits, base_url, free_port, serve, stop, wait_ready
from revenant.reanimate.errors import ReanimateError

DEADLINE = 10.0  # seconds from send to complete response (Req 2.5, 2.6)
DONOR_HEADER = "x-revenant-donor"
DEMO = "demo"  # the `on_send` property name of the Demo_Request; it never gets a Beat

OnSend = Callable[[str, str], None]


class HttpTarget:
    """One httpx client for every request of a run. `base` is `RemoteSpec.base()` or the
    Local_Target's `http://127.0.0.1:<port>`; request URLs are built as strings, so `^`, `%5E`
    and `%5e` reach the Target as written."""

    def __init__(
        self,
        base: str,
        transport: httpx.BaseTransport | None = None,
        on_send: OnSend | None = None,
        max_beats: int = MAX_BEATS,
        deadline: float = DEADLINE,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.base = base
        self.on_send = on_send
        self.max_beats = max_beats
        self.deadline = deadline
        self.clock = clock
        self.beats: list[Beat] = []
        self._client = httpx.Client(
            transport=transport,
            trust_env=False,  # a Haunt HTTP_PROXY in the shell must not route Pulse
            follow_redirects=False,
            timeout=httpx.Timeout(deadline),
        )

    def url(self, target: str) -> str:
        """`base + endpoint_path + "?" + query`; `target` is the path and query."""
        return self.base + target

    def get(self, target: str, prop_id: str) -> Observed | None:
        """Send `target` (path and query) for Property `prop_id`; None for no response within
        the deadline (Req 2.6). Appends a Beat while fewer than `max_beats` exist (Req 7.4)."""
        observed, ms = self._send(target, prop_id)
        if len(self.beats) < self.max_beats:
            status = observed.status if observed is not None else None
            self.beats.append(Beat(property=prop_id, status_code=status, ms=ms))
        return observed

    def send_demo(self, target: str) -> Observed | None:
        """Send the Demo_Request (`path_query(oracle, oracle.demo)`) once (Req 2.3); it adds no
        Beat (Req 7.4). `on_send` sees it under the property name `demo`."""
        observed, _ = self._send(target, DEMO)
        return observed

    def _send(self, target: str, prop_id: str) -> tuple[Observed | None, int]:
        if self.on_send is not None:
            self.on_send(prop_id, target)
        start = self.clock()
        stop_at = start + self.deadline
        try:
            with self._client.stream("GET", self.url(target)) as response:
                chunks: list[bytes] = []
                # httpx times out per read, not per response: check the wall clock per chunk.
                for chunk in response.iter_bytes():
                    chunks.append(chunk)
                    if self.clock() > stop_at:
                        return None, _ms(self.deadline)
                if self.clock() > stop_at:
                    return None, _ms(self.deadline)
                observed = Observed(
                    status=response.status_code,
                    headers=response.headers.multi_items(),
                    body=b"".join(chunks),
                )
        except httpx.HTTPError:
            return None, _ms(min(self.clock() - start, self.deadline))
        return observed, _ms(self.clock() - start)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


def _ms(seconds: float) -> int:
    return max(0, round(seconds * 1000))


@dataclass(frozen=True)
class RunConfig:
    """`--seed` and `--examples` of one run (Req 7.1)."""

    seed: int
    examples: int


@dataclass(frozen=True)
class PulseContext:
    """What every Property runs against: the Oracle, the Target, the run config, the
    Evidence_Index with its root (PL6) and a monotonic clock for `elapsed_ms`."""

    oracle: Oracle
    target: HttpTarget
    config: RunConfig
    index: Index
    evidence_root: Path
    clock: Callable[[], float] = time.monotonic

    def elapsed_ms(self, start: float) -> int:
        return _ms(self.clock() - start)


@dataclass(frozen=True)
class Flatline:
    """The Target never answered (Req 2.5); `reason` says why."""

    reason: str


@dataclass(frozen=True)
class LocalTarget:
    """A Revenant_Server started from `crypt/<slug>/server.py` by Reanimate's `serve`."""

    proc: subprocess.Popen[bytes]
    port: int
    stop_timeout: float

    @property
    def base(self) -> str:
        return base_url(self.port)

    def stop(self) -> None:
        """Reanimate's `stop`: terminate, wait `stop_timeout` (10 s), then kill (Req 2.7)."""
        stop(self.proc, self.stop_timeout)


def start_local(slug_dir: Path, root: Path, limits: Limits | None = None) -> LocalTarget | Flatline:
    """Start the Local_Target and wait for its first answer (30 s by default, Req 2.1); a
    `ReanimateError` from `wait_ready` (silent or exited early) becomes a Flatline (Req 2.5),
    with the process already stopped."""
    limits = limits or Limits()
    port = free_port()
    proc = serve(slug_dir.resolve(), port, root.resolve())
    try:
        wait_ready(proc, port, limits.ready)
    except ReanimateError as exc:
        stop(proc, limits.stop)
        return Flatline(exc.message)
    except BaseException:
        stop(proc, limits.stop)
        raise
    return LocalTarget(proc, port, limits.stop)


def check_donor(observed: Observed, oracle: Oracle) -> str | None:
    """Req 2.4: a Remote_Target's Demo_Request response must carry exactly one `X-Revenant-Donor`
    equal to the Demo symbol's Donor_Header_Value; otherwise the message with both values."""
    symbol = oracle.demo.get("s")
    donor = oracle.donors.get(symbol) if symbol is not None else None
    want = donor.header_value if donor is not None else "absent"
    got = [value for name, value in observed.headers if name.lower() == DONOR_HEADER]
    if got == [want]:
        return None
    seen = ", ".join(got) if got else "absent"
    return f"target serves different donor data: expected X-Revenant-Donor {want}, observed {seen}"
