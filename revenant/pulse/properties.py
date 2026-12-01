"""PL1 to PL8: one PropertySpec per row of the design's Property table (Req 4 to 6).

PL1-PL5, PL7 and PL8 run through `engine.run_property`; their explicit examples run after the
Hypothesis run as plain calls of the same judge (design D3), so a generated failure keeps its
shrunk counterexample (Req 4.7). PL6 is `replay.run_pl6`. `examples_run` is the number of body
calls Hypothesis made plus the explicit examples sent.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from urllib.parse import quote

from hypothesis import strategies as st
from hypothesis.strategies import SearchStrategy

from revenant.pulse import judges, strategies
from revenant.pulse.engine import EngineOutcome, run_property
from revenant.pulse.errors import PropertyFailure
from revenant.pulse.oracle import DAILY, Oracle
from revenant.pulse.query import Failure, Observed, Query, path_query
from revenant.pulse.record import PropertyResult, Status, property_result
from revenant.pulse.replay import PL6_CITES, PL6_ID, PL6_TITLE, classify, run_pl6
from revenant.pulse.target import PulseContext

Judge = Callable[[Oracle, Query, Observed | None], Failure | None]
RANGE_NAMES = frozenset("abcdef")
PL8_G = ("", DAILY)  # PL8 sends Daily_Requests: `g` empty or `d`


@dataclass(frozen=True)
class PropertySpec:
    """One row of the Property table: id, title and cites go into the record verbatim."""

    id: str
    title: str
    cites: tuple[str, ...]
    run: Callable[[PulseContext], PropertyResult]


def _cites(text: str) -> tuple[str, ...]:
    return tuple(text.split("; "))


# --- query helpers ---------------------------------------------------------------------


def _with(query: Query, name: str, value: str | None) -> Query:
    """`query` with `name` set to `value` in place (appended when absent), or dropped for None."""
    pairs = [(n, v) for n, v in query.pairs if n != name or value is not None]
    if value is not None:
        if any(n == name for n, _ in pairs):
            pairs = [(n, value if n == name else v) for n, v in pairs]
        else:
            pairs.append((name, value))
    return Query(tuple(pairs))


def _point_query(oracle: Oracle, symbol: str, g: str) -> Query:
    """A full range of one day, the symbol's newest Donor_Date, so it holds a Donor_Date."""
    d = oracle.donors[symbol].newest
    month = str(d.month - oracle.month_offset)
    return Query(
        (
            ("s", symbol),
            ("a", month),
            ("b", str(d.day)),
            ("c", str(d.year)),
            ("d", month),
            ("e", str(d.day)),
            ("f", str(d.year)),
            ("g", g),
            ("ignore", ".csv"),
        )
    )


def _original_case(oracle: Oracle, query: Query) -> Query:
    """The same request with the Donor_Symbol's case, spelled like the sent `s` (raw or encoded)."""
    sent = next(v for n, v in query.pairs if n == "s")
    variant = query.get("s") or ""
    symbol = next(sym for sym in sorted(oracle.donors) if sym.lower() == variant.lower())
    return _with(query, "s", symbol if sent == variant else quote(symbol, safe=""))


@st.composite
def _unknown_requests(draw: st.DrawFn, oracle: Oracle) -> Query:
    """PL5 (Req 4.6): an unknown percent-encoded `s`, `g=d` and a generated range."""
    base = draw(strategies.daily_requests(oracle))
    s = draw(strategies.unknown_symbols(oracle))
    rng = tuple(p for p in base.pairs if p[0] in RANGE_NAMES)
    ignore = tuple(p for p in base.pairs if p[0] == "ignore")
    return Query((("s", s), *rng, ("g", DAILY), *ignore))


# --- runners ---------------------------------------------------------------------------


def _status(outcome: EngineOutcome, explicit: Sequence[Failure | None]) -> Failure | None:
    """Req 4.7: the shrunk counterexample, else the first failed explicit example."""
    if outcome.failure is not None:
        return outcome.failure
    return next((f for f in explicit if f is not None), None)


def _judged(
    spec: tuple[str, str, str],
    judge: Judge,
    strategy: Callable[[Oracle], SearchStrategy[Query]],
    explicit: Callable[[PulseContext], list[Failure | None]] | None = None,
) -> PropertySpec:
    """PL1-PL5: one judge over a strategy, then the explicit examples."""
    prop_id, title, cites = spec

    def run(ctx: PulseContext) -> PropertyResult:
        start = ctx.clock()
        oracle = ctx.oracle

        def body(query: Query) -> None:
            observed = ctx.target.get(path_query(oracle, query), prop_id)
            failure = judge(oracle, query, observed)
            if failure is not None:
                raise PropertyFailure(failure)

        outcome = run_property(prop_id, strategy(oracle), body, ctx.config)
        results = explicit(ctx) if explicit is not None else []
        failure = _status(outcome, results)
        status: Status = "pass" if failure is None else "fail"
        return property_result(
            prop_id,
            title,
            _cites(cites),
            status,
            outcome.calls + len(results),
            ctx.elapsed_ms(start),
            failure,
        )

    return PropertySpec(prop_id, title, _cites(cites), run)


def _month12(ctx: PulseContext) -> list[Failure | None]:
    """Req 4.4: the PL3 month-12 example."""
    observed = ctx.target.get(path_query(ctx.oracle, judges.MONTH12), "PL3")
    return [judges.judge_month12(ctx.oracle, observed)]


def _no_symbol(ctx: PulseContext) -> list[Failure | None]:
    """Req 4.6: the PL5 examples `s` absent and `s` empty, over the Demo range with `g=d`."""
    base = _with(ctx.oracle.demo, "g", DAILY)
    results: list[Failure | None] = []
    for s in (None, ""):
        query = _with(base, "s", s)
        observed = ctx.target.get(path_query(ctx.oracle, query), "PL5")
        results.append(judges.judge_unknown(ctx.oracle, query, observed))
    return results


