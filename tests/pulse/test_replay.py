"""PL6 Archive replay tests: classification (P6) and the replay comparison (P7)."""

from __future__ import annotations

import random
import tempfile
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, unquote

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from revenant.autopsy.body import ISO_FORMAT
from revenant.exhume.models import Index, IndexEntry
from revenant.pulse.dates import parse_row_date
from revenant.pulse.oracle import Oracle
from revenant.pulse.query import Failure, Observed
from revenant.pulse.replay import classify, judge_replay, replay_query
from tests.pulse import test_oracle as to

ORACLE = to._build(to.BASE_CONTRACT)
assert isinstance(ORACLE, Oracle)

OTHER_HEADER = "Date,Open,High,Low,Close,Volume"
HEADERS = [to.NEW, to.OLD, OTHER_HEADER]
HOSTS = ["ichart.yahoo.com", "ichart.finance.yahoo.com", "real-chart.finance.yahoo.com"]
DONOR_SPELLINGS = ["AAPL", "MSFT", "YHOO", "^GSPC", "%5EGSPC"]
OTHER_SYMBOLS = ["IBM", "aapl", "%5EDJI", "^dji"]
G_VALUES = [None, "", "d", "w", "m", "v", "x"]  # absent, empty, daily, Contract g, unknown g
SELF_PAIRS = sorted((d.entry.host, d.entry.served_timestamp) for d in ORACLE.donors.values())
COMMENT = "<!-- ichart9.finance.scd.yahoo.com uncompressed Mon Nov 29 12:42:31 PST 2004 -->"


@dataclass(frozen=True)
class Spec:
    """One generated entry and the facts the reference classifier reads from it."""

    key: str
    entry: IndexEntry
    body: bytes
    header: str
    g: str | None
    s: str | None
    dates: tuple[date, ...]


def _near(d: date) -> st.SearchStrategy[date]:
    return st.dates(min_value=d - timedelta(days=20), max_value=d + timedelta(days=20))


@st.composite
def specs(draw: st.DrawFn, n: int) -> Spec:
    # Weighted toward the late reasons, so `self` and Replay_Captures occur often.
    kind = draw(st.sampled_from(["data"] * 6 + ["error", "error_page"]))
    header = draw(st.sampled_from([to.NEW] * 4 + HEADERS))
    g = draw(st.sampled_from([None, "", "d"] * 3 + G_VALUES))
    s = draw(st.sampled_from([None, *DONOR_SPELLINGS * 3, *OTHER_SYMBOLS]))
    donor = ORACLE.donors.get(unquote(s)) if s is not None else None
    if donor is not None:
        first = date.fromisoformat(donor.entry.first_date)
        last = date.fromisoformat(donor.entry.last_date)
        day = st.one_of(_near(first), _near(last), st.dates(first, last))
    else:
        day = st.dates(date(2004, 1, 1), date(2017, 5, 1))
    dates = tuple(sorted(draw(st.sets(day, max_size=4)), reverse=True))
    if draw(st.booleans()) and SELF_PAIRS:
        host, served = draw(st.sampled_from(SELF_PAIRS))
    else:
        host = draw(st.sampled_from(HOSTS))
        served = draw(st.sampled_from([None, "20150101000000", "20161013060743"]))
    parts = [(name, draw(st.sampled_from(["", "0", "4", "2016"]))) for name in "abcdef"]
    pairs = [] if s is None else [("s", s)]
    pairs += draw(st.lists(st.sampled_from(parts), unique=True))  # any subset of a to f
    if g is not None:
        pairs.append(("g", g))
    pairs.append(("ignore", ".csv"))
    pairs = list(draw(st.permutations(pairs)))
    query = ""
    for i, (name, value) in enumerate(pairs):
        sep = "" if i == 0 else draw(st.sampled_from(["&", "&amp;", "&amp"]))
        query += f"{sep}{name}={value}"
    if kind == "data":
        lines = [header, *(f"{d.isoformat()},1.00,1.00,1.00,1.00,000,1.00" for d in dates)]
        if draw(st.booleans()):
            lines.append(COMMENT)
        body = ("\n".join(lines) + "\n").encode()
    else:
        body = b"<html><body>404 Not Found</body></html>"
    digest = draw(st.text("ABCDEFGHIJ234567", min_size=4, max_size=4))
    key = f"{host}/{served or '20160101000000'}-{digest}{n:02d}"
    entry = IndexEntry(
        host=host,
        kind=kind,
        requested_timestamp=served or "20160101000000",
        served_timestamp=served,
        original=f"http://{host}/table.csv?{query}",
        mimetype="text/csv" if kind == "data" else "text/html",
        statuscode="200" if kind == "data" else "404",
        digest=f"{digest}{n:02d}",
        length=str(len(body)),
        final_url=f"https://web.archive.org/web/{served}id_/http://{host}/table.csv?{query}",
        path=f"{host}/{n:02d}.bin",
        size=len(body),
        sha256="0" * 64,
        content_type=None,
        digest_verified=True,
        fetched_at="2026-11-15T00:00:00Z",
    )
    return Spec(key, entry, body, header, g, s, dates)


