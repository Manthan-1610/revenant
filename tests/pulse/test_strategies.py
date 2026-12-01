"""Strategy tests: generated requests are valid and stay in their class (P2)."""

from __future__ import annotations

import calendar
from dataclasses import replace
from datetime import date
from urllib.parse import unquote

from hypothesis import given, settings
from hypothesis import strategies as st

from revenant.pulse.oracle import (
    DAILY,
    Donor,
    Oracle,
    is_lowercase_variant,
    resolved_range,
)
from revenant.pulse.query import Query
from revenant.pulse.strategies import (
    case_variants,
    daily_requests,
    nonempty_requests,
    unknown_symbols,
)
from revenant.reanimate.record import DonorEntry
from tests.pulse.fixtures.defects import committed_oracle

# Distinct after lower(), so no fixture donor is a Lowercase_Variant of another.
SYMBOLS = ("AAPL", "^GSPC", "msft", "Brk.B", "^N225", "7203.T", "^AEX")
trading_days = st.dates(min_value=date(2000, 1, 1), max_value=date(2020, 12, 31)).filter(
    lambda d: d.weekday() < 5
)


def _donor(symbol: str, dates: list[date]) -> Donor:
    entry = DonorEntry(
        symbol=symbol,
        file="TEST.csv",
        source_url="http://ichart.yahoo.com/table.csv?s=TEST",
        host="ichart.yahoo.com",
        served_timestamp="20161013060742",
        sha256="0" * 64,
        rows=len(dates),
        first_date=min(dates).isoformat(),
        last_date=max(dates).isoformat(),
    )
    lines = tuple(f"{d.isoformat()},1.00,1.00,1.00,1.00,000,1.00".encode() for d in dates)
    return Donor(entry, f"wayback:{entry.host}/{entry.served_timestamp}", lines, tuple(dates))


@st.composite
def fixture_oracles(draw: st.DrawFn) -> Oracle:
    """The committed Oracle with random donors and either Month_Offset (0 or 1)."""
    symbols = draw(st.lists(st.sampled_from(SYMBOLS), min_size=1, max_size=4, unique=True))
    donors = {}
    for symbol in sorted(symbols):
        dates = sorted(draw(st.sets(trading_days, min_size=1, max_size=20)), reverse=True)
        donors[symbol] = _donor(symbol, dates)
    offset = draw(st.sampled_from((0, 1)))
    return replace(committed_oracle(), donors=donors, month_offset=offset)


oracles = st.one_of(st.builds(committed_oracle), fixture_oracles())


def _int(value: str | None) -> int | None:
    return int(value) if value else None


def _assert_valid_dates(query: Query, offset: int) -> None:
    """Present months plus the Month_Offset lie in 1..12; present days exist in their month."""
    for m_name, d_name, y_name in (("a", "b", "c"), ("d", "e", "f")):
        month, day, year = (_int(query.get(n)) for n in (m_name, d_name, y_name))
        if month is not None:
            assert 1 <= month + offset <= 12, query.encode()
        if day is not None:
            last = 31
            if month is not None and year is not None:
                last = calendar.monthrange(year, month + offset)[1]
            assert 1 <= day <= last, query.encode()


def _donor_of(oracle: Oracle, s: str) -> Donor:
    """The donor whose symbol equals `s` up to letter case."""
    return next(d for sym, d in sorted(oracle.donors.items()) if sym.lower() == s.lower())


def _g_values(oracle: Oracle) -> st.SearchStrategy[tuple[str, ...]]:
    return st.sampled_from(((DAILY,), oracle.g_values or (DAILY,)))


# Feature: pulse, Property 2 (P2): Generated requests are valid and stay in their class
@settings(max_examples=100)
@given(oracles, st.data())
def test_daily_requests_are_valid_and_name_a_donor(oracle: Oracle, data: st.DataObject) -> None:
    """**Validates: Requirements 3.7**"""
    query = data.draw(daily_requests(oracle))
    _assert_valid_dates(query, oracle.month_offset)
    assert query.get("s") in oracle.donors
    assert query.get("g") in (DAILY, "", None)


# Feature: pulse, Property 2 (P2): Generated requests are valid and stay in their class
@settings(max_examples=100)
@given(oracles, st.data(), st.booleans())
def test_nonempty_requests_hold_a_donor_date(
    oracle: Oracle, data: st.DataObject, lowercase: bool
) -> None:
    """**Validates: Requirements 3.7, 6.1, 6.5**"""
    g_values = data.draw(_g_values(oracle))
    symbols = case_variants(oracle) if lowercase else None
    query = data.draw(nonempty_requests(oracle, g_values, symbols))
    _assert_valid_dates(query, oracle.month_offset)
    s = query.get("s")
    assert s is not None
    donor = _donor_of(oracle, s)
    if lowercase:
        assert s not in oracle.donors and is_lowercase_variant(oracle, s)
    else:
        assert s in oracle.donors
    assert query.get("g") in g_values
    start, end = resolved_range(donor, query, oracle.month_offset)
    assert any(start <= d <= end for d in donor.dates), query.encode()


# Feature: pulse, Property 2 (P2): Generated requests are valid and stay in their class
@settings(max_examples=100)
@given(oracles, st.data())
def test_unknown_symbols_name_no_donor(oracle: Oracle, data: st.DataObject) -> None:
    """**Validates: Requirements 4.6**"""
    wire = data.draw(unknown_symbols(oracle))
    raw = unquote(wire)
    for spelling in (raw, unquote(raw)):
        assert spelling not in oracle.donors, wire
        assert not is_lowercase_variant(oracle, spelling), wire


# Feature: pulse, Property 2 (P2): Generated requests are valid and stay in their class
@settings(max_examples=100)
@given(oracles, st.data())
def test_case_variants_differ_only_in_case(oracle: Oracle, data: st.DataObject) -> None:
    """**Validates: Requirements 6.5**"""
    symbol, variant = data.draw(case_variants(oracle))
    assert symbol in oracle.donors
    assert variant != symbol
    assert variant.lower() == symbol.lower()
