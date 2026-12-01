"""Pulse_Record: `crypt/<slug>/pulse.json` (Req 7.3-7.5): models, verdict and atomic writer."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from revenant.exhume.store import atomic_write
from revenant.pulse.query import Failure

Status = Literal["pass", "fail", "gap", "not_run"]
Overall = Literal["alive", "failing", "flatline"]

PROPERTY_IDS: tuple[str, ...] = tuple(f"PL{n}" for n in range(1, 9))
MAX_TEXT = 1000  # each Counterexample string is cut to its first 1000 characters (Req 7.3)
MAX_BEATS = 300  # Req 7.4


class Counterexample(BaseModel):
    """The shrunk failing example of a `fail` Property; `request` is path and query."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    request: str
    expected: str
    observed: str

    @field_validator("request", "expected", "observed")
    @classmethod
    def _cut(cls, value: str) -> str:
        return value[:MAX_TEXT]


class ReplaySummary(BaseModel):
    """PL6 detail (Req 5.5): `text` is `replayed N of T`; keys are Evidence_Index keys, ascending."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str
    replay_keys: list[str]
    self_keys: list[str]
    reasons: dict[str, int]


class PropertyResult(BaseModel):
    """One `properties` entry of the Pulse_Record."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    title: str
    cites: list[str]
    status: Status
    examples_run: int = Field(ge=0)  # 0 for not_run
    elapsed_ms: int = Field(ge=0)
    counterexample: Counterexample | None = Field(None, exclude_if=lambda v: v is None)
    replay: ReplaySummary | None = Field(None, exclude_if=lambda v: v is None)  # PL6 only

    @model_validator(mode="after")
    def _counterexample_iff_fail(self) -> PropertyResult:
        if (self.counterexample is not None) != (self.status == "fail"):
            raise ValueError("counterexample must be set exactly when status is 'fail'")
        if self.status == "not_run" and self.examples_run != 0:
            raise ValueError("examples_run must be 0 for status 'not_run'")
        return self


class Beat(BaseModel):
    """One request sent during a Property; `status_code` is None for no response."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    property: str
    status_code: int | None
    ms: int = Field(ge=0)


class PulseRecord(BaseModel):
    """`crypt/<slug>/pulse.json`. `target` is `local` or `scheme://host:port`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    slug: str
    target: str
    seed: int = Field(ge=0)
    examples: int = Field(ge=1)
    started_at: str  # ISO 8601 UTC with "Z"
    ended_at: str
    overall: Overall
    failed: list[str]  # Property ids, PL order
    gaps: list[str]
    properties: list[PropertyResult]  # exactly PL1..PL8, in order
    beats: list[Beat] = Field(max_length=MAX_BEATS)  # send order, no Demo_Request

    @model_validator(mode="after")
    def _consistent(self) -> PulseRecord:
        ids = tuple(p.id for p in self.properties)
        if ids != PROPERTY_IDS:
            raise ValueError(f"properties must be exactly {', '.join(PROPERTY_IDS)} in order")
        statuses = [p.status for p in self.properties]
        if self.failed != [p.id for p in self.properties if p.status == "fail"]:
            raise ValueError("failed must list the ids of the 'fail' properties in order")
        if self.gaps != [p.id for p in self.properties if p.status == "gap"]:
            raise ValueError("gaps must list the ids of the 'gap' properties in order")
        if self.overall == "flatline":
            expected_ok = all(s == "not_run" for s in statuses)
        elif self.overall == "failing":
            expected_ok = "fail" in statuses and "not_run" not in statuses
        else:
            expected_ok = all(s in ("pass", "gap") for s in statuses)
        if not expected_ok:
            raise ValueError(f"overall {self.overall!r} disagrees with the property statuses")
        return self


def property_result(
    prop_id: str,
    title: str,
    cites: Sequence[str],
    status: Status,
    examples_run: int,
    elapsed_ms: int,
    failure: Failure | None = None,
    replay: ReplaySummary | None = None,
) -> PropertyResult:
    """A PropertyResult; `failure` becomes the counterexample (given only for `fail`)."""
    counterexample = None
    if failure is not None:
        counterexample = Counterexample(
            request=failure.request, expected=failure.expected, observed=failure.observed
        )
    return PropertyResult(
        id=prop_id,
        title=title,
        cites=list(cites),
        status=status,
        examples_run=examples_run,
        elapsed_ms=elapsed_ms,
        counterexample=counterexample,
        replay=replay,
    )


PULSE_FILE = "pulse.json"


def overall_of(statuses: Iterable[Status], flatline: bool) -> Overall:
    """Req 7.3: `flatline` for a Flatline, `failing` when any Property failed, else `alive`."""
    if flatline:
        return "flatline"
    return "failing" if "fail" in statuses else "alive"


def exit_code_of(overall: Overall) -> int:
    """Req 1.4, 1.5, 2.5: 0 when alive, 1 when failing or flatline."""
    return 0 if overall == "alive" else 1


def _redact(value: object, redactor: Callable[[str], str]) -> object:
    """Every string (dict keys included) of a JSON-mode dump, passed through the Redactor."""
    if isinstance(value, str):
        return redactor(value)
    if isinstance(value, dict):
        return {redactor(k): _redact(v, redactor) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(v, redactor) for v in value]
    return value


def write_record(path: Path, record: PulseRecord, redactor: Callable[[str], str]) -> None:
    """Pass every string of the record through the Redactor (Req 7.5), re-validate it
    (redaction must keep a valid record), then write it atomically, so an earlier record stays
    unchanged until the new one is complete (Req 7.3).

    Strings are redacted before serialization, not the JSON text: redacting the text could
    split a JSON escape (`\\n` followed by an email gives `\\[REDACTED]`) and corrupt the file."""
    redacted = PulseRecord.model_validate(_redact(record.model_dump(mode="json"), redactor))
    text = redacted.model_dump_json(indent=2) + "\n"
    atomic_write(path, text.encode("utf-8"))
