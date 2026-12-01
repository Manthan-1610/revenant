"""Example tests for `revenant.pulse.judges` and the `tests/pulse/fixtures/defects.py` responder.

Pure: no server and no network. The committed Oracle is read only.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest

from revenant.pulse import judges as j
from revenant.pulse.oracle import Oracle
from revenant.pulse.query import Failure, Observed, Query
from tests.pulse.fixtures import defects
from tests.pulse.fixtures.defects import committed_oracle, reference, respond

Judge = Callable[[Oracle, Query, Observed | None], Failure | None]
JUDGES: dict[str, Judge] = {
    "PL1": j.judge_shape,
    "PL2": j.judge_order,
    "PL3": j.judge_range,
    "PL4": j.judge_numbers,
}
EMPTY_RANGE = Query(
    (("s", "AAPL"), ("a", "0"), ("b", "9"), ("c", "2016"), ("d", "0"), ("e", "4"), ("f", "2016"))
)
WEEKEND = Query(
    (
        ("s", "%5EGSPC"),
        ("a", "0"),
        ("b", "9"),
        ("c", "2016"),
        ("d", "0"),
        ("e", "10"),
        ("f", "2016"),
    )
)
S_ONLY = Query((("s", "YHOO"),))


@pytest.fixture(scope="module")
def oracle() -> Oracle:
    return committed_oracle()


def _failed(oracle: Oracle, defect: str, query: Query) -> set[str]:
    observed = respond(oracle, defect)(query)
    return {pid for pid, judge in JUDGES.items() if judge(oracle, query, observed) is not None}


@pytest.mark.parametrize("query", ["demo", EMPTY_RANGE, WEEKEND, S_ONLY], ids=str)
def test_reference_passes_pl1_to_pl4(oracle: Oracle, query: Query | str) -> None:
    """Req 4.1-4.3, 4.5: the reference responder passes every daily judge, 200 or 404."""
    q = oracle.demo if query == "demo" else query
    assert isinstance(q, Query)
    observed = reference(oracle, q)
    assert {pid: judge(oracle, q, observed) for pid, judge in JUDGES.items()} == dict.fromkeys(
        JUDGES
    )


def test_empty_range_is_the_404_branch(oracle: Oracle) -> None:
    """Req 4.1: a span with no trading day is a 404 with the Error_Page and the symbol's donor."""
    observed = reference(oracle, WEEKEND)
    assert observed.status == 404 and observed.body == oracle.error_page
    assert j.header_values(observed, j.DONOR_HEADER) == [oracle.donors["^GSPC"].header_value]
    assert j.judge_shape(oracle, WEEKEND, reference(oracle, oracle.demo)) is not None


def test_no_response_fails_every_judge(oracle: Oracle) -> None:
    """Req 2.6"""
    q = oracle.demo
    for judge in (*JUDGES.values(), j.judge_unknown):
        failure = judge(oracle, q, None)
        assert failure is not None and failure.observed == "no response"
    assert j.judge_month12(oracle, None) == Failure(
        "/table.csv?" + j.MONTH12.encode(), "status 200", "no response"
    )
    for classify in (j.classify_interval, j.classify_case):
        cls = classify(oracle, q, None)
        assert isinstance(cls, Failure) and cls.observed == "no response"


def test_duplicate_donor_header_fails_pl1(oracle: Oracle) -> None:
    """Req 4.1: exactly one X-Revenant-Donor header."""
    observed = reference(oracle, oracle.demo)
    doubled = Observed(
        observed.status, [*observed.headers, ("X-Revenant-Donor", "x")], observed.body
    )
    failure = j.judge_shape(oracle, oracle.demo, doubled)
    assert failure is not None and failure.expected.startswith("one X-Revenant-Donor")


@pytest.mark.parametrize("s", [None, "", "%5Eaapl", "ZZZZ", "aapl"])
def test_unknown_symbols_get_the_404_with_donor_none(oracle: Oracle, s: str | None) -> None:
    """Req 4.6, including `s` absent and `s` empty; a Lowercase_Variant is unknown too."""
    pairs = (("g", "d"),) if s is None else (("s", s), ("g", "d"))
    q = Query(pairs)
    assert j.judge_unknown(oracle, q, reference(oracle, q)) is None
    assert j.judge_unknown(oracle, q, reference(oracle, oracle.demo)) is not None


@pytest.mark.parametrize("months", ["roll", "cap"])
def test_month12_passes_both_readings(oracle: Oracle, months: str) -> None:
    """Req 4.4"""
    observed = reference(oracle, j.MONTH12, months)  # type: ignore[arg-type]
    assert observed.status == 200
    assert j.judge_month12(oracle, observed) is None


