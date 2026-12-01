"""Property 2 and examples for build_graveyard and the Graveyard_Document (graveyard Req 2)."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from revenant.api.graveyard import (
    VICTIM_FIELDS,
    Graveyard,
    GraveyardError,
    build_graveyard,
    victim_log_view,
)
from tests.api.helpers import (
    ALIVE_LOG,
    DEAD_LOG,
    GRAVEYARD_INPUTS,
    REPO,
    assert_no_private_data,
    copy_graveyard_inputs,
)

# Fields Req 2.9 names explicitly as excluded; real victim logs carry most of them.
EXCLUDED_FIELDS = (
    "traceback",
    "platform",
    "python",
    "http_proxy",
    "library_sha256",
    "urls_called",
    "victim_log",
    "replay_keys",
)
LINE_BREAKS = ("\n", "\r\n", "\r")

# Text with no line-break character of any kind, so the expected first line is unambiguous.
_line = st.text(
    alphabet=st.characters(
        blacklist_categories=("Cs",),
        blacklist_characters="\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029",
    ),
    max_size=20,
)
_json_value = st.recursive(
    st.none() | st.booleans() | st.integers() | st.text(max_size=10),
    lambda inner: (
        st.lists(inner, max_size=3) | st.dictionaries(st.text(max_size=5), inner, max_size=3)
    ),
    max_leaves=6,
)
_sample = st.dictionaries(
    st.text(max_size=10),
    st.dictionaries(st.text(max_size=8), st.text(max_size=8), max_size=3),
    max_size=3,
)
_WHITELIST_VALUES: dict[str, st.SearchStrategy[Any]] = {
    "status": st.sampled_from(["DEAD", "ALIVE"]) | st.text(max_size=10),
    "call": st.text(max_size=30),
    "library": st.text(max_size=20),
    "library_unmodified": st.booleans(),
    "rows": st.integers(min_value=0, max_value=10_000),
    "sample": _sample,
    "ran_at_utc": st.text(max_size=25),
}


@st.composite
def multiline_errors(draw: st.DrawFn) -> tuple[str, str]:
    """An error text with at least one line break, and its expected first line."""
    lines = draw(st.lists(_line, min_size=2, max_size=5))
    text = lines[0]
    for line in lines[1:]:
        text += draw(st.sampled_from(LINE_BREAKS)) + line
    return text, lines[0]


@st.composite
def victim_logs(draw: st.DrawFn) -> tuple[dict[str, Any], str | None]:
    """A victim-log dict with some whitelisted keys omitted and arbitrary extra keys added."""
    raw: dict[str, Any] = {}
    for key, values in _WHITELIST_VALUES.items():
        if draw(st.booleans()):
            raw[key] = draw(values)
    expected_error: str | None = None
    if draw(st.booleans()):
        raw["error"], expected_error = draw(multiline_errors())
    extra_keys = draw(st.lists(st.sampled_from(EXCLUDED_FIELDS), unique=True))
    extra_keys += draw(
        st.lists(st.text(max_size=12).filter(lambda k: k not in VICTIM_FIELDS), max_size=4)
    )
    for key in extra_keys:
        raw[key] = draw(_json_value)
    return raw, expected_error


# Feature: graveyard, Property 2: Victim log whitelist
@settings(max_examples=100)
@given(case=victim_logs())
def test_victim_log_whitelist(case: tuple[dict[str, Any], str | None]) -> None:
    """**Validates: Requirements 2.8, 2.9**"""
    raw, expected_error = case
    view = victim_log_view(raw).model_dump()

    assert set(view) == set(VICTIM_FIELDS)
    for key in VICTIM_FIELDS:
        if key == "error":
            continue
        assert view[key] == raw.get(key)
    assert view["error"] == expected_error
    if view["error"] is not None:
        assert "\n" not in view["error"]
        assert "\r" not in view["error"]


# ---------------------------------------------------------------------------------------------
# Examples from the committed files (Req 2.11)
# ---------------------------------------------------------------------------------------------


def _raw_json(rel: str) -> Any:
    return json.loads((REPO / rel).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def doc() -> Graveyard:
    return build_graveyard(REPO)


def test_tombstone_copied_unchanged(doc: Graveyard) -> None:
    raw = tomllib.loads((REPO / "tombstones/yahoo-finance-ichart.toml").read_text("utf-8"))
    t = doc.tombstone
    assert t.name == raw["name"] == "Yahoo Finance historical prices"
    assert t.died == raw["died"] == "2017-05"
    assert t.hosts == raw["hosts"]
    assert t.hosts == [
        "ichart.yahoo.com",
        "ichart.finance.yahoo.com",
        "real-chart.finance.yahoo.com",
    ]
    assert t.donor_symbols == raw["donor_symbols"] == ["AAPL", "MSFT", "^GSPC", "YHOO"]
    assert t.donor_cover == raw["donor_cover"] == ["2016-01-04", "2016-01-08"]


def test_exhume_figures(doc: Graveyard) -> None:
    e = doc.exhume
    assert e.captures == 160
    assert e.hosts == 3
    assert e.by_kind == {"data": 150, "error": 10}
    assert e.per_host == {
        "ichart.yahoo.com": 54,
        "ichart.finance.yahoo.com": 53,
        "real-chart.finance.yahoo.com": 53,
    }
    assert e.oldest == "2004-06-09"
    assert e.newest == "2017-03-19"


def test_autopsy_figures(doc: Graveyard) -> None:
    assert doc.autopsy.documented_parameters == 9
    assert doc.autopsy.quirks == [
        "months are 0-indexed",
        "rows newest first",
        "trailing server comment line",
        "header-only body is valid",
    ]


def test_reanimate_figures(doc: Graveyard) -> None:
    r = doc.reanimate
    assert r.kiro_version == "kiro-cli 3.6.2"
    assert r.build_seconds == 34
    assert (r.checks_passed, r.checks_total) == (3, 3)
    assert r.check_names == ["demo", "unknown_symbol", "weekly"]


def test_pulse_figures(doc: Graveyard) -> None:
    raw = _raw_json("crypt/yahoo-finance-ichart/pulse.json")
    p = doc.pulse
    assert p.overall == raw["overall"] == "alive"
    assert p.gaps == raw["gaps"] == ["PL7", "PL8"]
    assert [prop.id for prop in p.properties] == [f"PL{n}" for n in range(1, 9)]
    assert [prop.model_dump() for prop in p.properties] == [
        {"id": prop["id"], "title": prop["title"], "status": prop["status"]}
        for prop in raw["properties"]
    ]
    assert p.replay_text == "replayed 7 of 160"
    assert len(p.beats) <= 300
    assert [beat.model_dump() for beat in p.beats] == raw["beats"][:300]


def test_haunt_and_donors(doc: Graveyard) -> None:
    assert doc.haunt.status == "alive"
    assert doc.haunt.alive.status == _raw_json(ALIVE_LOG)["status"]
    assert doc.haunt.dead.status == _raw_json(DEAD_LOG)["status"]
    raw = _raw_json("crypt/yahoo-finance-ichart/donor/index.json")["entries"]
    assert {sym: d.model_dump() for sym, d in doc.donors.items()} == {
        sym: {"first_date": e["first_date"], "last_date": e["last_date"]} for sym, e in raw.items()
    }
    assert doc.donors["AAPL"].first_date == "1980-12-12"
    assert doc.donors["AAPL"].last_date == "2016-12-21"


def test_victim_logs_whitelisted(doc: Graveyard) -> None:
    assert doc.haunt.alive == victim_log_view(_raw_json(ALIVE_LOG))
    assert doc.haunt.dead == victim_log_view(_raw_json(DEAD_LOG))


# ---------------------------------------------------------------------------------------------
# Errors (Req 2.10)
# ---------------------------------------------------------------------------------------------

DEAD_GLOB = "victims/ystockquote/evidence/*-dead.json"


@pytest.fixture
def inputs(tmp_path: Path) -> Path:
    return copy_graveyard_inputs(tmp_path / "root")


def test_tmp_copy_builds(inputs: Path) -> None:
    assert build_graveyard(inputs) == build_graveyard(REPO)


@pytest.mark.parametrize("rel", GRAVEYARD_INPUTS)
def test_missing_file_named(inputs: Path, rel: str) -> None:
    (inputs / rel).unlink()
    # Deleting the only Dead_Log leaves no *-dead.json, so the error names the glob instead.
    expected = DEAD_GLOB if rel == DEAD_LOG else rel
    with pytest.raises(GraveyardError) as info:
        build_graveyard(inputs)
    assert expected in str(info.value)


@pytest.mark.parametrize("garbage", [b"{ not valid", b"\xff\xfe\x00"], ids=["syntax", "bytes"])
@pytest.mark.parametrize("rel", GRAVEYARD_INPUTS)
def test_corrupt_file_named(inputs: Path, rel: str, garbage: bytes) -> None:
    (inputs / rel).write_bytes(garbage)
    with pytest.raises(GraveyardError) as info:
        build_graveyard(inputs)
    assert rel in str(info.value)


def test_no_victim_log_named(inputs: Path) -> None:
    rel = "crypt/yahoo-finance-ichart/haunt.json"
    haunt = json.loads((inputs / rel).read_text("utf-8"))
    del haunt["victim_log"]
    (inputs / rel).write_text(json.dumps(haunt), "utf-8")
    with pytest.raises(GraveyardError) as info:
        build_graveyard(inputs)
    assert rel in str(info.value)


def test_no_dead_log_named(inputs: Path) -> None:
    (inputs / DEAD_LOG).rename(inputs / DEAD_LOG.replace("-dead.json", "-dead.json.bak"))
    with pytest.raises(GraveyardError) as info:
        build_graveyard(inputs)
    assert DEAD_GLOB in str(info.value)


# ---------------------------------------------------------------------------------------------
# Privacy (Req 2.12)
# ---------------------------------------------------------------------------------------------


def test_document_has_no_private_data(doc: Graveyard) -> None:
    assert_no_private_data(doc.model_dump(mode="json"))


@pytest.mark.parametrize(
    "obj",
    [
        {"a": [{"b": "C:\\Users\\me"}]},
        {"x": "Traceback (most recent call last)"},
        {"TRACEBACK": 1},
        ["d:\\path"],
    ],
)
def test_privacy_helper_catches(obj: Any) -> None:
    with pytest.raises(AssertionError):
        assert_no_private_data(obj)
