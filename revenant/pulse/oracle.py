"""The Oracle: expected answers derived from the Contract, Tombstone and donor data (Req 3).

Pure: no Hypothesis import, and no file of the Target's source code is read (Req 3.1). The
Contract fields read are exactly those of Req 3.2. Symbols and `g` values are sorted, so no
result depends on set or dict iteration order (design D1).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from functools import lru_cache

from revenant.autopsy.contract import Contract, IntervalVariants, NumberFormat
from revenant.exhume.models import Tombstone
from revenant.pulse.dates import parse_row_date
from revenant.pulse.patterns import NUMBER_PATTERNS
from revenant.pulse.query import Query
from revenant.reanimate.check import donor_header
from revenant.reanimate.record import DonorEntry, DonorIndex

DAILY = "d"
MONTH_OFFSETS = {"0-indexed": 1, "1-indexed": 0}


class OracleProblems(Exception):
    """Every missing or conflicting input the Oracle found, one message per problem."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class Donor:
    """One Donor_File: its Data_Rows and their Row_Dates, in file order (newest first)."""

    entry: DonorEntry
    header_value: str
    lines: tuple[bytes, ...]
    dates: tuple[date, ...]

    @property
    def oldest(self) -> date:
        return min(self.dates)

    @property
    def newest(self) -> date:
        return max(self.dates)


@dataclass(frozen=True)
class Oracle:
    endpoint_path: str
    ok_media: frozenset[str]
    error_media: frozenset[str]
    header: str
    row_date_format: str
    month_offset: int
    number_re: re.Pattern[str]
    g_values: tuple[str, ...]
    interval_headers: dict[str, str]
    donors: dict[str, Donor]
    error_page: bytes
    demo: Query
    older_headers: frozenset[str] = frozenset()  # Older_Daily_Headers (PL6 `older_era`)


def newest_header(group: IntervalVariants) -> str | None:
    """Header of the variant with the greatest `last_year`, ties by greatest `first_year`."""
    if not group.variants:
        return None
    best = max(group.variants, key=lambda v: (v.last_year, v.first_year))
    return best.header


def _older_headers(contract: Contract, newest: str) -> frozenset[str]:
    """Glossary Older_Daily_Header: every daily variant header other than the newest."""
    daily = next((g for g in contract.intervals if g.interval == DAILY), None)
    if daily is None:
        return frozenset()
    return frozenset(v.header for v in daily.variants if v.header != newest)


def _daily_entries(numbers: Sequence[NumberFormat], header: str) -> list[NumberFormat]:
    return [n for n in numbers if n.interval == DAILY and n.header == header]


def select_number_hypothesis(numbers: Sequence[NumberFormat], header: str) -> str:
    """Req 3.4: the single hypothesis name with `supported == total` in every daily entry."""
    entries = _daily_entries(numbers, header)
    if not entries:
        raise OracleProblems([f"numbers[]: no entry with interval 'd' and header {header!r}"])
    names = sorted({h.name for n in entries for h in n.hypotheses})
    fits = [
        name
        for name in names
        if all(
            any(h.name == name and h.supported == n.total for h in n.hypotheses) for n in entries
        )
    ]
    if len(fits) != 1:
        found = ", ".join(fits) if fits else "none"
        message = (
            "numbers[].hypotheses: expected exactly one Number_Hypothesis fitting every daily "
            f"{header!r} entry, found {found}"
        )
        raise OracleProblems([message])
    if fits[0] not in NUMBER_PATTERNS:
        message = (
            f"numbers[].hypotheses: selected Number_Hypothesis {fits[0]!r} has no pattern "
            f"(only {', '.join(sorted(NUMBER_PATTERNS))})"
        )
        raise OracleProblems([message])
    return fits[0]


