"""Pulse_Record tests: model unit tests (Req 7.3, 7.4) and Property 10 (Req 1.4, 1.5, 7.3-7.6)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import httpx
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from revenant.pulse.query import Failure
from revenant.pulse.record import (
    MAX_BEATS,
    MAX_TEXT,
    PROPERTY_IDS,
    Beat,
    Counterexample,
    PropertyResult,
    PulseRecord,
    ReplaySummary,
    Status,
    exit_code_of,
    overall_of,
    property_result,
    write_record,
)
from revenant.pulse.target import HttpTarget
from revenant.reanimate.redact import Redactor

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


# --- Property 10 (task 6.2) ------------------------------------------------------------------

REPO = Path(__file__).resolve().parents[2]

# Filler text: any printable character, newlines and tabs included (counterexamples quote bodies).
_FILLER = st.text(
    st.characters(blacklist_categories=("Cs", "Cc"), blacklist_characters="\\") | st.sampled_from("\n\t\r\\"),
    max_size=1500,
)
_API_KEY = st.from_regex(r"[0-9a-f]{20,32}", fullmatch=True)
_EMAIL = st.from_regex(r"[a-z0-9._%+-]{1,10}@[a-z0-9-]{1,8}\.[a-z]{2,4}", fullmatch=True)
_NAME = st.from_regex(r"[a-z]{3,8}", fullmatch=True)
_HOME = st.one_of(_NAME.map(lambda n: f"C:\\Users\\{n}"), _NAME.map(lambda n: f"/home/{n}"))
_SEP = st.sampled_from([" ", "\n", "\t", "\r", '"', "\\", "/", ":", ""])
_RUN_STATUS: st.SearchStrategy[Status] = st.sampled_from(["pass", "fail", "gap"])


def _home_forms(home: str) -> list[str]:
    """Native, forward-slash and JSON-escaped spellings of a Home_Path."""
    return sorted({home, home.replace("\\", "/"), home.replace("\\", "\\\\")})


@st.composite
def _runs(draw: st.DrawFn) -> tuple[PulseRecord, list[str], bool]:
    """A record as the runner builds it, plus the secrets embedded in its strings."""
    api_key, email, home = draw(_API_KEY), draw(_EMAIL), draw(_HOME)
    secrets = [api_key, email, home]

    def text() -> str:
        # The secrets sit before the filler so the 1000-character cut keeps them. Separators
        # include characters that JSON escapes (`\n`, `"`, `\`), as in a quoted response body.
        out = ""
        for part in draw(st.permutations(secrets)):
            out += draw(_SEP) + part
        return out + draw(_SEP) + draw(_FILLER)

    flatline = draw(st.booleans())
    statuses: list[Status] = ["not_run"] * 8 if flatline else draw(st.lists(_RUN_STATUS, min_size=8, max_size=8))
    props = []
    for prop_id, status in zip(PROPERTY_IDS, statuses, strict=True):
        failure = Failure(request=text(), expected=text(), observed=text()) if status == "fail" else None
        props.append(
            property_result(
                prop_id,
                title=text(),
                cites=[text()],
                status=status,
                examples_run=0 if status == "not_run" else draw(st.integers(0, 500)),
                elapsed_ms=draw(st.integers(0, 10**6)),
                failure=failure,
            )
        )
    beats = draw(
        st.lists(
            st.builds(
                Beat,
                property=st.sampled_from(PROPERTY_IDS),
                status_code=st.none() | st.integers(100, 599),
                ms=st.integers(0, 10_000),
            ),
            max_size=MAX_BEATS,
        )
    )
    rec = PulseRecord(
        slug="yahoo-finance-ichart",
        target=draw(st.sampled_from(["local", "http://127.0.0.1:8000", "https://demo.example.org:443"])),
        seed=draw(st.integers(0, 2**32 - 1)),
        examples=draw(st.integers(1, 1000)),
        started_at="2026-12-01T00:00:00.000000Z",
        ended_at="2026-12-01T00:00:09.000000Z",
        overall=overall_of(statuses, flatline),
        failed=[p.id for p in props if p.status == "fail"],
        gaps=[p.id for p in props if p.status == "gap"],
        properties=props,
        beats=beats,
    )
    return rec, secrets, flatline


# Feature: pulse, Property 10 (P10): The Pulse_Record is consistent, bounded and secret-free
@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow])
@given(run=_runs())
def test_p10_record_is_consistent_bounded_and_secret_free(
    run: tuple[PulseRecord, list[str], bool], tmp_path: Path
) -> None:
    """**Validates: Requirements 1.4, 1.5, 7.3, 7.4, 7.5**"""
    rec, (api_key, email, home), flatline = run
    statuses = [p.status for p in rec.properties]

    # Verdict and exit code (Req 1.4, 1.5, 7.3).
    if flatline:
        assert rec.overall == "flatline" and exit_code_of(rec.overall) == 1
    elif "fail" in statuses:
        assert rec.overall == "failing" and exit_code_of(rec.overall) == 1
    else:
        assert rec.overall == "alive" and exit_code_of(rec.overall) == 0
    assert rec.failed == [p.id for p in rec.properties if p.status == "fail"]
    assert rec.gaps == [p.id for p in rec.properties if p.status == "gap"]

    # Round trip with a redactor that changes nothing.
    plain = tmp_path / "plain" / "pulse.json"
    write_record(plain, rec, lambda s: s)
    assert PulseRecord.model_validate_json(plain.read_bytes()) == rec

    # Secret-free bytes on disk (Req 7.5), and the redacted record is still well formed.
    path = tmp_path / "redacted" / "pulse.json"
    write_record(path, rec, Redactor(api_key, home))
    raw = path.read_bytes()
    disk = raw.decode("utf-8")
    assert api_key not in disk
    assert email not in disk
    for form in _home_forms(home):
        assert form not in disk
    data = json.loads(raw)
    PulseRecord.model_validate(data)

    # `counterexample` exactly for `fail`, each string at most 1000 characters (Req 7.3).
    for entry in data["properties"]:
        assert ("counterexample" in entry) == (entry["status"] == "fail")
        if "counterexample" in entry:
            assert set(entry["counterexample"]) == {"request", "expected", "observed"}
            assert all(len(v) <= MAX_TEXT for v in entry["counterexample"].values())
        if entry["status"] == "not_run":
            assert entry["examples_run"] == 0
    assert len(data["beats"]) == len(rec.beats) <= MAX_BEATS
    assert [b["status_code"] for b in data["beats"]] == [b.status_code for b in rec.beats]


# Feature: pulse, Property 10 (P10): The Pulse_Record is consistent, bounded and secret-free
@settings(max_examples=100, deadline=None)
@given(
    sends=st.lists(
        st.tuples(st.sampled_from(PROPERTY_IDS), st.sampled_from([200, 404, 500])),
        max_size=MAX_BEATS + 40,
    )
)
def test_p10_only_the_first_300_beats_are_kept_in_send_order(sends: list[tuple[str, int]]) -> None:
    """**Validates: Requirements 7.4**

    The cap is enforced where Beats are created, in `HttpTarget.get`; `PulseRecord` only rejects
    more than 300."""
    queue = list(sends)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(queue.pop(0)[1], content=b"")

    with HttpTarget("http://127.0.0.1:1", transport=httpx.MockTransport(handler)) as target:
        for prop_id, _ in sends:
            target.get("/table.csv?s=AAPL", prop_id)
        beats = list(target.beats)
    kept = sends[:MAX_BEATS]
    assert [(b.property, b.status_code) for b in beats] == kept


def test_pulse_record_path_is_not_gitignored() -> None:
    """Req 7.6: `git check-ignore` exits 1 for the committed Pulse_Record path."""
    done = subprocess.run(
        ["git", "check-ignore", "-q", "crypt/yahoo-finance-ichart/pulse.json"],
        cwd=REPO,
        capture_output=True,
        check=False,
    )
    assert done.returncode == 1


def test_failed_write_leaves_the_earlier_record_byte_identical(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Req 7.3: a write that fails (broken redaction, or the rename failing) keeps the earlier
    record byte for byte and leaves no temp file."""
    path = tmp_path / "crypt" / "yahoo-finance-ichart" / "pulse.json"
    write_record(path, record(ALIVE, "alive", beats=3), lambda s: s)
    before = path.read_bytes()
    failing = record(["fail"] + ALIVE[1:], "failing")

    with pytest.raises(ValidationError):
        write_record(path, failing, lambda s: "")  # redaction that breaks the record
    assert path.read_bytes() == before

    def broken_replace(src: object, dst: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("revenant.exhume.store.os.replace", broken_replace)
    with pytest.raises(OSError):
        write_record(path, failing, lambda s: s)
    assert path.read_bytes() == before
    assert sorted(p.name for p in path.parent.iterdir()) == ["pulse.json"]