@st.composite
def indexes(draw: st.DrawFn) -> list[Spec]:
    count = draw(st.integers(0, 12))
    return [draw(specs(n)) for n in range(count)]


def _reference(spec: Spec) -> str | None:
    """Req 5.1 read independently: the first reason that holds, from the generated facts."""
    if spec.entry.kind != "data":
        return "error"
    if spec.header == to.OLD:
        return "older_era"
    if spec.g and spec.g != "d":
        return f"interval_{spec.g}"
    if spec.header != to.NEW:
        return "other_header"
    donor = ORACLE.donors.get(unquote(spec.s)) if spec.s is not None else None
    if donor is None:
        return "no_donor"
    if (
        not spec.dates
        or min(spec.dates).isoformat() < donor.entry.first_date
        or max(spec.dates).isoformat() > donor.entry.last_date
    ):
        return "out_of_coverage"
    if (spec.entry.host, spec.entry.served_timestamp) in SELF_PAIRS:
        return "self"
    return None


def test_fixture_oracle_eras() -> None:
    assert ORACLE.header == to.NEW
    assert ORACLE.older_headers == frozenset({to.OLD})
    assert ORACLE.g_values == ("m", "v", "w")


# Feature: pulse, Property 6 (P6): Replay classification takes the first matching reason
@settings(max_examples=100, deadline=None)
@given(indexes(), st.randoms(use_true_random=False))
def test_replay_classification_takes_the_first_matching_reason(
    generated: list[Spec], rnd: random.Random
) -> None:
    """**Validates: Requirements 5.1, 5.6**"""
    shuffled = list(generated)
    rnd.shuffle(shuffled)  # Index insertion order must not matter
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for spec in shuffled:
            path = root / spec.entry.path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(spec.body)
        index = Index(slug=to.SLUG, entries={spec.key: spec.entry for spec in shuffled})
        result = classify(ORACLE, index, root)

    want = {spec.key: _reference(spec) for spec in generated}
    assert result.replay_keys == sorted(k for k, r in want.items() if r is None)
    assert result.self_keys == sorted(k for k, r in want.items() if r == "self")
    seen = {r[len("interval_") :] for r in want.values() if r and r.startswith("interval_")}
    order = [
        "error",
        "older_era",
        *(f"interval_{g}" for g in sorted(seen | set(ORACLE.g_values))),
        "other_header",
        "no_donor",
        "out_of_coverage",
        "self",
    ]
    assert list(result.reasons) == order
    for reason in order:
        assert result.reasons[reason] == sum(1 for r in want.values() if r == reason), reason
    assert sum(result.reasons.values()) + len(result.replay_keys) == len(generated)


REQUEST = "/table.csv?s=MSFT&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv"
DAYS = st.dates(date(2015, 12, 1), date(2016, 2, 29))


