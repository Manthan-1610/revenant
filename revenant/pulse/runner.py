"""`revenant pulse <slug>`: preflight, Target, Demo_Request, PL1-PL8, Pulse_Record (Req 1, 2, 7).

Order (design, Architecture): preflight -> Oracle -> Local_Target or Remote URL -> Demo_Request
once -> donor check (Remote only) -> PL1..PL8 inside `isolated_storage()` -> `finally` stop the
Local_Target -> write the Pulse_Record -> print one line per Property. Hypothesis is imported
only after preflight (`properties`, `engine`), so a missing package is a preflight finding.
"""

from __future__ import annotations

import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import httpx

from revenant.pulse.errors import PulseError
from revenant.pulse.preflight import Inputs, preflight
from revenant.pulse.query import path_query
from revenant.pulse.record import (
    PULSE_FILE,
    Beat,
    PropertyResult,
    PulseRecord,
    exit_code_of,
    overall_of,
    write_record,
)
from revenant.pulse.target import (
    Flatline,
    HttpTarget,
    LocalTarget,
    OnSend,
    PulseContext,
    RunConfig,
    check_donor,
    start_local,
)
from revenant.reanimate.check import Limits
from revenant.reanimate.redact import Redactor

SEED_BOUND = 2**32
LOCAL = "local"


def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _draw_seed() -> int:
    return secrets.randbelow(SEED_BOUND)


@dataclass
class PulseDeps:
    """Injected collaborators. Defaults run the real thing from the current directory; tests
    pass a `tmp_path` root so the committed Pulse_Record is never touched."""

    root: Path = field(default_factory=Path.cwd)
    transport: httpx.BaseTransport | None = None
    limits: Limits = field(default_factory=Limits)
    redactor: Callable[[str], str] = field(default_factory=Redactor.from_env)
    clock: Callable[[], float] = time.monotonic
    now: Callable[[], str] = _now_iso
    on_send: OnSend | None = None
    draw_seed: Callable[[], int] = _draw_seed


@dataclass
class PulseOutcome:
    """Exit code, stdout lines and stderr lines, all redacted, in print order per stream."""

    code: int
    lines: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class _Out:
    def __init__(self, outcome: PulseOutcome, redactor: Callable[[str], str]) -> None:
        self.outcome = outcome
        self.redactor = redactor

    def line(self, text: str) -> None:
        self.outcome.lines.append(self.redactor(text))

    def error(self, stage: str, message: str) -> None:
        for part in message.splitlines() or [""]:
            self.outcome.errors.append(self.redactor(f"error: {stage}: {part}"))


def _not_run() -> list[PropertyResult]:
    from revenant.pulse.properties import SPECS

    return [
        PropertyResult(
            id=spec.id,
            title=spec.title,
            cites=list(spec.cites),
            status="not_run",
            examples_run=0,
            elapsed_ms=0,
        )
        for spec in SPECS
    ]


def _run_properties(ctx: PulseContext) -> list[PropertyResult]:
    from revenant.pulse.engine import isolated_storage
    from revenant.pulse.properties import SPECS

    with isolated_storage():
        return [spec.run(ctx) for spec in SPECS]


def _report(out: _Out, results: list[PropertyResult]) -> None:
    """Req 1.4, 1.5: one line per Property in PL order, then each counterexample."""
    for result in results:
        out.line(f"{result.id} {result.title}: {result.status}")
    for result in results:
        if result.counterexample is not None:
            cx = result.counterexample
            out.line(
                f"{result.id} counterexample: request {cx.request}; "
                f"expected {cx.expected}; observed {cx.observed}"
            )


def _execute(slug: str, inputs: Inputs, config: RunConfig, deps: PulseDeps, out: _Out) -> int:
    started_at = deps.now()
    oracle = inputs.oracle
    slug_dir = deps.root / "crypt" / slug
    local: LocalTarget | None = None
    flatline: str | None = None
    results: list[PropertyResult] = []
    beats: list[Beat] = []
    try:
        if inputs.remote is None:
            started = start_local(slug_dir, deps.root, deps.limits)
            if isinstance(started, Flatline):
                flatline = started.reason
                base = ""
            else:
                local = started
                base = local.base
        else:
            base = inputs.remote.base()
        if flatline is None:
            with HttpTarget(
                base,
                transport=deps.transport,
                on_send=deps.on_send,
                deadline=deps.limits.request,
                clock=deps.clock,
            ) as target:
                demo = target.send_demo(path_query(oracle, oracle.demo))
                if demo is None:
                    flatline = (
                        f"no response to the Demo_Request within {deps.limits.request:g} seconds"
                    )
                elif inputs.remote is not None and (problem := check_donor(demo, oracle)):
                    out.error("target", problem)
                    return 2
                else:
                    ctx = PulseContext(
                        oracle=oracle,
                        target=target,
                        config=config,
                        index=inputs.index,
                        evidence_root=inputs.evidence_root,
                        clock=deps.clock,
                    )
                    results = _run_properties(ctx)
                    beats = list(target.beats)
    finally:
        if local is not None:
            local.stop()
    if flatline is not None:
        out.error("target", f"flatline: {flatline}")
        results = _not_run()
    overall = overall_of((r.status for r in results), flatline is not None)
    record = PulseRecord(
        slug=slug,
        target=LOCAL if inputs.remote is None else inputs.remote.display(),
        seed=config.seed,
        examples=config.examples,
        started_at=started_at,
        ended_at=deps.now(),
        overall=overall,
        failed=[r.id for r in results if r.status == "fail"],
        gaps=[r.id for r in results if r.status == "gap"],
        properties=results,
        beats=beats,
    )
    write_record(slug_dir / PULSE_FILE, record, deps.redactor)
    _report(out, results)
    return exit_code_of(overall)


def pulse(
    slug: str,
    url: str | None,
    examples: int,
    seed: int | None,
    deps: PulseDeps | None = None,
) -> PulseOutcome:
    """Run Pulse for `slug` and return the exit code and the redacted console lines.

    Exit 2: preflight failure or Remote_Target donor mismatch (no file written). Exit 1: a
    failed Property or a Flatline (record written), Ctrl+C or an internal error (no record).
    Exit 0: every Property `pass` or `gap`.
    """
    deps = deps or PulseDeps()
    outcome = PulseOutcome(code=1)
    out = _Out(outcome, deps.redactor)
    try:
        inputs = preflight(slug, url, deps.root)
        config = RunConfig(seed=deps.draw_seed() if seed is None else seed, examples=examples)
        outcome.code = _execute(slug, inputs, config, deps, out)
    except PulseError as exc:
        out.error(exc.stage, exc.message)
        outcome.code = exc.code
    except KeyboardInterrupt:
        out.error("pulse", "interrupted")
        outcome.code = 1
    # A Pulse bug (design D4): the Local_Target is already stopped by `finally`; no record.
    except Exception as exc:  # noqa: BLE001
        out.error("pulse", f"internal: {exc}")
        outcome.code = 1
    return outcome
