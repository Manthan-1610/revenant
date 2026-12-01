"""Oracle tests: Resolved_Range and expected rows (P1), Contract derivation (P4), examples."""

from __future__ import annotations

import copy
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from revenant.autopsy.body import yahoo_number
from revenant.autopsy.contract import Contract, load_contract
from revenant.exhume.models import load_tombstone
from revenant.pulse.oracle import (
    Donor,
    Oracle,
    OracleProblems,
    build_oracle,
    demo_query,
    donor_for,
    expected_rows,
    resolved_range,
    select_number_hypothesis,
    zero_volume_rule,
)
from revenant.pulse.patterns import YAHOO_NUMBER_RE
from revenant.pulse.query import Query
from revenant.reanimate.record import DonorEntry, DonorIndex

FIRST = date(2000, 1, 1)
LAST = date(2020, 12, 31)

prices = st.decimals(
    min_value=Decimal("0.01"), max_value=Decimal(9999), places=6, allow_nan=False
).map(yahoo_number)
volumes = st.one_of(st.just("000"), st.integers(min_value=1, max_value=10**9).map(str))
trading_days = st.dates(min_value=FIRST, max_value=LAST).filter(lambda d: d.weekday() < 5)


def _entry(dates: list[date]) -> DonorEntry:
    return DonorEntry(
        symbol="TEST",
        file="TEST.csv",
        source_url="http://ichart.yahoo.com/table.csv?s=TEST",
        host="ichart.yahoo.com",
        served_timestamp="20161013060742",
        sha256="0" * 64,
        rows=len(dates),
        first_date=min(dates).isoformat(),
        last_date=max(dates).isoformat(),
    )


@st.composite
def donors(draw: st.DrawFn) -> Donor:
    """A fixture donor: distinct newest-first trading dates, Yahoo_Number prices, `000` zeros."""
    dates = sorted(draw(st.sets(trading_days, min_size=1, max_size=40)), reverse=True)
    lines = []
    for d in dates:
        o, h, lo, c, adj = (draw(prices) for _ in range(5))
        lines.append(f"{d.isoformat()},{o},{h},{lo},{c},{draw(volumes)},{adj}".encode())
    entry = _entry(dates)
    header = f"wayback:{entry.host}/{entry.served_timestamp}"
    return Donor(entry, header, tuple(lines), tuple(dates))


def _triple(
    draw: st.DrawFn, names: tuple[str, str, str], d: date, offset: int
) -> list[tuple[str, str]]:
    """The month/day/year params for `d`, each one a valid value, empty or absent."""
    month = str(d.month - offset)
    if draw(st.booleans()):
        month = month.zfill(2)
    values = (month, str(d.day), str(d.year))
    pairs = []
    for name, value in zip(names, values, strict=True):
        mode = draw(st.sampled_from(["value", "value", "value", "empty", "absent"]))
        if mode == "value":
            pairs.append((name, value))
        elif mode == "empty":
            pairs.append((name, ""))
    return pairs


@st.composite
def cases(draw: st.DrawFn) -> tuple[Donor, int, Query]:
    donor = draw(donors())
    offset = draw(st.sampled_from([0, 1]))
    near = st.dates(
        min_value=donor.oldest - timedelta(days=60), max_value=donor.newest + timedelta(days=60)
    )
    pick = st.one_of(st.sampled_from(donor.dates), near)
    start, end = draw(pick), draw(pick)
    pairs = _triple(draw, ("a", "b", "c"), start, offset) + _triple(
        draw, ("d", "e", "f"), end, offset
    )
    pairs = list(draw(st.permutations(pairs)))
    return donor, offset, Query((("s", "TEST"), *pairs, ("g", "d")))


def _naive_part(pairs: tuple[tuple[str, str], ...], names: str, offset: int) -> date | None:
    """Glossary Resolved_Range part: None when any of the three params is absent or empty."""
    found = {}
    for name in names:
        values = [v for k, v in pairs if k == name]
        if not values or values[0] == "":
            return None
        found[name] = int(values[0])
    m, d, y = (found[n] for n in names)
    return date(y, m + offset, d)