def _gap_result(spec: tuple[str, str, str], start: float, ctx: PulseContext) -> PropertyResult:
    prop_id, title, cites = spec
    return property_result(prop_id, title, _cites(cites), "gap", 0, ctx.elapsed_ms(start))


def _classified(
    spec: tuple[str, str, str],
    strategy: Callable[[Oracle], SearchStrategy[Query] | None],
    classify_one: Callable[[PulseContext, Query], judges.Class],
    explicit: Callable[[Oracle], list[Query]],
) -> PropertySpec:
    """PL7, PL8: classify each response; raise only for a per-response failure; `aggregate`
    the classes of the Hypothesis run and the explicit examples (Req 6.2-6.4, 6.6-6.8)."""
    prop_id, title, cites = spec

    def run(ctx: PulseContext) -> PropertyResult:
        start = ctx.clock()
        gen = strategy(ctx.oracle)
        if gen is None:  # nothing to send: no `g` other than `d`, or no cased Donor_Symbol
            return _gap_result(spec, start, ctx)
        classes: list[tuple[str, judges.Class]] = []

        def body(query: Query) -> None:
            cls = classify_one(ctx, query)
            classes.append((path_query(ctx.oracle, query), cls))
            if isinstance(cls, Failure):
                raise PropertyFailure(cls)

        outcome = run_property(prop_id, gen, body, ctx.config)
        queries = explicit(ctx.oracle)
        for query in queries:
            classes.append((path_query(ctx.oracle, query), classify_one(ctx, query)))
        examples_run = outcome.calls + len(queries)
        verdict = outcome.failure or judges.aggregate(classes)
        if isinstance(verdict, Failure):
            return property_result(
                prop_id, title, _cites(cites), "fail", examples_run, ctx.elapsed_ms(start), verdict
            )
        return property_result(
            prop_id, title, _cites(cites), verdict, examples_run, ctx.elapsed_ms(start)
        )

    return PropertySpec(prop_id, title, _cites(cites), run)


def _interval_strategy(oracle: Oracle) -> SearchStrategy[Query] | None:
    if not oracle.g_values:
        return None
    return strategies.nonempty_requests(oracle, oracle.g_values)


def _interval_one(ctx: PulseContext, query: Query) -> judges.Class:
    observed = ctx.target.get(path_query(ctx.oracle, query), "PL7")
    return judges.classify_interval(ctx.oracle, query, observed)


def _interval_examples(oracle: Oracle) -> list[Query]:
    """Req 6.1: one request per `g` other than `d`, for the Demo_Request symbol."""
    symbol = oracle.demo.get("s") or min(oracle.donors)
    return [_point_query(oracle, symbol, g) for g in oracle.g_values]


def _lowercase_symbols(oracle: Oracle) -> list[str]:
    """Donor_Symbols whose all-lowercase spelling is a Lowercase_Variant."""
    return [sym for sym in sorted(oracle.donors) if sym.lower() != sym]


def _case_strategy(oracle: Oracle) -> SearchStrategy[Query] | None:
    if not _lowercase_symbols(oracle):
        return None
    return strategies.nonempty_requests(oracle, PL8_G, strategies.case_variants(oracle))


def _case_one(ctx: PulseContext, query: Query) -> judges.Class:
    """Send the variant; on a 200 also send the original-case request (Req 6.7)."""
    observed = ctx.target.get(path_query(ctx.oracle, query), "PL8")
    original = None
    if observed is not None and observed.status == 200:
        original = ctx.target.get(path_query(ctx.oracle, _original_case(ctx.oracle, query)), "PL8")
    return judges.classify_case(ctx.oracle, query, observed, original)


def _case_examples(oracle: Oracle) -> list[Query]:
    """One all-lowercase request per Donor_Symbol with a cased letter."""
    return [
        _with(_point_query(oracle, sym, DAILY), "s", sym.lower())
        for sym in _lowercase_symbols(oracle)
    ]


def _pl6(ctx: PulseContext) -> PropertyResult:
    return run_pl6(ctx, classify(ctx.oracle, ctx.index, ctx.evidence_root))


PL1 = ("PL1", "Shape", "Gen 4.1, 4.2, 6.1, 7.1; Reanimate 5.1, 5.4, 5.6")
PL2 = ("PL2", "Order", "Gen 4.7")
PL3 = ("PL3", "Range and completeness", "Gen 2.1–2.6, 3.1, 3.2, 5.1, 5.2; F21; Reanimate 5.3")
PL4 = ("PL4", "Numbers and rows", "Gen 4.2; F23, F24; Reanimate 5.1")
PL5 = ("PL5", "Unknown symbol", "Gen 6.1, 7.1; Reanimate 5.4, 5.6")
PL7 = ("PL7", "Intervals", "Gen 2.7, 4.3, 4.5, 4.6; Reanimate 5.5")
PL8 = ("PL8", "Symbol case", "Gen 2.11")

SPECS: tuple[PropertySpec, ...] = (
    _judged(PL1, judges.judge_shape, strategies.daily_requests),
    _judged(PL2, judges.judge_order, strategies.daily_requests),
    _judged(PL3, judges.judge_range, strategies.daily_requests, _month12),
    _judged(PL4, judges.judge_numbers, strategies.daily_requests),
    _judged(PL5, judges.judge_unknown, _unknown_requests, _no_symbol),
    PropertySpec(PL6_ID, PL6_TITLE, PL6_CITES, _pl6),
    _classified(PL7, _interval_strategy, _interval_one, _interval_examples),
    _classified(PL8, _case_strategy, _case_one, _case_examples),
)
