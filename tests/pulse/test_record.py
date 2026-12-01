"""Unit tests for the Pulse_Record models (Req 7.3, 7.4)."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from revenant.pulse.record import (
    PROPERTY_IDS,
    Beat,
    Counterexample,
    PropertyResult,
    PulseRecord,
    ReplaySummary,
    Status,
)

CE = Counterexample(request="/table.csv?s=AAPL", expected="2016-01-06 row", observed="missing")


def result(prop_id: str, status: Status, **extra: object) -> PropertyResult:
    if status == "fail" and "counterexample" not in extra:
        extra["counterexample"] = CE
    runs = 0 if status == "not_run" else 20
    return PropertyResult(
        id=prop_id, title="T", cites=["Gen 4.1"], status=status, examples_run=runs, elapsed_ms=5, **extra
    )


def record(statuses: list[Status], overall: str, beats: int = 0) -> PulseRecord:
    props = [result(i, s) for i, s in zip(PROPERTY_IDS, statuses, strict=True)]
    return PulseRecord(
        slug="yahoo-finance-ichart",
        target="local",
        seed=20261204,
        examples=20,
        started_at="2026-12-01T00:00:00Z",
        ended_at="2026-12-01T00:00:09Z",
        overall=overall,  # type: ignore[arg-type]
        failed=[p.id for p in props if p.status == "fail"],
        gaps=[p.id for p in props if p.status == "gap"],
        properties=props,
        beats=[Beat(property="PL1", status_code=200, ms=3)] * beats,
    )


ALIVE: list[Status] = ["pass"] * 6 + ["gap", "gap"]


def test_counterexample_strings_are_cut_to_1000_characters() -> None:
    ce = Counterexample(request="r" * 1500, expected="e" * 1000, observed="o")
    assert (len(ce.request), len(ce.expected), ce.observed) == (1000, 1000, "o")


def test_counterexample_set_exactly_when_fail() -> None:
    with pytest.raises(ValidationError):
        PropertyResult(id="PL1", title="T", cites=[], status="fail", examples_run=1, elapsed_ms=0)
    with pytest.raises(ValidationError):
        result("PL1", "pass", counterexample=CE)
    assert result("PL1", "fail").counterexample == CE


def test_absent_counterexample_and_replay_are_left_out_of_the_json() -> None:
    data = json.loads(result("PL1", "pass").model_dump_json())
    assert "counterexample" not in data and "replay" not in data
    summary = ReplaySummary(text="replayed 7 of 160", replay_keys=["a"], self_keys=[], reasons={"error": 10})
    data = json.loads(result("PL6", "fail", replay=summary).model_dump_json())
    assert data["counterexample"]["observed"] == "missing"
    assert data["replay"]["text"] == "replayed 7 of 160"


def test_records_round_trip_for_each_overall() -> None:
    for statuses, overall in [
        (ALIVE, "alive"),
        (["pass", "fail"] + ALIVE[2:], "failing"),
        (["not_run"] * 8, "flatline"),
    ]:
        rec = record(statuses, overall)
        assert PulseRecord.model_validate_json(rec.model_dump_json()) == rec
    assert record(ALIVE, "alive").gaps == ["PL7", "PL8"]


@pytest.mark.parametrize(
    ("statuses", "overall"),
    [
        (ALIVE, "failing"),
        (["fail"] + ALIVE[1:], "alive"),
        (ALIVE, "flatline"),
        (["not_run"] * 8, "alive"),
        (["not_run"] + ALIVE[1:], "alive"),
    ],
)
def test_overall_must_agree_with_statuses(statuses: list[Status], overall: str) -> None:
    with pytest.raises(ValidationError):
        record(statuses, overall)


def test_failed_gaps_and_property_order_are_checked() -> None:
    good = record(ALIVE, "alive")
    with pytest.raises(ValidationError):
        PulseRecord.model_validate({**good.model_dump(), "gaps": ["PL8", "PL7"]})
    with pytest.raises(ValidationError):
        PulseRecord.model_validate({**good.model_dump(), "failed": ["PL1"]})
    swapped = good.model_dump()
    swapped["properties"][0], swapped["properties"][1] = swapped["properties"][1], swapped["properties"][0]
    with pytest.raises(ValidationError):
        PulseRecord.model_validate(swapped)
    with pytest.raises(ValidationError):
        PulseRecord.model_validate({**good.model_dump(), "properties": good.model_dump()["properties"][:7]})


def test_beats_are_capped_at_300_and_extra_keys_forbidden() -> None:
    assert len(record(ALIVE, "alive", beats=300).beats) == 300
    with pytest.raises(ValidationError):
        record(ALIVE, "alive", beats=301)
    with pytest.raises(ValidationError):
        Beat.model_validate({"property": "PL1", "status_code": None, "ms": 0, "extra": 1})
    assert Beat(property="PL1", status_code=None, ms=10000).status_code is None