def _naive(donor: Donor, query: Query, offset: int) -> tuple[tuple[date, date], list[bytes]]:
    """Independent reference: dates re-parsed from each line, linear scan, file order kept."""
    line_dates = [date.fromisoformat(ln.split(b",")[0].decode()) for ln in donor.lines]
    start = _naive_part(query.pairs, "abc", offset) or min(line_dates)
    end = _naive_part(query.pairs, "def", offset) or max(line_dates)
    rows = []
    for ln, d in zip(donor.lines, line_dates, strict=True):
        if start <= d <= end:
            rows.append(ln)
    return (start, end), rows


# Feature: pulse, Property 1 (P1): Resolved_Range and expected rows match a naive reference
@settings(max_examples=100)
@given(cases())
def test_resolved_range_and_expected_rows_match_naive_reference(
    case: tuple[Donor, int, Query],
) -> None:
    """**Validates: Requirements 3.6, 8.4**"""
    donor, offset, query = case
    want_range, want_rows = _naive(donor, query, offset)
    rng = resolved_range(donor, query, offset)
    assert rng == want_range
    rows = expected_rows(donor, rng)
    assert rows == want_rows
    if rng[0] > rng[1]:
        assert rows == []


# --- P4: Oracle derivation from Contract variants ---------------------------------------------

ROOT = Path(__file__).resolve().parents[2]
SLUG = "yahoo-finance-ichart"
CRYPT = ROOT / "crypt" / SLUG

# Committed inputs, read once and never written.
BASE_CONTRACT = load_contract(CRYPT / "contract.json")
BASE = BASE_CONTRACT.model_dump(mode="json")
TOMBSTONE = load_tombstone(SLUG, ROOT / "tombstones")
DONOR_INDEX = DonorIndex.model_validate_json((CRYPT / "donor" / "index.json").read_bytes())
# P4 is about Contract fields, so each Donor_File is cut to its header and first 5 Data_Rows:
# parsing every full file twice per example would dominate the run time.
DONOR_BYTES = {
    sym: b"\n".join((CRYPT / "donor" / e.file).read_bytes().split(b"\n")[:6]) + b"\n"
    for sym, e in sorted(DONOR_INDEX.entries.items())
}
ERROR_PAGE = (CRYPT / "error-404.html").read_bytes()

NEW = "Date,Open,High,Low,Close,Volume,Adj Close"
OLD = "Date,Open,High,Low,Close,Volume,Adj. Close*"
ISO = "%Y-%m-%d"
FORMATS = [ISO, "%d-%b-%y"]
NAMES = ["fixed2", "fixed6", "yahoo"]
EVIDENCE = {"count": 1, "keys": []}


def _build(contract: Contract) -> Oracle | list[str]:
    try:
        return build_oracle(contract, TOMBSTONE, DONOR_INDEX, DONOR_BYTES, ERROR_PAGE)
    except OracleProblems as exc:
        return exc.problems


def _kind(message: str) -> str:
    """Which Contract field (or donor check) a problem message names."""
    prefixes = [
        ("content_types[]: empty", "content_types"),
        ("errors[]: no entry with status 404", "errors_no_404"),
        ("errors[status=404].media_types[]: empty", "errors_404_media"),
        ("months.indexing:", "months"),
        ("intervals[interval=d].variants[]: empty", "d_variants"),
        ("numbers[]: no entry", "numbers_no_entry"),
        ("numbers[]: zero-Volume", "zero_volume"),
        ("numbers[].hypotheses: expected exactly one", "hypothesis_count"),
        ("numbers[].hypotheses: selected", "hypothesis_pattern"),
        ("date_formats[]: empty", "date_formats_empty"),
        ("date_formats[]: formats", "date_formats_tie"),
        ("donor/", "donor"),
    ]
    for prefix, kind in prefixes:
        if message.startswith(prefix):
            return kind
    return message


@st.composite
def _variants(draw: st.DrawFn) -> list[dict[str, Any]]:
    """Daily Header_Variants with distinct (last_year, first_year) pairs, ties on last_year."""
    headers = draw(st.lists(st.sampled_from([NEW, OLD]), max_size=3))
    pairs = draw(
        st.lists(
            st.tuples(st.integers(2015, 2017), st.integers(2004, 2006)),
            min_size=len(headers),
            max_size=len(headers),
            unique=True,
        )
    )
    return [
        {
            "header": h,
            "columns": h.split(","),
            "first_year": first,
            "last_year": last,
            "evidence": EVIDENCE,
        }
        for h, (last, first) in zip(headers, pairs, strict=True)
    ]