@st.composite
def replay_cases(draw: st.DrawFn) -> tuple[list[date], Observed | None]:
    """An archived newest-first date list and a served response built from it."""
    archived = sorted(draw(st.sets(DAYS, min_size=1, max_size=6)), reverse=True)
    newest = archived[0]
    mode = draw(st.sampled_from(["exact"] * 4 + ["missing", "extra", "reorder", "any"]))
    served = list(archived)
    if mode == "missing":
        del served[draw(st.integers(0, len(served) - 1))]
    elif mode == "extra":
        served.insert(draw(st.integers(0, len(served))), draw(DAYS.filter(lambda d: d <= newest)))
    elif mode == "reorder":
        served = list(draw(st.permutations(served)))
    elif mode == "any":
        served = draw(st.lists(DAYS, max_size=7))
    # Rows newer than the archived newest must be ignored wherever they sit.
    for _ in range(draw(st.integers(0, 3))):
        later = draw(st.dates(newest + timedelta(days=1), newest + timedelta(days=60)))
        served.insert(draw(st.integers(0, len(served))), later)
    status = draw(st.sampled_from([200] * 6 + [404, 400, 500]))
    if draw(st.integers(0, 9)) == 0:
        return archived, None
    lines = [to.NEW, *(f"{d.isoformat()},1.00,1.00,1.00,1.00,000,1.00" for d in served)]
    if draw(st.booleans()):
        lines.append(COMMENT)
    body = ("\n".join(lines) + "\n").encode()
    return archived, Observed(status, [("content-type", "text/csv")], body)


def _served_dates(body: bytes) -> list[date]:
    """Naive split: data lines are those starting with a digit; the header and comment are not."""
    text = body.decode()
    return [date.fromisoformat(ln[:10]) for ln in text.split("\n")[1:] if ln[:1].isdigit()]


def _replay_reference(archived: list[date], observed: Observed | None) -> Failure | None:
    """Req 5.2, 5.3 read independently: one position-wise comparison up to the archived newest."""
    if observed is None:
        return Failure(REQUEST, "status 200", "no response")
    if observed.status != 200:
        return Failure(REQUEST, "status 200", f"status {observed.status}")
    kept = [d for d in _served_dates(observed.body) if d <= archived[0]]
    if kept == archived:
        return None
    i = 0
    while i < len(archived) and i < len(kept) and archived[i] == kept[i]:
        i += 1
    want = archived[i].isoformat() if i < len(archived) else "no row"
    got = kept[i].isoformat() if i < len(kept) else "missing"
    return Failure(REQUEST, f"row {i + 1}: {want}", f"row {i + 1}: {got}")


# Feature: pulse, Property 7 (P7): Replay comparison follows the one rule
@settings(max_examples=100)
@given(replay_cases())
def test_replay_comparison_follows_the_one_rule(case: tuple[list[date], Observed | None]) -> None:
    """**Validates: Requirements 5.2, 5.3**"""
    archived, observed = case
    assert judge_replay(archived, observed, request=REQUEST) == _replay_reference(
        archived, observed
    )


# --- Examples on today's evidence (committed inputs, read only) ------------------------------

EVIDENCE_ROOT = to.ROOT / "evidence" / to.SLUG
EVIDENCE_INDEX = Index.model_validate_json((EVIDENCE_ROOT / "index.json").read_bytes())
TODAY = classify(ORACLE, EVIDENCE_INDEX, EVIDENCE_ROOT)
LOWERCASE_KEYS = {
    "ichart.finance.yahoo.com/20140618033111-NOHBGF5ZPXD3SQZP7IA7QI7EONODJRUP": "cmg",
    "ichart.finance.yahoo.com/20140618051713-PX4BRHNWZFLAJXOH23WGJLFNUYKYLVKZ": "jbl",
    "ichart.finance.yahoo.com/20140618071101-SHJVELVZRTACOY7YXECXAM5EPJW34ETP": "rig",
    "ichart.yahoo.com/20140618024935-XNODMTAWTI5O5I55KXH53ILD6365KBIF": "avp",
}


