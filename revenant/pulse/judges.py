"""Judges for PL1-PL5, PL7 and PL8: one pure function per Property (Req 4, 6).

Every expectation comes from the Oracle (Req 3.1). A judge returns `Failure | None` (PL1-PL5)
or a response class `"gap" | "ok200" | Failure` (PL7, PL8); `aggregate` turns the classes of
one run into a Status. An `Observed` of None is a request with no response (Req 2.6) and fails
every judge with the observed value `no response`. PL2-PL4 judge only status-200 responses.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from itertools import pairwise
from typing import Literal

from revenant.pulse.dates import parse_row_date
from revenant.pulse.oracle import Donor, Oracle, donor_for, expected_rows, resolved_range
from revenant.pulse.patterns import VOLUME_RE, media_type
from revenant.pulse.query import Failure, Observed, Query, path_query

NO_RESPONSE = "no response"
DONOR_HEADER = "x-revenant-donor"
NOTE_HEADER = "x-revenant-note"
NO_DONOR = "none"
FIELDS = 7
PRICE_FIELDS = (1, 2, 3, 4, 6)  # Open, High, Low, Close, Adj Close
VOLUME_FIELD = 5
COMMENT_PREFIX = b"<!--"  # Comment_Line (F16): part of the format, never a Data_Row

# Req 4.4: end month 12 under 0-indexed months (F21); capping and rollover readings both pass.
MONTH12 = Query(
    (
        ("s", "AAPL"),
        ("a", "11"),
        ("b", "1"),
        ("c", "2015"),
        ("d", "12"),
        ("e", "8"),
        ("f", "2015"),
        ("g", "d"),
        ("ignore", ".csv"),
    )
)

Class = Literal["gap", "ok200"] | Failure


# --- response helpers ------------------------------------------------------------------


def header_values(observed: Observed, name: str) -> list[str]:
    """Every value of header `name` (case-insensitive), in order."""
    return [v for n, v in observed.headers if n.lower() == name]


def split_body(body: bytes) -> tuple[bytes, list[bytes]]:
    """The first line and the Data_Rows (empty lines and Comment_Lines dropped)."""
    lines = body.split(b"\n")
    rows = [ln for ln in lines[1:] if ln and not ln.startswith(COMMENT_PREFIX)]
    return lines[0], rows


def _row_date(row: bytes, fmt: str) -> date | None:
    try:
        return parse_row_date(row.split(b",", 1)[0].decode("ascii"), fmt)
    except (ValueError, UnicodeDecodeError):
        return None


def _show(data: bytes) -> str:
    return data.decode("utf-8", "replace")


def _donor(oracle: Oracle, query: Query) -> Donor:
    donor = donor_for(oracle, query.get("s"))
    if donor is None:
        raise ValueError(f"query {query.encode()!r} names no Donor_Symbol")
    return donor


def _media(observed: Observed) -> str:
    values = header_values(observed, "content-type")
    return media_type(values[0] if values else None)


def _check_media(req: str, observed: Observed, allowed: frozenset[str]) -> Failure | None:
    got = _media(observed)
    if got in allowed:
        return None
    return Failure(
        req, f"Media_Type in {', '.join(sorted(allowed))}", f"Media_Type {got or 'absent'}"
    )


def _check_donor(req: str, observed: Observed, want: str) -> Failure | None:
    got = header_values(observed, DONOR_HEADER)
    if got == [want]:
        return None
    return Failure(
        req, f"one X-Revenant-Donor: {want}", f"X-Revenant-Donor: {', '.join(got) or 'absent'}"
    )


def _check_status(req: str, observed: Observed, want: int) -> Failure | None:
    if observed.status == want:
        return None
    return Failure(req, f"status {want}", f"status {observed.status}")


def _check_error(req: str, observed: Observed, oracle: Oracle, donor_value: str) -> Failure | None:
    """404, an error Media_Type, the Error_Page bytes and one X-Revenant-Donor."""
    failure = _check_status(req, observed, 404) or _check_media(req, observed, oracle.error_media)
    if failure is None and observed.body != oracle.error_page:
        failure = Failure(req, "body equal to the Error_Page", f"body {_show(observed.body[:200])}")
    return failure or _check_donor(req, observed, donor_value)


def _served_dates(req: str, rows: list[bytes], fmt: str) -> list[date] | Failure:
    dates: list[date] = []
    for row in rows:
        d = _row_date(row, fmt)
        if d is None:
            return Failure(req, f"Row_Date in {fmt}", f"row {_show(row)}")
        dates.append(d)
    return dates


def _check_order(req: str, dates: list[date]) -> Failure | None:
    for newer, older in pairwise(dates):
        if older >= newer:
            return Failure(
                req,
                "strictly decreasing Row_Dates",
                f"{newer.isoformat()} followed by {older.isoformat()}",
            )
    return None


def _check_in_range(req: str, dates: list[date], rng: tuple[date, date]) -> Failure | None:
    start, end = rng
    for d in dates:
        if not start <= d <= end:
            return Failure(
                req,
                f"Row_Dates in [{start.isoformat()}, {end.isoformat()}]",
                f"row {d.isoformat()}",
            )
    return None


# --- PL1 to PL5 --------------------------------------------------------------------------


def judge_shape(oracle: Oracle, query: Query, observed: Observed | None) -> Failure | None:
    """PL1 (Req 4.1): 200 CSV shape when the Resolved_Range holds a Donor_Date, else the 404."""
    req = path_query(oracle, query)
    donor = _donor(oracle, query)
    if not expected_rows(donor, resolved_range(donor, query, oracle.month_offset)):
        if observed is None:
            return Failure(req, "status 404", NO_RESPONSE)
        return _check_error(req, observed, oracle, donor.header_value)
    if observed is None:
        return Failure(req, "status 200", NO_RESPONSE)
    failure = _check_status(req, observed, 200) or _check_media(req, observed, oracle.ok_media)
    if failure is not None:
        return failure
    first, rows = split_body(observed.body)
    if _show(first) != oracle.header:
        return Failure(req, f"first line {oracle.header}", f"first line {_show(first)}")
    for row in rows:
        if row.count(b",") != FIELDS - 1:
            return Failure(req, f"{FIELDS} fields per Data_Row", f"row {_show(row)}")
    return _check_donor(req, observed, donor.header_value)


def judge_order(oracle: Oracle, query: Query, observed: Observed | None) -> Failure | None:
    """PL2 (Req 4.2): Row_Dates of a 200 response strictly decrease."""
    req = path_query(oracle, query)
    if observed is None:
        return Failure(req, "strictly decreasing Row_Dates", NO_RESPONSE)
    if observed.status != 200:
        return None
    dates = _served_dates(req, split_body(observed.body)[1], oracle.row_date_format)
    return dates if isinstance(dates, Failure) else _check_order(req, dates)


def _check_range(
    req: str, oracle: Oracle, observed: Observed, low: list[date], high: tuple[date, date]
) -> Failure | None:
    """Served dates S of a 200: every date of `low` is in S, and S lies inside `high`."""
    dates = _served_dates(req, split_body(observed.body)[1], oracle.row_date_format)
    if isinstance(dates, Failure):
        return dates
    failure = _check_in_range(req, dates, high)
    if failure is not None:
        return failure
    served = set(dates)
    for d in low:
        if d not in served:
            return Failure(req, f"row {d.isoformat()}", "missing")
    return None


def judge_range(oracle: Oracle, query: Query, observed: Observed | None) -> Failure | None:
    """PL3 (Req 4.3): a 200 serves exactly the Donor_Dates inside the Resolved_Range."""
    req = path_query(oracle, query)
    if observed is None:
        return Failure(req, "Row_Dates of the Resolved_Range", NO_RESPONSE)
    if observed.status != 200:
        return None
    donor = _donor(oracle, query)
    rng = resolved_range(donor, query, oracle.month_offset)
    want = [d for d in donor.dates if rng[0] <= d <= rng[1]]
    return _check_range(req, oracle, observed, want, rng)


def _month12_bounds(oracle: Oracle) -> tuple[date, date, date]:
    """Start, capping end and rollover end of MONTH12 under the Month_Offset."""

    def part(name: str) -> int:
        value = MONTH12.get(name)
        assert value is not None
        return int(value)

    start = date(part("c"), part("a") + oracle.month_offset, part("b"))
    month, day, year = part("d") + oracle.month_offset, part("e"), part("f")
    capped = date(year, min(month, 12), day)
    rolled = date(year + (month - 1) // 12, (month - 1) % 12 + 1, day)
    return start, capped, rolled


def judge_month12(oracle: Oracle, observed: Observed | None) -> Failure | None:
    """Req 4.4: status 200 and served dates S with capped-range dates <= S <= rollover-range dates."""
    req = path_query(oracle, MONTH12)
    if observed is None:
        return Failure(req, "status 200", NO_RESPONSE)
    failure = _check_status(req, observed, 200)
    if failure is not None:
        return failure
    donor = _donor(oracle, MONTH12)
    start, capped, rolled = _month12_bounds(oracle)
    low = [d for d in donor.dates if start <= d <= capped]
    return _check_range(req, oracle, observed, low, (start, max(capped, rolled)))


def judge_numbers(oracle: Oracle, query: Query, observed: Observed | None) -> Failure | None:
    """PL4 (Req 4.5): number spellings and each row equal to its Donor_File line, byte for byte."""
    req = path_query(oracle, query)
    if observed is None:
        return Failure(req, "Data_Rows equal to the Donor_File", NO_RESPONSE)
    if observed.status != 200:
        return None
    donor = _donor(oracle, query)
    lines = dict(zip(donor.dates, donor.lines, strict=True))
    for row in split_body(observed.body)[1]:
        fields = row.split(b",")
        if len(fields) != FIELDS:
            return Failure(req, f"{FIELDS} fields per Data_Row", f"row {_show(row)}")
        for i in PRICE_FIELDS:
            if not oracle.number_re.fullmatch(_show(fields[i])):
                return Failure(req, "prices matching the Yahoo_Number_Pattern", f"row {_show(row)}")
        if not VOLUME_RE.fullmatch(_show(fields[VOLUME_FIELD])):
            return Failure(req, "Volume matching the Volume_Pattern", f"row {_show(row)}")
        d = _row_date(row, oracle.row_date_format)
        line = lines.get(d) if d is not None else None
        if line is None:
            return Failure(req, "a Donor_File line with this Row_Date", f"row {_show(row)}")
        if row != line:
            return Failure(req, f"row {_show(line)}", f"row {_show(row)}")
    return None


def judge_unknown(oracle: Oracle, query: Query, observed: Observed | None) -> Failure | None:
    """PL5 (Req 4.6): an unknown, absent or empty `s` gets the 404 with donor `none`."""
    req = path_query(oracle, query)
    if observed is None:
        return Failure(req, "status 404", NO_RESPONSE)
    return _check_error(req, observed, oracle, NO_DONOR)


# --- PL7, PL8 and aggregation ------------------------------------------------------------


def classify_interval(oracle: Oracle, query: Query, observed: Observed | None) -> Class:
    """PL7 (Req 6.2-6.4): `gap` for 404 + non-empty X-Revenant-Note, `ok200` for a valid 200."""
    req = path_query(oracle, query)
    if observed is None:
        return Failure(req, "status 200 or 404", NO_RESPONSE)
    if observed.status == 404:
        if any(v.strip() for v in header_values(observed, NOTE_HEADER)):
            return "gap"
        return Failure(req, "404 with a non-empty X-Revenant-Note", "404 without X-Revenant-Note")
    if observed.status != 200:
        return Failure(req, "status 200 or 404", f"status {observed.status}")
    failure = _check_media(req, observed, oracle.ok_media)
    if failure is not None:
        return failure
    g = query.get("g") or ""
    want = oracle.interval_headers.get(g)
    first, rows = split_body(observed.body)
    if want is None or _show(first) != want:
        return Failure(
            req, f"first line {want or f'(no variant for g={g})'}", f"first line {_show(first)}"
        )
    dates = _served_dates(req, rows, oracle.row_date_format)
    if isinstance(dates, Failure):
        return dates
    rng = resolved_range(_donor(oracle, query), query, oracle.month_offset)
    return _check_order(req, dates) or _check_in_range(req, dates, rng) or "ok200"


def classify_case(
    oracle: Oracle, query: Query, observed: Observed | None, original: Observed | None = None
) -> Class:
    """PL8 (Req 6.6-6.8): `gap` for 404; `ok200` for a 200 whose body equals `original`, the
    response to the same request with the Donor_Symbol's case (the caller sends it on a 200)."""
    req = path_query(oracle, query)
    if observed is None:
        return Failure(req, "status 200 or 404", NO_RESPONSE)
    if observed.status == 404:
        return "gap"
    if observed.status != 200:
        return Failure(req, "status 200 or 404", f"status {observed.status}")
    if original is None:
        return Failure(req, "original-case response", f"original-case request: {NO_RESPONSE}")
    if observed.body != original.body:
        return Failure(
            req, "body equal to the original-case response", f"body {_show(observed.body[:200])}"
        )
    return "ok200"


def aggregate(classes: Sequence[tuple[str, Class]]) -> Literal["pass", "gap"] | Failure:
    """Req 6.2-6.4, 6.6-6.8: `(request, class)` pairs in send order to a Status.

    The first per-response Failure wins; all `gap` gives `gap`, all `ok200` gives `pass`; a mix
    is a Failure naming the first request of each class.
    """
    if not classes:
        raise ValueError("aggregate needs at least one response class")
    for _, cls in classes:
        if isinstance(cls, Failure):
            return cls
    first: dict[str, str] = {}
    for req, cls in classes:
        first.setdefault(str(cls), req)
    if list(first) == ["gap"]:
        return "gap"
    if list(first) == ["ok200"]:
        return "pass"
    return Failure(
        classes[0][0],  # the first request sent, so the first of its class
        "every response gap (404) or every response ok200",
        f"gap: {first['gap']}; ok200: {first['ok200']}",
    )