def test_month12_rejects_rows_past_the_rollover_end(oracle: Oracle) -> None:
    """Req 4.4: S must lie inside the rollover range."""
    s_only = reference(oracle, Query((("s", "AAPL"),)))
    failure = j.judge_month12(oracle, s_only)
    assert failure is not None and failure.expected == "Row_Dates in [2015-12-01, 2016-01-08]"


def test_intervals_are_gaps_and_lowercase_variants_are_gaps(oracle: Oracle) -> None:
    """Req 6.2, 6.6: the reference gives 404 + X-Revenant-Note for g in m, v, w and 404 for case."""
    base = oracle.demo.pairs[:-2]
    for g in oracle.g_values:
        q = Query((*base, ("g", g)))
        assert j.classify_interval(oracle, q, reference(oracle, q)) == "gap"
    lower = Query((("s", "aapl"), *oracle.demo.pairs[1:]))
    assert j.classify_case(oracle, lower, reference(oracle, lower)) == "gap"
    bare = reference(oracle, Query((*base, ("g", "w"))))
    bare = Observed(404, [h for h in bare.headers if h[0] != j.NOTE_HEADER], bare.body)
    assert isinstance(j.classify_interval(oracle, Query((*base, ("g", "w"))), bare), Failure)


def test_classify_case_ok200_needs_the_original_body(oracle: Oracle) -> None:
    """Req 6.7, 6.8"""
    original = reference(oracle, oracle.demo)
    lower = Query((("s", "aapl"), *oracle.demo.pairs[1:]))
    assert j.classify_case(oracle, lower, original, original) == "ok200"
    other = reference(oracle, S_ONLY)
    assert isinstance(j.classify_case(oracle, lower, original, other), Failure)


def test_aggregate_examples() -> None:
    """Req 6.2-6.4, 6.6-6.8"""
    bad = Failure("r3", "x", "y")
    assert j.aggregate([("r1", "gap"), ("r2", "gap")]) == "gap"
    assert j.aggregate([("r1", "ok200")]) == "pass"
    assert j.aggregate([("r1", "gap"), ("r2", "ok200"), ("r3", bad)]) == bad
    mixed = j.aggregate([("r1", "ok200"), ("r2", "gap"), ("r3", "ok200")])
    assert mixed == Failure("r1", mixed.expected, "gap: r2; ok200: r1")  # type: ignore[union-attr]
    with pytest.raises(ValueError):
        j.aggregate([])


@pytest.mark.parametrize(
    ("defect", "want"),
    [
        ("none", set()),
        ("oldest_first", {"PL2"}),
        ("fixed6_prices", {"PL4"}),
        ("dropped_row", {"PL3"}),
        ("wrong_header", {"PL1"}),
    ],
)
def test_each_defect_fails_its_judge_on_the_demo(
    oracle: Oracle, defect: str, want: set[str]
) -> None:
    """Req 8.2 on the Demo_Request (AAPL 2016-01-04..08)."""
    assert _failed(oracle, defect, oracle.demo) == want


def test_one_indexed_months_fails_pl3(oracle: Oracle) -> None:
    """Req 8.2: a shifted month moves the range; order and rows stay valid."""
    failed = _failed(oracle, "one_indexed_months", oracle.demo)
    assert "PL3" in failed and not failed & {"PL2", "PL4"}
    assert defects.one_indexed_months(Query((("a", "02"), ("d", ""), ("b", "3")))) == Query(
        (("a", "1"), ("d", ""), ("b", "3"))
    )


def test_unknown_200_fails_only_pl5(oracle: Oracle) -> None:
    """Req 8.2: unknown symbols get a header-only 200; donor symbols and variants are untouched."""
    unknown = Query((("s", "ZZZZ"), ("g", "d")))
    observed = respond(oracle, "unknown_200")(unknown)
    assert observed.status == 200 and observed.body == oracle.header.encode() + b"\n"
    assert j.header_values(observed, j.DONOR_HEADER) == ["none"]
    assert j.judge_unknown(oracle, unknown, observed) is not None
    lower = Query((("s", "aapl"), ("g", "d")))
    assert respond(oracle, "unknown_200")(lower) == reference(oracle, lower)
    assert _failed(oracle, "unknown_200", oracle.demo) == set()


def test_transforms_recompute_content_length(oracle: Oracle) -> None:
    observed = respond(oracle, "fixed6_prices")(oracle.demo)
    assert j.header_values(observed, "content-length") == [str(len(observed.body))]