@st.composite
def _number(draw: st.DrawFn) -> dict[str, Any]:
    total = draw(st.integers(1, 1000))
    names = draw(st.lists(st.sampled_from(NAMES), unique=True))
    hyps = [
        {"name": n, "supported": total if draw(st.integers(0, 3)) else draw(st.integers(0, total))}
        for n in sorted(names)
    ]
    return {
        "interval": draw(st.sampled_from(["d", "d", "d", "m"])),
        "header": draw(st.sampled_from([NEW, OLD])),
        "year": draw(st.integers(2004, 2017)),
        "hypotheses": hyps,
        "total": total,
        "volume_zero_000": draw(st.sampled_from([0, draw(st.integers(1, 100))])),
        "volume_zero_other": draw(st.sampled_from([0, 0, 0, draw(st.integers(1, 5))])),
    }


@st.composite
def contract_variants(draw: st.DrawFn) -> dict[str, Any]:
    data = copy.deepcopy(BASE)
    data["content_types"] = [
        {"name": n, "evidence": EVIDENCE}
        for n in draw(st.lists(st.sampled_from(["text/csv", "Text/CSV", "text/plain"]), max_size=2))
    ]
    errors = draw(st.sampled_from(["keep", "none", "no_404", "empty_media", "media"]))
    if errors == "none":
        data["errors"] = None
    elif errors == "no_404":
        data["errors"] = [e for e in data["errors"] if e["status"] != "404"]
    elif errors in ("empty_media", "media"):
        names = (
            []
            if errors == "empty_media"
            else draw(
                st.lists(
                    st.sampled_from(["text/html", "TEXT/HTML", "text/plain"]),
                    min_size=1,
                    max_size=2,
                    unique=True,
                )
            )
        )
        for e in data["errors"]:
            if e["status"] == "404":
                e["media_types"] = [{"name": n, "count": 1} for n in sorted(names)]
    data["months"]["indexing"] = draw(st.sampled_from(["0-indexed", "1-indexed", "undetermined"]))
    for group in data["intervals"]:
        if group["interval"] == "d" and draw(st.booleans()):
            group["variants"] = draw(_variants())
    if draw(st.booleans()):
        data["numbers"] = draw(st.lists(_number(), max_size=5))
    if draw(st.booleans()):
        data["date_formats"] = [
            {"format": f, "first_year": 2004, "last_year": y, "evidence": EVIDENCE}
            for f, y in draw(
                st.lists(st.tuples(st.sampled_from(FORMATS), st.integers(2015, 2017)), max_size=3)
            )
        ]
    return data


