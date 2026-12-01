"""Hypothesis strategies for PL1-PL5, PL7 and PL8, built from the Oracle only.

Every value is derived from the Oracle's donors and Month_Offset, never from server code.
Donor symbols are drawn from `sorted(...)` collections only, so no draw depends on set or
dict iteration order (design D1).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Literal
from urllib.parse import quote, unquote

from hypothesis import strategies as st
from hypothesis.strategies import SearchStrategy

from revenant.pulse.oracle import DAILY, Donor, Oracle, is_lowercase_variant
from revenant.pulse.query import Query

Mode = Literal["value", "empty", "absent"]
Triple = tuple[Mode, Mode, Mode]
Pairs = tuple[tuple[str, str], ...]

START = ("a", "b", "c")
END = ("d", "e", "f")
NEAR_DAYS = 400  # dates_near: how far outside the donor's coverage a free date may fall
SPAN_DAYS = 60  # nonempty_requests: the most days the range extends on each side of d0

# Weighted start/end triple categories (design): full 6, one part empty 1, one part absent 1,
# all three absent 1. `full` comes first, so Hypothesis shrinks toward a full triple.
_CATEGORIES = ("full",) * 6 + ("one_empty", "one_absent", "all_absent")


@st.composite
def triple_modes(draw: st.DrawFn) -> Triple:
    """The mode of each part of one date triple, with the design's weights."""
    category = draw(st.sampled_from(_CATEGORIES))
    if category == "full":
        return ("value", "value", "value")
    if category == "all_absent":
        return ("absent", "absent", "absent")
    hole: Mode = "empty" if category == "one_empty" else "absent"
    i = draw(st.integers(0, 2))
    modes: list[Mode] = ["value", "value", "value"]
    modes[i] = hole
    return (modes[0], modes[1], modes[2])


@st.composite
def date_triple(
    draw: st.DrawFn, d: date, offset: int, names: tuple[str, str, str], modes: Triple
) -> Pairs:
    """Month, day, year pairs for `d` under the Month_Offset (Req 3.7).

    The month is `d.month - offset`, so it plus the offset lies in 1..12; the day comes from
    a real date, so it exists in its month and year. Month and day are optionally zero-padded
    to 2 digits, as in the archived `a=02`. Each part is a value, empty, or absent per `modes`.
    """
    pad = draw(st.booleans())
    month, day = d.month - offset, d.day
    values = (
        f"{month:02d}" if pad else str(month),
        f"{day:02d}" if pad else str(day),
        str(d.year),
    )
    pairs: list[tuple[str, str]] = []
    for name, value, mode in zip(names, values, modes, strict=True):
        if mode == "value":
            pairs.append((name, value))
        elif mode == "empty":
            pairs.append((name, ""))
    return tuple(pairs)


def dates_near(donor: Donor) -> SearchStrategy[date]:
    """A Donor_Date, or any date within NEAR_DAYS of the donor's coverage."""
    margin = timedelta(days=NEAR_DAYS)
    return st.one_of(
        st.sampled_from(donor.dates),
        st.dates(min_value=donor.oldest - margin, max_value=donor.newest + margin),
    )


def _spelled(symbol: str) -> SearchStrategy[str]:
    """`symbol` raw (`^GSPC`) or percent-encoded (`%5EGSPC`)."""
    return st.sampled_from((symbol, quote(symbol, safe="")))


def _tail(draw: st.DrawFn, g_values: SearchStrategy[str | None]) -> Pairs:
    """The `g` pair (absent when None) and an optional `ignore=.csv`."""
    g = draw(g_values)
    pairs: list[tuple[str, str]] = [] if g is None else [("g", g)]
    if draw(st.booleans()):
        pairs.append(("ignore", ".csv"))
    return tuple(pairs)