def zero_volume_rule(numbers: Sequence[NumberFormat], header: str) -> bool:
    """Req 3.5: True when every zero Volume must be `000`; raises when undetermined."""
    entries = _daily_entries(numbers, header)
    zero_000 = sum(n.volume_zero_000 for n in entries)
    zero_other = sum(n.volume_zero_other for n in entries)
    if zero_000 > 0 and zero_other == 0:
        return True
    message = (
        f"numbers[]: zero-Volume format undetermined (volume_zero_000 = {zero_000}, "
        f"volume_zero_other = {zero_other})"
    )
    raise OracleProblems([message])


def _row_date_format(contract: Contract, problems: list[str]) -> str:
    if not contract.date_formats:
        problems.append("date_formats[]: empty")
        return ""
    last = max(f.last_year for f in contract.date_formats)
    formats = sorted({f.format for f in contract.date_formats if f.last_year == last})
    if len(formats) > 1:
        problems.append(f"date_formats[]: formats {', '.join(formats)} share last_year {last}")
        return ""
    return formats[0]


def _error_media(contract: Contract, problems: list[str]) -> frozenset[str]:
    entry = next((e for e in contract.errors or [] if e.status == "404"), None)
    if entry is None:
        problems.append("errors[]: no entry with status 404")
        return frozenset()
    if not entry.media_types:
        problems.append("errors[status=404].media_types[]: empty")
    return frozenset(m.name.lower() for m in entry.media_types)


@lru_cache(maxsize=16)
def _parse_donor(raw: bytes, fmt: str) -> tuple[tuple[bytes, ...], tuple[date, ...]]:
    """The Data_Rows and Row_Dates of one Donor_File's bytes, in file order.

    Depends only on `raw` and `fmt`, both hashable, and returns tuples, so a cached value can
    be shared between runs and changed by none. Exceptions are not cached: bad bytes raise
    on every call.
    """
    lines = raw.split(b"\n")[1:]
    while lines and not lines[-1]:
        lines.pop()
    dates = tuple(parse_row_date(ln.split(b",", 1)[0].decode(), fmt) for ln in lines)
    if not dates:
        raise ValueError("no Data_Row")
    return tuple(lines), dates


def _build_donor(entry: DonorEntry, raw: bytes, fmt: str) -> Donor:
    lines, dates = _parse_donor(raw, fmt)
    return Donor(entry, donor_header(entry), lines, dates)


def _donors(
    index: DonorIndex, donor_bytes: dict[str, bytes], fmt: str, problems: list[str]
) -> dict[str, Donor]:
    donors: dict[str, Donor] = {}
    for symbol in sorted(index.entries):
        entry = index.entries[symbol]
        if symbol not in donor_bytes:
            problems.append(f"donor/{entry.file}: no bytes for Donor_Symbol {symbol!r}")
            continue
        try:
            donors[symbol] = _build_donor(entry, donor_bytes[symbol], fmt)
        except (ValueError, UnicodeDecodeError) as exc:
            problems.append(f"donor/{entry.file}: Data_Rows do not parse with {fmt!r}: {exc}")
    return donors


