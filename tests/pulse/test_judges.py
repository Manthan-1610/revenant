"""Example tests for `revenant.pulse.judges` and the `tests/pulse/fixtures/defects.py` responder.

Pure: no server and no network. The committed Oracle is read only.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date

import pytest
from hypothesis import event, given, settings
from hypothesis import strategies as st

from revenant.autopsy.body import yahoo_number
from revenant.pulse import judges as j
from revenant.pulse.oracle import Donor, Oracle
from revenant.pulse.query import Failure, Observed, Query
from revenant.pulse.strategies import daily_requests, unknown_symbols
from revenant.reanimate.record import DonorEntry
from tests.pulse.fixtures import defects
from tests.pulse.fixtures.defects import DEFECTS, committed_oracle, reference, respond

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
        ("dropped_row", set()),  # 2015-12-01 lies outside the Demo range
        ("wrong_header", {"PL1"}),
    ],
)
def test_each_defect_fails_its_judge_on_the_demo(
    oracle: Oracle, defect: str, want: set[str]
) -> None:
    """Req 8.2 on the Demo_Request (AAPL 2016-01-04..08)."""
    assert _failed(oracle, defect, oracle.demo) == want


@pytest.mark.parametrize("months", ["roll", "cap"])
def test_dropped_row_fails_the_month12_example(oracle: Oracle, months: str) -> None:
    """Req 4.4, 8.2: every accepted month-12 answer holds AAPL 2015-12-01, so dropping it fails PL3."""
    ref = reference(oracle, j.MONTH12, months)  # type: ignore[arg-type]
    observed = defects.dropped_row(oracle, j.MONTH12, ref)
    assert observed != ref
    failure = j.judge_month12(oracle, observed)
    assert failure is not None and failure.expected == "row 2015-12-01"
    assert failure.observed == "missing"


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


# --- Property 5 ----------------------------------------------------------------------------

# Req 8.2 at the judge level (PL1-PL5; PL6 is replay, tested in test_replay.py).
DEFECT_FAILS: dict[str, set[str]] = {
    "oldest_first": {"PL2"},
    "one_indexed_months": {"PL3"},
    "fixed6_prices": {"PL4"},
    "unknown_200": {"PL5"},
    "dropped_row": {"PL3"},
    "wrong_header": {"PL1"},
}
# Req 8.2: "PL1 unconstrained" for one_indexed_months (a shifted month can empty the range).
UNCONSTRAINED: dict[str, set[str]] = {"one_indexed_months": {"PL1"}}
P5_DEFECTS = tuple(sorted(d for d in DEFECTS if d != "none"))

# Distinct after lower(); AAPL lets `dropped_row` (AAPL 2015-12-01) hit fixture donors too.
P5_SYMBOLS = ("AAPL", "^GSPC", "msft", "Brk.B", "7203.T")
# Every AAPL fixture donor holds the row `dropped_row` drops (DROPPED_PREFIX, a Tuesday).
DROPPED_DATE = date(2015, 12, 1)
p5_days = st.dates(min_value=date(2015, 10, 1), max_value=date(2016, 3, 31)).filter(
    lambda d: d.weekday() < 5
)
prices = st.decimals(
    min_value=0, max_value=1000, places=6, allow_nan=False, allow_infinity=False
).map(yahoo_number)
volumes = st.one_of(st.just("000"), st.integers(1, 10**9).map(str))


@st.composite
def p5_donor(draw: st.DrawFn, symbol: str) -> Donor:
    """A donor with newest-first trading dates, Yahoo_Number prices and `000` or positive volumes."""
    days = draw(st.sets(p5_days, min_size=1, max_size=15))
    if symbol == "AAPL":
        days.add(DROPPED_DATE)
    dates = sorted(days, reverse=True)
    lines = []
    for d in dates:
        o, h, lo, c, adj = (draw(prices) for _ in range(5))
        lines.append(f"{d.isoformat()},{o},{h},{lo},{c},{draw(volumes)},{adj}".encode())
    entry = DonorEntry(
        symbol=symbol,
        file="TEST.csv",
        source_url="http://ichart.yahoo.com/table.csv?s=TEST",
        host="ichart.yahoo.com",
        served_timestamp="20161013060742",
        sha256="0" * 64,
        rows=len(dates),
        first_date=dates[-1].isoformat(),
        last_date=dates[0].isoformat(),
    )
    header_value = f"wayback:{entry.host}/{entry.served_timestamp}"
    return Donor(entry, header_value, tuple(lines), tuple(dates))


@st.composite
def p5_fixture_oracles(draw: st.DrawFn) -> Oracle:
    """The committed Oracle with fixture donors and either Month_Offset (0 or 1)."""
    # AAPL is always a donor, so `dropped_row` changes a fair share of responses.
    others = draw(st.lists(st.sampled_from(P5_SYMBOLS[1:]), max_size=2, unique=True))
    donors = {s: draw(p5_donor(s)) for s in sorted(("AAPL", *others))}
    offset = draw(st.sampled_from((0, 1)))
    return replace(committed_oracle(), donors=donors, month_offset=offset)


# Fixture donors only: the committed donors (5,163 to 16,755 rows) make one full-range example
# cost ~250 ms across 28 judge calls; the committed Oracle is covered by the examples above.
p5_oracles = p5_fixture_oracles()


def _p5_failed(oracle: Oracle, query: Query, observed: Observed | None) -> set[str]:
    return {pid for pid, judge in JUDGES.items() if judge(oracle, query, observed) is not None}


# Feature: pulse, Property 5 (P5): Each judge catches its defect and only its defect
@settings(max_examples=100)
@given(p5_oracles, st.data())
def test_p5_daily_judges_catch_only_their_defect(oracle: Oracle, data: st.DataObject) -> None:
    """**Validates: Requirements 2.6, 4.1, 4.2, 4.3, 4.5, 8.2**"""
    query = data.draw(daily_requests(oracle))
    ref = reference(oracle, query)
    assert _p5_failed(oracle, query, ref) == set()
    for judge in JUDGES.values():
        failure = judge(oracle, query, None)
        assert failure is not None and failure.observed == j.NO_RESPONSE
    for defect in P5_DEFECTS:
        observed = respond(oracle, defect)(query)
        failed = _p5_failed(oracle, query, observed) - UNCONSTRAINED.get(defect, set())
        event(f"{defect}: {'unchanged' if observed == ref else 'changed'}")
        if observed == ref:
            assert failed == set(), defect
            continue
        want = DEFECT_FAILS[defect] & JUDGES.keys()
        if defect == "one_indexed_months" and observed.status != 200:
            # The shifted range holds no Donor_Date: a 404 that PL3 skips (it judges 200s
            # only) and only the unconstrained PL1 sees.
            assert ref.status == 200
            want = set()
        assert failed == want, (defect, query.encode())


# Feature: pulse, Property 5 (P5): Each judge catches its defect and only its defect
@settings(max_examples=100)
@given(p5_oracles, st.data())
def test_p5_unknown_judge_catches_only_its_defect(oracle: Oracle, data: st.DataObject) -> None:
    """**Validates: Requirements 2.6, 4.6, 8.2**"""
    s = data.draw(unknown_symbols(oracle))
    daily = data.draw(daily_requests(oracle))
    rest = tuple(p for p in daily.pairs if p[0] not in ("s", "g"))
    query = Query((("s", s), *rest, ("g", "d")))
    ref = reference(oracle, query)
    assert j.judge_unknown(oracle, query, ref) is None
    failure = j.judge_unknown(oracle, query, None)
    assert failure is not None and failure.observed == j.NO_RESPONSE
    for defect in P5_DEFECTS:
        observed = respond(oracle, defect)(query)
        caught = j.judge_unknown(oracle, query, observed) is not None
        if observed == ref:
            assert not caught, defect
        else:
            assert caught == ("PL5" in DEFECT_FAILS[defect]), defect
        # unknown_200 always changes the 404 into a header-only 200.
        assert (observed != ref) == (defect == "unknown_200"), defect


# --- Property 8 ----------------------------------------------------------------------------

p8_failures = st.builds(Failure, st.text(max_size=20), st.text(max_size=20), st.text(max_size=20))
p8_classes: st.SearchStrategy[j.Class] = st.one_of(st.just("gap"), st.just("ok200"), p8_failures)


@st.composite
def p8_sequences(draw: st.DrawFn) -> list[tuple[str, j.Class]]:
    """Non-empty `(request, class)` pairs in send order; requests are unique, as each is sent once."""
    classes = draw(
        st.one_of(
            st.lists(st.just("gap"), min_size=1, max_size=8),
            st.lists(st.just("ok200"), min_size=1, max_size=8),
            st.lists(st.sampled_from(("gap", "ok200")), min_size=1, max_size=8),
            st.lists(p8_classes, min_size=1, max_size=8),
        )
    )
    return [(f"/table.csv?s=R{i}", cls) for i, cls in enumerate(classes)]


# Feature: pulse, Property 8 (P8): Gap aggregation
@settings(max_examples=100)
@given(p8_sequences())
def test_p8_gap_aggregation(pairs: list[tuple[str, j.Class]]) -> None:
    """**Validates: Requirements 6.2, 6.3, 6.4, 6.6, 6.7, 6.8**"""
    result = j.aggregate(pairs)
    failures = [cls for _, cls in pairs if isinstance(cls, Failure)]
    kinds = {cls for _, cls in pairs if not isinstance(cls, Failure)}
    event("failure" if failures else "+".join(sorted(kinds)))
    assert (result == "gap") == (not failures and kinds == {"gap"})
    assert (result == "pass") == (not failures and kinds == {"ok200"})
    if failures:
        assert result is failures[0]
    elif kinds == {"gap", "ok200"}:
        first_gap = next(r for r, c in pairs if c == "gap")
        first_ok = next(r for r, c in pairs if c == "ok200")
        assert isinstance(result, Failure)
        assert result.request == pairs[0][0]
        assert result.observed == f"gap: {first_gap}; ok200: {first_ok}"