@st.composite
def daily_requests(draw: st.DrawFn, oracle: Oracle) -> Query:
    """A Daily_Request for a Donor_Symbol (PL1-PL4).

    Start and end are drawn independently, so starts after ends, spans with no trading day
    and spans outside the donor arise naturally and exercise the PL1 404 branch.
    """
    symbol = draw(st.sampled_from(sorted(oracle.donors)))
    donor = oracle.donors[symbol]
    off = oracle.month_offset
    start = draw(date_triple(draw(dates_near(donor)), off, START, draw(triple_modes())))
    end = draw(date_triple(draw(dates_near(donor)), off, END, draw(triple_modes())))
    tail = _tail(draw, st.sampled_from((DAILY, "", None)))
    return Query((("s", draw(_spelled(symbol))), *start, *end, *tail))


def donor_symbols(oracle: Oracle) -> SearchStrategy[tuple[str, str]]:
    """`(Donor_Symbol, text to send)` with the text equal to the symbol."""
    return st.sampled_from(sorted(oracle.donors)).map(lambda s: (s, s))


@st.composite
def nonempty_requests(
    draw: st.DrawFn,
    oracle: Oracle,
    g_values: tuple[str, ...],
    symbols: SearchStrategy[tuple[str, str]] | None = None,
) -> Query:
    """A request whose Resolved_Range holds the Donor_Date `d0` (PL7, PL8).

    `symbols` yields `(Donor_Symbol, text to send)`; the default sends the Donor_Symbol
    itself, and PL8 passes `case_variants(oracle)`. The text is sent raw or percent-encoded.
    The start is `d0 - k` and the end `d0 + j`, with `k` and `j` in 0..SPAN_DAYS days.
    """
    symbol, text = draw(symbols if symbols is not None else donor_symbols(oracle))
    donor = oracle.donors[symbol]
    d0 = draw(st.sampled_from(donor.dates))
    k = draw(st.integers(0, SPAN_DAYS))
    j = draw(st.integers(0, SPAN_DAYS))
    full: Triple = ("value", "value", "value")
    off = oracle.month_offset
    start = draw(date_triple(d0 - timedelta(days=k), off, START, full))
    end = draw(date_triple(d0 + timedelta(days=j), off, END, full))
    tail = _tail(draw, st.sampled_from(tuple(sorted(g_values))))
    return Query((("s", draw(_spelled(text))), *start, *end, *tail))


def _known(oracle: Oracle, s: str) -> bool:
    return s in oracle.donors or is_lowercase_variant(oracle, s)


def unknown_symbols(oracle: Oracle) -> SearchStrategy[str]:
    """Symbols of 1 to 16 characters for PL5, in their wire spelling `quote(x, safe="")`.

    `x` is rejected when it, or its percent-decoding, is a Donor_Symbol or a Lowercase_Variant
    (Req 4.6), so neither the raw text nor any decoding of the sent value names a donor.
    """
    text = st.text(st.characters(codec="utf-8"), min_size=1, max_size=16)
    unknown = text.filter(lambda x: not (_known(oracle, x) or _known(oracle, unquote(x))))
    return unknown.map(lambda x: quote(x, safe=""))


def _cased(c: str) -> bool:
    """True for a letter whose case can be swapped (`^` and digits are not)."""
    return c.swapcase() != c and c.swapcase().swapcase() == c


@st.composite
def case_variants(draw: st.DrawFn, oracle: Oracle) -> tuple[str, str]:
    """`(Donor_Symbol, Lowercase_Variant)` for PL8 (Req 6.5).

    A `booleans()` mask over the symbol's letters swaps the case of the chosen letters; the
    unchanged spelling is rejected, so the variant differs from the symbol only in case.
    """
    lettered = sorted(s for s in oracle.donors if any(_cased(c) for c in s))
    symbol = draw(st.sampled_from(lettered))
    letters = [i for i, c in enumerate(symbol) if _cased(c)]
    mask = draw(st.lists(st.booleans(), min_size=len(letters), max_size=len(letters)))
    if not any(mask):
        # Hypothesis shrinks the mask toward all False; flip the first letter instead of
        # rejecting, so the shrunk variant is the smallest change (one letter).
        mask[0] = True
    chars = list(symbol)
    for i, flip in zip(letters, mask, strict=True):
        if flip:
            chars[i] = chars[i].swapcase()
    return symbol, "".join(chars)
