"""Reference responder and Mutant_Server defect transforms (design, Mutant_Servers table).

`reference(oracle, query)` answers like the committed revenant, computed from the Oracle only:
404 with the Error_Page and `X-Revenant-Donor` (the symbol's Donor_Header_Value, or `none`)
for an unknown symbol or an empty range; 404 with a non-empty `X-Revenant-Note` for a `g`
other than `d` or empty; Lowercase_Variants are unknown symbols. Months past 11 roll over into
the next year (the committed reading of Req 4.4), or are capped at December with
`months="cap"`.

Each defect is one pure transform. `one_indexed_months` rewrites the request; every other
defect rewrites the response, and only where it changes something. `respond(oracle, defect)`
combines a defect with the reference responder; `mutant.py` (task 7.1) applies the same
transforms around the committed server.
"""

from __future__ import annotations

import calendar
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import cache
from pathlib import Path
from typing import Literal

from revenant.autopsy.contract import load_contract
from revenant.exhume.models import load_tombstone
from revenant.pulse.judges import DONOR_HEADER, NO_DONOR, NOTE_HEADER, PRICE_FIELDS, split_body
from revenant.pulse.oracle import (
    DAILY,
    Donor,
    Oracle,
    build_oracle,
    donor_for,
    expected_rows,
    is_lowercase_variant,
)
from revenant.pulse.query import Observed, Query
from revenant.reanimate.record import DonorIndex

CHARSET = "; charset=utf-8"
DROPPED_SYMBOL = "AAPL"
# Every accepted answer to the PL3 month-12 example (Req 4.4) contains 2015-12-01, so PL3
# catches this mutant through that explicit example under any seed.
DROPPED_PREFIX = b"2015-12-01,"
WRONG_HEADER = b"Date,Open,High,Low,Close,Volume,Adj. Close*"

REPO = Path(__file__).resolve().parents[3]
SLUG = "yahoo-finance-ichart"
CRYPT = REPO / "crypt" / SLUG

Responder = Callable[[Query], Observed]
RequestTransform = Callable[[Query], Query]
ResponseTransform = Callable[[Oracle, Query, Observed], Observed]


# --- reference responder -----------------------------------------------------------------


@cache
def committed_oracle() -> Oracle:
    """The Oracle of the committed `yahoo-finance-ichart` inputs (read only)."""
    index = DonorIndex.model_validate_json((CRYPT / "donor" / "index.json").read_bytes())
    return build_oracle(
        load_contract(CRYPT / "contract.json"),
        load_tombstone(SLUG, REPO / "tombstones"),
        index,
        {sym: (CRYPT / "donor" / e.file).read_bytes() for sym, e in sorted(index.entries.items())},
        (CRYPT / "error-404.html").read_bytes(),
    )