def _reference(data: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """Expected problem kinds (sorted) and, when none, the expected Oracle values (Req 3.3-3.5)."""
    kinds: list[str] = []
    want: dict[str, Any] = {}
    if not data["content_types"]:
        kinds.append("content_types")
    want["ok_media"] = frozenset(c["name"].lower() for c in data["content_types"])
    e404 = [e for e in data["errors"] or [] if e["status"] == "404"]
    if not e404:
        kinds.append("errors_no_404")
    elif not e404[0]["media_types"]:
        kinds.append("errors_404_media")
    else:
        want["error_media"] = frozenset(m["name"].lower() for m in e404[0]["media_types"])
    offsets = {"0-indexed": 1, "1-indexed": 0}
    if data["months"]["indexing"] not in offsets:
        kinds.append("months")
    else:
        want["month_offset"] = offsets[data["months"]["indexing"]]
    daily = next(g for g in data["intervals"] if g["interval"] == "d")["variants"]
    if not daily:
        kinds.append("d_variants")
    else:
        best = daily[0]
        for v in daily[1:]:
            if v["last_year"] > best["last_year"] or (
                v["last_year"] == best["last_year"] and v["first_year"] > best["first_year"]
            ):
                best = v
        header = want["header"] = best["header"]
        entries = [n for n in data["numbers"] if n["interval"] == "d" and n["header"] == header]
        if not entries:
            kinds += ["numbers_no_entry", "zero_volume"]
        else:
            supported = [{h["name"]: h["supported"] for h in n["hypotheses"]} for n in entries]
            fits = [
                name
                for name in NAMES
                if all(s.get(name) == n["total"] for s, n in zip(supported, entries, strict=True))
            ]
            if len(fits) != 1:
                kinds.append("hypothesis_count")
            elif fits[0] != "yahoo":
                kinds.append("hypothesis_pattern")
            zero_000 = sum(n["volume_zero_000"] for n in entries)
            zero_other = sum(n["volume_zero_other"] for n in entries)
            if not (zero_000 > 0 and zero_other == 0):
                kinds.append("zero_volume")
    formats = data["date_formats"]
    if not formats:
        kinds.append("date_formats_empty")
    else:
        last = max(f["last_year"] for f in formats)
        at_last = {f["format"] for f in formats if f["last_year"] == last}
        if len(at_last) > 1:
            kinds.append("date_formats_tie")
        else:
            fmt = want["row_date_format"] = at_last.pop()
            if fmt != ISO:  # the committed Donor_Files carry ISO Row_Dates
                kinds += ["donor"] * len(DONOR_INDEX.entries)
    return sorted(kinds), want


def _scramble_unlisted(data: dict[str, Any], seed: int) -> dict[str, Any]:
    """Change Contract fields that Req 3.2 does not list; the Oracle must not see them."""
    out = copy.deepcopy(data)
    out["slug"] = f"other-{seed}"
    out["source"] = {"index_sha256": f"{seed:064x}", "entry_count": seed}
    out["amp"] = {"count": seed, "keys": []}
    out["headers"] = []
    out["header_only"] = {"count": seed, "keys": [], "first_year": None, "last_year": None}
    out["row_order"] = {k: {"count": seed, "keys": []} for k in out["row_order"]}
    out["comments"]["total"] = seed
    out["comments"]["example"] = f"<!-- {seed} -->"
    out["defaults"] = []
    for k in ("decisive_h0", "decisive_h1", "ambiguous", "unfit", "overflow"):
        out["months"][k] = {"count": seed, "keys": []}
    for ep in out["endpoints"]:
        ep["hosts"] = []
    for p in out["parameters"]:
        p["documented"] = not p["documented"]
        p["examples"] = [str(seed)]
        p["junk"] = seed
    for c in out["content_types"]:
        c["evidence"] = {"count": seed, "keys": []}
    for g in out["intervals"]:
        for v in g["variants"]:
            v["columns"] = ["x"]
            v["evidence"] = {"count": seed, "keys": []}
    for n in out["numbers"]:
        n["year"] = 1990 + seed % 30
    for f in out["date_formats"]:
        f["first_year"] = 1990 + seed % 30
        f["evidence"] = {"count": seed, "keys": []}
    for e in out["errors"] or []:
        e["evidence"] = {"count": seed, "keys": []}
        e["shapes"] = []
    return out


def test_committed_contract_builds_an_oracle() -> None:
    assert isinstance(_build(BASE_CONTRACT), Oracle)


# Feature: pulse, Property 4 (P4): Oracle derivation reads only the listed Contract fields
@settings(max_examples=100, deadline=None)
@given(contract_variants(), st.integers(0, 10**6))
def test_oracle_derivation_reads_only_the_listed_contract_fields(
    data: dict[str, Any], seed: int
) -> None:
    """**Validates: Requirements 3.2, 3.3, 3.4, 3.5**"""
    contract = Contract.model_validate(data)
    kinds, want = _reference(data)
    result = _build(contract)
    if kinds:
        assert isinstance(result, list), "expected OracleProblems"
        assert sorted(_kind(p) for p in result) == kinds
    else:
        assert isinstance(result, Oracle), result
        assert result.ok_media == want["ok_media"]
        assert result.error_media == want["error_media"]
        assert result.header == want["header"]
        assert result.interval_headers["d"] == want["header"]
        assert result.row_date_format == want["row_date_format"]
        assert result.month_offset == want["month_offset"]
        assert result.number_re is YAHOO_NUMBER_RE
        assert result.g_values == ("m", "v", "w")
        assert result.endpoint_path == "/table.csv"
    scrambled = _build(Contract.model_validate(_scramble_unlisted(data, seed)))
    assert scrambled == result


# --- Examples: Resolved_Range, today's Contract, exit-2 cases, Demo_Request, donor lookup ------

FIXED_DATES = [date(2016, 1, d) for d in (8, 7, 6, 5, 4)]  # newest first, as in a Donor_File
FIXED_DONOR = Donor(
    _entry(FIXED_DATES),
    "wayback:ichart.yahoo.com/20161013060742",
    tuple(f"{d.isoformat()},1.00,1.00,1.00,1.00,000,1.00".encode() for d in FIXED_DATES),
    tuple(FIXED_DATES),
)


def _range_query(offset: int, kind: str) -> Query:
    """A request for FIXED_DONOR; months written as January under the given Month_Offset."""
    jan = str(1 - offset)
    start = (("a", jan), ("b", "5"), ("c", "2016"))
    end = (("d", jan), ("e", "7"), ("f", "2016"))
    after = (("a", jan), ("b", "7"), ("c", "2016"))
    before = (("d", jan), ("e", "5"), ("f", "2016"))
    parts = {
        "full": start + end,
        "start_only": start,
        "end_only": end,
        "s_only": (),
        "empty_range": after + before,
    }[kind]
    return Query((("s", "TEST"), *parts, ("g", "d"), ("ignore", ".csv")))


RANGE_EXAMPLES = {
    "full": ((date(2016, 1, 5), date(2016, 1, 7)), [7, 6, 5]),
    "start_only": ((date(2016, 1, 5), date(2016, 1, 8)), [8, 7, 6, 5]),
    "end_only": ((date(2016, 1, 4), date(2016, 1, 7)), [7, 6, 5, 4]),
    "s_only": ((date(2016, 1, 4), date(2016, 1, 8)), [8, 7, 6, 5, 4]),
    "empty_range": ((date(2016, 1, 7), date(2016, 1, 5)), []),
}


@pytest.mark.parametrize("offset", [0, 1])
@pytest.mark.parametrize("kind", sorted(RANGE_EXAMPLES))
def test_resolved_range_examples(kind: str, offset: int) -> None:
    want_range, want_days = RANGE_EXAMPLES[kind]
    rng = resolved_range(FIXED_DONOR, _range_query(offset, kind), offset)
    assert rng == want_range
    rows = expected_rows(FIXED_DONOR, rng)
    assert [date.fromisoformat(r.split(b",")[0].decode()).day for r in rows] == want_days


def test_committed_contract_oracle_values() -> None:
    oracle = _build(BASE_CONTRACT)
    assert isinstance(oracle, Oracle)
    assert oracle.header == "Date,Open,High,Low,Close,Volume,Adj Close"
    assert oracle.row_date_format == "%Y-%m-%d"
    assert oracle.month_offset == 1
    assert select_number_hypothesis(BASE_CONTRACT.numbers, oracle.header) == "yahoo"
    assert oracle.number_re is YAHOO_NUMBER_RE
    assert zero_volume_rule(BASE_CONTRACT.numbers, oracle.header) is True


def _numbers(edit: Callable[[dict[str, Any]], None]) -> Contract:
    """The committed Contract with `edit` applied to every daily Newest_Daily_Header entry."""
    data = copy.deepcopy(BASE)
    for n in data["numbers"]:
        if n["interval"] == "d" and n["header"] == NEW:
            edit(n)
    return Contract.model_validate(data)


def _set_supported(n: dict[str, Any], values: dict[str, int | None]) -> None:
    """Set `supported` per name; None means `total`."""
    for h in n["hypotheses"]:
        if h["name"] in values:
            h["supported"] = n["total"] if values[h["name"]] is None else values[h["name"]]


HYPOTHESIS_CASES: dict[str, tuple[dict[str, int | None], str]] = {
    "no_name": ({"yahoo": 0, "fixed2": 0}, "found none"),
    "two_names": ({"yahoo": None, "fixed2": None}, "found fixed2, yahoo"),
    "fixed2_selected": ({"yahoo": 0, "fixed2": None}, "'fixed2' has no pattern"),
}


@pytest.mark.parametrize("case", sorted(HYPOTHESIS_CASES))
def test_number_hypothesis_exit_2_cases(case: str) -> None:
    values, needle = HYPOTHESIS_CASES[case]
    contract = _numbers(lambda n: _set_supported(n, values))
    with pytest.raises(OracleProblems) as exc:
        select_number_hypothesis(contract.numbers, NEW)
    assert len(exc.value.problems) == 1
    assert exc.value.problems[0].startswith("numbers[].hypotheses:")
    assert needle in exc.value.problems[0]
    built = _build(contract)
    assert isinstance(built, list)
    assert [p for p in built if p.startswith("numbers[].hypotheses:")] == exc.value.problems


ZERO_VOLUME_CASES: dict[str, tuple[dict[str, int], str]] = {
    "other_above_zero": ({"volume_zero_other": 3}, "volume_zero_other = "),
    "no_000": ({"volume_zero_000": 0}, "volume_zero_000 = 0,"),
}


@pytest.mark.parametrize("case", sorted(ZERO_VOLUME_CASES))
def test_zero_volume_exit_2_cases(case: str) -> None:
    fields, needle = ZERO_VOLUME_CASES[case]
    contract = _numbers(lambda n: n.update(fields))
    with pytest.raises(OracleProblems) as exc:
        zero_volume_rule(contract.numbers, NEW)
    [problem] = exc.value.problems
    assert problem.startswith("numbers[]: zero-Volume format undetermined")
    assert needle in problem
    if case == "other_above_zero":
        assert "volume_zero_other = 0)" not in problem
    built = _build(contract)
    assert isinstance(built, list)
    assert [p for p in built if p.startswith("numbers[]: zero-Volume")] == [problem]


def test_demo_query_on_committed_inputs() -> None:
    oracle = _build(BASE_CONTRACT)
    assert isinstance(oracle, Oracle)
    want = "s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv"
    assert oracle.demo.encode() == want
    assert demo_query(TOMBSTONE, oracle).encode() == want


@pytest.mark.parametrize("spelling", ["^GSPC", "%5EGSPC"])
def test_donor_for_finds_gspc_raw_and_percent_encoded(spelling: str) -> None:
    oracle = _build(BASE_CONTRACT)
    assert isinstance(oracle, Oracle)
    donor = donor_for(oracle, Query((("s", spelling),)).get("s"))
    assert donor is not None
    assert donor is oracle.donors["^GSPC"]
    assert donor.entry.symbol == "^GSPC"


def test_build_oracle_cache_never_returns_stale_donor_data() -> None:
    """The donor-parse cache reuses identical bytes only: equal inputs, equal Oracles;
    one changed price gives a different Oracle, and the original bytes still give the original."""
    from revenant.pulse.oracle import build_oracle
    from revenant.pulse.preflight import preflight
    from tests.pulse.fixtures.defects import REPO

    inputs = preflight(SLUG, None, REPO)
    args = (inputs.contract, inputs.tombstone, inputs.donor_index)
    first = build_oracle(*args, dict(inputs.donor_bytes), inputs.error_page)
    second = build_oracle(*args, dict(inputs.donor_bytes), inputs.error_page)
    assert first == second

    raw = inputs.donor_bytes["AAPL"]
    head, row, rest = raw.split(b"\n", 2)
    fields = row.split(b",")
    fields[1] = b"0.01" if fields[1] != b"0.01" else b"0.02"  # Open of the newest row
    changed_row = b",".join(fields)
    changed = {**inputs.donor_bytes, "AAPL": b"\n".join((head, changed_row, rest))}
    third = build_oracle(*args, changed, inputs.error_page)
    assert third != first
    assert third.donors["AAPL"].lines[0] == changed_row
    assert first.donors["AAPL"].lines[0] == row
    assert third.donors["AAPL"].dates == first.donors["AAPL"].dates
    assert {s: d for s, d in third.donors.items() if s != "AAPL"} == {
        s: d for s, d in first.donors.items() if s != "AAPL"
    }

    again = build_oracle(*args, dict(inputs.donor_bytes), inputs.error_page)
    assert again == first
    assert again.donors["AAPL"].lines[0] == row