def build_oracle(
    contract: Contract,
    tombstone: Tombstone,
    donor_index: DonorIndex,
    donor_bytes: dict[str, bytes],
    error_page: bytes,
) -> Oracle:
    """Build the Oracle, raising OracleProblems listing every problem found (Req 3.3-3.5)."""
    problems: list[str] = []
    if not contract.endpoints:
        problems.append("endpoints[]: empty")
    if not contract.content_types:
        problems.append("content_types[]: empty")
    error_media = _error_media(contract, problems)
    offset = MONTH_OFFSETS.get(contract.months.indexing)
    if offset is None:
        problems.append(
            f"months.indexing: {contract.months.indexing!r} is not 0-indexed or 1-indexed"
        )
    headers = {g.interval: newest_header(g) for g in contract.intervals}
    header = headers.get(DAILY)
    number_name = ""
    if header is None:
        problems.append("intervals[interval=d].variants[]: empty")
    else:
        try:
            number_name = select_number_hypothesis(contract.numbers, header)
        except OracleProblems as exc:
            problems.extend(exc.problems)
        try:
            zero_volume_rule(contract.numbers, header)
        except OracleProblems as exc:
            problems.extend(exc.problems)
    fmt = _row_date_format(contract, problems)
    donors = _donors(donor_index, donor_bytes, fmt, problems) if fmt else {}
    g_param = next((p for p in contract.parameters if p.name == "g"), None)
    g_values: tuple[str, ...] = ()
    if g_param is not None and g_param.type.kind == "enum":
        g_values = tuple(sorted(v.value for v in g_param.type.values if v.value != DAILY))
    if problems:
        raise OracleProblems(problems)
    assert header is not None and offset is not None
    oracle = Oracle(
        endpoint_path=contract.endpoints[0].path,
        ok_media=frozenset(c.name.lower() for c in contract.content_types),
        error_media=error_media,
        header=header,
        row_date_format=fmt,
        month_offset=offset,
        number_re=NUMBER_PATTERNS[number_name],
        g_values=g_values,
        interval_headers={g: h for g, h in sorted(headers.items()) if h is not None},
        donors=donors,
        error_page=error_page,
        demo=Query(()),
        older_headers=_older_headers(contract, header),
    )
    try:
        return replace(oracle, demo=demo_query(tombstone, oracle))
    except ValueError as exc:
        raise OracleProblems([str(exc)]) from exc


def _part_date(query: Query, names: tuple[str, str, str], month_offset: int) -> date | None:
    month, day, year = (query.get(n) for n in names)
    if not month or not day or not year:
        return None
    return date(int(year), int(month) + month_offset, int(day))


def resolved_range(donor: Donor, query: Query, month_offset: int) -> tuple[date, date]:
    """Glossary Resolved_Range: `[start, end]`, a missing part falling back to donor coverage."""
    start = _part_date(query, ("a", "b", "c"), month_offset) or donor.oldest
    end = _part_date(query, ("d", "e", "f"), month_offset) or donor.newest
    return start, end


def expected_rows(donor: Donor, rng: tuple[date, date]) -> list[bytes]:
    """Req 3.6: Donor_File lines whose Row_Date lies in `rng`, byte for byte, in file order."""
    start, end = rng
    return [ln for ln, d in zip(donor.lines, donor.dates, strict=True) if start <= d <= end]


def donor_for(oracle: Oracle, s_decoded: str | None) -> Donor | None:
    """The Donor whose symbol equals `s_decoded` exactly; callers pass the value already
    percent-decoded once (`Query.get`), so `%5EGSPC` and `^GSPC` both find `^GSPC`."""
    if s_decoded is None:
        return None
    return oracle.donors.get(s_decoded)


def is_lowercase_variant(oracle: Oracle, s: str) -> bool:
    """True when `s` differs from some Donor_Symbol only in letter case."""
    return any(s != sym and s.lower() == sym.lower() for sym in sorted(oracle.donors))


def demo_query(tombstone: Tombstone, oracle: Oracle) -> Query:
    """Glossary Demo_Request: the first `donor_required` symbol over `donor_cover`, else `s` only."""
    if not tombstone.donor_required:
        raise ValueError("tombstone: donor_required is empty, so no Demo_Request exists")
    symbol = tombstone.donor_required[0]
    if symbol not in oracle.donors:
        raise ValueError(f"tombstone: donor_required symbol {symbol!r} has no Donor_Index entry")
    cover = tombstone.cover()
    if cover is None:
        return Query((("s", symbol),))
    start, end = cover
    off = oracle.month_offset
    return Query(
        (
            ("s", symbol),
            ("a", str(start.month - off)),
            ("b", str(start.day)),
            ("c", str(start.year)),
            ("d", str(end.month - off)),
            ("e", str(end.day)),
            ("f", str(end.year)),
            ("g", DAILY),
            ("ignore", ".csv"),
        )
    )