def _int(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


def _resolve(
    query: Query, names: tuple[str, str, str], offset: int, months: Literal["roll", "cap"]
) -> date | None:
    """One end of the range as the revenant reads it: month past 12 rolls over (or caps),
    the day is clamped into its month; a missing or non-integer part gives None."""
    month, day, year = (_int(query.get(n)) for n in names)
    if month is None or day is None or year is None:
        return None
    m0 = month + offset - 1
    if months == "cap":
        m0 = min(max(m0, 0), 11)
    year += m0 // 12
    m0 %= 12
    if not 1 <= year <= 9999:
        return None
    last = calendar.monthrange(year, m0 + 1)[1]
    return date(year, m0 + 1, max(1, min(day, last)))


def _response(status: int, media: str, body: bytes, headers: list[tuple[str, str]]) -> Observed:
    return Observed(
        status=status,
        headers=[
            ("content-length", str(len(body))),
            ("content-type", media + CHARSET),
            *headers,
        ],
        body=body,
    )


def _not_found(oracle: Oracle, donor: Donor | None, note: str | None = None) -> Observed:
    headers = [(DONOR_HEADER, donor.header_value if donor is not None else NO_DONOR)]
    if note is not None:
        headers.append((NOTE_HEADER, note))
    return _response(404, min(oracle.error_media), oracle.error_page, headers)


def csv_body(oracle: Oracle, rows: list[bytes]) -> bytes:
    return oracle.header.encode() + b"\n" + b"".join(row + b"\n" for row in rows)


def reference(oracle: Oracle, query: Query, months: Literal["roll", "cap"] = "roll") -> Observed:
    """The committed revenant's answer to `query`, computed from the Oracle."""
    donor = donor_for(oracle, query.get("s") or "")
    g = query.get("g") or ""
    if g not in ("", DAILY):
        return _not_found(oracle, donor, f"interval {g} is not reanimated yet")
    if donor is None:
        return _not_found(oracle, None)
    start = _resolve(query, ("a", "b", "c"), oracle.month_offset, months) or donor.oldest
    end = _resolve(query, ("d", "e", "f"), oracle.month_offset, months) or donor.newest
    rows = expected_rows(donor, (start, end))
    if not rows:
        return _not_found(oracle, donor)
    headers = [(DONOR_HEADER, donor.header_value)]
    return _response(200, min(oracle.ok_media), csv_body(oracle, rows), headers)


# --- transforms ----------------------------------------------------------------------------


def with_body(observed: Observed, body: bytes, status: int | None = None) -> Observed:
    """`observed` with a new body (and status), `content-length` recomputed, other headers kept."""
    headers = [
        (n, str(len(body)) if n.lower() == "content-length" else v) for n, v in observed.headers
    ]
    return replace(
        observed, status=observed.status if status is None else status, headers=headers, body=body
    )


def _rows_body(first: bytes, rows: list[bytes]) -> bytes:
    return first + b"\n" + b"".join(row + b"\n" for row in rows)


def _csv_200(observed: Observed) -> bool:
    return observed.status == 200


def oldest_first(oracle: Oracle, query: Query, observed: Observed) -> Observed:
    """200: the Data_Rows reversed."""
    if not _csv_200(observed):
        return observed
    first, rows = split_body(observed.body)
    return with_body(observed, _rows_body(first, rows[::-1]))


def one_indexed_months(query: Query) -> Query:
    """Request: present, `int()`-able `a` and `d` become `int(v) - 1` (a 1-indexed reading)."""
    pairs = []
    for name, value in query.pairs:
        number = _int(value) if name in ("a", "d") else None
        pairs.append((name, str(number - 1)) if number is not None else (name, value))
    return Query(tuple(pairs))


def _fixed6(value: bytes) -> bytes:
    try:
        return f"{Decimal(value.decode()):.6f}".encode()
    except (InvalidOperation, UnicodeDecodeError):
        return value


def fixed6_prices(oracle: Oracle, query: Query, observed: Observed) -> Observed:
    """200: Open, High, Low, Close and Adj Close written with exactly 6 decimals."""
    if not _csv_200(observed):
        return observed
    first, rows = split_body(observed.body)
    out = []
    for row in rows:
        fields = row.split(b",")
        for i in PRICE_FIELDS:
            if i < len(fields):
                fields[i] = _fixed6(fields[i])
        out.append(b",".join(fields))
    return with_body(observed, _rows_body(first, out))


def unknown_200(oracle: Oracle, query: Query, observed: Observed) -> Observed:
    """An absent, empty or unknown `s` (not a Donor_Symbol, not a Lowercase_Variant): 200
    `text/csv` with the Header_Line only; the `X-Revenant-Donor: none` header is kept."""
    s = query.get("s")
    if s and (s in oracle.donors or is_lowercase_variant(oracle, s)):
        return observed
    body = oracle.header.encode() + b"\n"
    media = min(oracle.ok_media) + CHARSET
    changed = with_body(observed, body, status=200)
    headers = [(n, media if n.lower() == "content-type" else v) for n, v in changed.headers]
    return replace(changed, headers=headers)


def dropped_row(oracle: Oracle, query: Query, observed: Observed) -> Observed:
    """200 for AAPL: the line starting `2015-12-01,` is left out."""
    if not _csv_200(observed) or query.get("s") != DROPPED_SYMBOL:
        return observed
    first, rows = split_body(observed.body)
    kept = [row for row in rows if not row.startswith(DROPPED_PREFIX)]
    return observed if len(kept) == len(rows) else with_body(observed, _rows_body(first, kept))


def wrong_header(oracle: Oracle, query: Query, observed: Observed) -> Observed:
    """200: the first line replaced with the Older_Daily_Header spelling."""
    if not _csv_200(observed):
        return observed
    _, rows = split_body(observed.body)
    return with_body(observed, _rows_body(WRONG_HEADER, rows))


@dataclass(frozen=True)
class Defect:
    """One Mutant_Server defect: a request transform, a response transform, or neither."""

    request: RequestTransform | None = None
    response: ResponseTransform | None = None


DEFECTS: dict[str, Defect] = {
    "none": Defect(),
    "oldest_first": Defect(response=oldest_first),
    "one_indexed_months": Defect(request=one_indexed_months),
    "fixed6_prices": Defect(response=fixed6_prices),
    "unknown_200": Defect(response=unknown_200),
    "dropped_row": Defect(response=dropped_row),
    "wrong_header": Defect(response=wrong_header),
}


def respond(
    oracle: Oracle, defect: str = "none", months: Literal["roll", "cap"] = "roll"
) -> Responder:
    """The reference responder with `defect` applied (`none`: the reference itself)."""
    chosen = DEFECTS[defect]

    def answer(query: Query) -> Observed:
        sent = chosen.request(query) if chosen.request is not None else query
        observed = reference(oracle, sent, months)
        return chosen.response(oracle, query, observed) if chosen.response is not None else observed

    return answer