def _symbol(key: str) -> str | None:
    """The decoded `s` of the capture's request, read with the replay query cleanup (F15)."""
    pairs = parse_qsl(replay_query(EVIDENCE_INDEX.entries[key].original), keep_blank_values=True)
    return next((v for k, v in pairs if k == "s"), None)


def test_today_classification_counts() -> None:
    """Req 5.5, 8.4: replayed 7 of 160 with the recorded reason counts."""
    assert len(EVIDENCE_INDEX.entries) == 160
    assert len(TODAY.replay_keys) == 7
    symbols = sorted(_symbol(k) or "" for k in TODAY.replay_keys)
    assert symbols == ["MSFT"] * 2 + ["YHOO"] * 5
    msft_hosts = sorted(k.split("/")[0] for k in TODAY.replay_keys if _symbol(k) == "MSFT")
    assert msft_hosts == ["ichart.finance.yahoo.com", "ichart.yahoo.com"]
    assert all(
        k.startswith("real-chart.finance.yahoo.com/")
        for k in TODAY.replay_keys
        if _symbol(k) == "YHOO"
    )
    assert TODAY.self_keys == [
        "real-chart.finance.yahoo.com/20161013060742-H2R2B6VQ45DEIGK26TOZIV65UVVW4KM3"
    ]
    assert TODAY.reasons == {
        "error": 10,
        "older_era": 53,
        "interval_m": 17,
        "interval_v": 16,
        "interval_w": 14,
        "other_header": 0,
        "no_donor": 42,
        "out_of_coverage": 0,
        "self": 1,
    }
    assert sum(TODAY.reasons.values()) + len(TODAY.replay_keys) == 160


def test_today_replay_captures_are_served_from_2008_on() -> None:
    """Req 8.5 (F20): no Replay_Capture has a served timestamp earlier than 2008."""
    for key in TODAY.replay_keys:
        served = EVIDENCE_INDEX.entries[key].served_timestamp
        assert served is not None and served >= "2008", key


def test_today_lowercase_symbols_are_not_replayed() -> None:
    """Req 6.5: the 4 lowercase-symbol captures fall under `no_donor`, not PL6."""
    for key, symbol in sorted(LOWERCASE_KEYS.items()):
        assert key in EVIDENCE_INDEX.entries, key
        assert _symbol(key) == symbol
        assert symbol not in ORACLE.donors
        assert key not in TODAY.replay_keys
        assert key not in TODAY.self_keys
    # Classified on their own, all 4 land in `no_donor` and nowhere else.
    alone = Index(slug=to.SLUG, entries={k: EVIDENCE_INDEX.entries[k] for k in LOWERCASE_KEYS})
    result = classify(ORACLE, alone, EVIDENCE_ROOT)
    assert result.replay_keys == [] and result.self_keys == []
    assert {r: n for r, n in result.reasons.items() if n} == {"no_donor": 4}


# The last value uses Arabic-Indic digits, which strptime and the fast path both accept.
ISO_AGREE = (
    "2016-01-06",
    "2015-12-31",
    "2000-02-29",
    "2016-1-6",
    "0001-01-01",
    "\u0662\u0660\u0661\u0666-01-06",
)
ISO_REJECT = ("2015-02-30", "2015-13-01", "2016-00-10", "20160106", "2016-01-06 ", "2016/01/06", "")


@pytest.mark.parametrize("text", ISO_AGREE)
def test_fast_row_date_agrees_with_strptime(text: str) -> None:
    """The ISO fast path gives exactly what strptime("%Y-%m-%d") gives."""
    assert parse_row_date(text, ISO_FORMAT) == datetime.strptime(text, ISO_FORMAT).date()


@pytest.mark.parametrize("text", ISO_REJECT)
def test_fast_row_date_rejects_what_strptime_rejects(text: str) -> None:
    """Invalid dates (2015-02-30) and non-strptime forms ("20160106") still raise ValueError."""
    with pytest.raises(ValueError):
        datetime.strptime(text, ISO_FORMAT)
    with pytest.raises(ValueError):
        parse_row_date(text, ISO_FORMAT)
