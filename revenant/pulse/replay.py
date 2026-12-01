"""PL6 Archive replay: classify the Evidence_Index and judge one replayed capture (Req 5).

Classification is pure apart from reading the stored capture bodies. Keys are visited in
ascending order and the reason counts are built in a fixed order (design D1).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from revenant.autopsy.body import ISO_FORMAT, parse_body
from revenant.autopsy.evidence import AutopsyError
from revenant.exhume.models import Index, IndexEntry
from revenant.pulse.oracle import DAILY, Oracle, donor_for
from revenant.pulse.query import Failure, Observed, Query
from revenant.pulse.record import PropertyResult, ReplaySummary, Status, property_result

if TYPE_CHECKING:
    from revenant.pulse.target import PulseContext

FIXED_REASONS = ("error", "older_era")
LATER_REASONS = ("other_header", "no_donor", "out_of_coverage", "self")

# PL6 row of the design's Property table (properties.SPECS reuses it; this module stays free
# of Hypothesis).
PL6_ID = "PL6"
PL6_TITLE = "Archive replay"
PL6_CITES = ("Gen 1.1–1.3, 3.1, 4.7, 5.2", "F15, F16")
MIN_REPLAYS = 5  # Req 5.4: fewer Replay_Captures give PL6 Status `gap`


@dataclass(frozen=True)
class Classification:
    """Replay_Capture and Self_Capture keys (ascending) and the count of every reason."""

    replay_keys: list[str]
    self_keys: list[str]
    reasons: dict[str, int]


def replay_query(original: str) -> str:
    """The query of `original` with `&amp;` then `&amp` replaced by `&` (F15); no unescape."""
    return urlsplit(original).query.replace("&amp;", "&").replace("&amp", "&")


def _query(original: str) -> Query:
    pairs = []
    for part in replay_query(original).split("&"):
        if part:
            name, _, value = part.partition("=")
            pairs.append((name, value))
    return Query(tuple(pairs))


# Exactly the strings strptime("%Y-%m-%d") accepts with 4-2-2 digits; date() rejects 2015-02-30
# like strptime does. Not date.fromisoformat: on 3.12 it also accepts "20160106".
_ISO_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def _row_date(text: str, fmt: str) -> date:
    """One Row_Date: a fast path for ISO_FORMAT, else datetime.strptime (same results)."""
    if fmt == ISO_FORMAT:
        m = _ISO_DATE.fullmatch(text)
        if m is not None:
            return date(int(m[1]), int(m[2]), int(m[3]))
    return datetime.strptime(text, fmt).date()


def _row_dates(rows: Sequence[str], fmt: str) -> list[date]:
    return [_row_date(row.split(",", 1)[0], fmt) for row in rows]


def _is_self(oracle: Oracle, entry: IndexEntry) -> bool:
    return any(
        d.entry.host == entry.host and d.entry.served_timestamp == entry.served_timestamp
        for _, d in sorted(oracle.donors.items())
    )


def _reason(oracle: Oracle, entry: IndexEntry, evidence_root: Path) -> str | None:
    """The first matching reason of Req 5.1, or None for a Replay_Capture."""
    if entry.kind != "data":
        return "error"
    path = evidence_root / entry.path
    body = parse_body(path.read_bytes(), path)
    if body.header in oracle.older_headers:
        return "older_era"
    query = _query(entry.original)
    g = query.get("g")
    if g and g != DAILY:
        return f"interval_{g}"
    if body.header != oracle.header:
        return "other_header"
    donor = donor_for(oracle, query.get("s"))
    if donor is None:
        return "no_donor"
    dates = _row_dates(body.rows, oracle.row_date_format)
    if (
        not dates
        or min(dates) < date.fromisoformat(donor.entry.first_date)
        or max(dates) > date.fromisoformat(donor.entry.last_date)
    ):
        return "out_of_coverage"
    if _is_self(oracle, entry):
        return "self"
    return None


def classify(oracle: Oracle, index: Index, evidence_root: Path) -> Classification:
    """Classify every Evidence_Index entry (Req 5.1); no Unfit_Capture filter (Req 5.6)."""
    found: dict[str, str | None] = {
        key: _reason(oracle, index.entries[key], evidence_root) for key in sorted(index.entries)
    }
    seen = {r[len("interval_") :] for r in found.values() if r and r.startswith("interval_")}
    intervals = [f"interval_{g}" for g in sorted(seen | set(oracle.g_values))]
    reasons = dict.fromkeys((*FIXED_REASONS, *intervals, *LATER_REASONS), 0)
    for reason in found.values():
        if reason is not None:
            reasons[reason] += 1
    return Classification(
        replay_keys=[k for k, r in found.items() if r is None],
        self_keys=[k for k, r in found.items() if r == "self"],
        reasons=reasons,
    )


def judge_replay(
    archived_dates: Sequence[date],
    observed: Observed | None,
    *,
    row_date_format: str = ISO_FORMAT,
    request: str = "",
) -> Failure | None:
    """Req 5.2, 5.3: served Row_Dates no later than the archived newest equal the archived ones.

    `row_date_format` is the Oracle's Row_Date format; `request` fills `Failure.request`.
    """
    if observed is None:
        return Failure(request, "status 200", "no response")
    if observed.status != 200:
        return Failure(request, "status 200", f"status {observed.status}")
    try:
        rows = parse_body(observed.body, request or "<response>").rows
        served = _row_dates(rows, row_date_format)
    except (AutopsyError, ValueError) as exc:
        return Failure(request, f"Row_Dates in {row_date_format}", f"unparseable body: {exc}")
    newest = max(archived_dates, default=None)
    kept = [d for d in served if newest is not None and d <= newest]
    for i in range(max(len(archived_dates), len(kept))):
        want = archived_dates[i].isoformat() if i < len(archived_dates) else "no row"
        got = kept[i].isoformat() if i < len(kept) else "missing"
        if want != got:
            return Failure(request, f"row {i + 1}: {want}", f"row {i + 1}: {got}")
    return None


def _archived_dates(oracle: Oracle, entry: IndexEntry, evidence_root: Path) -> list[date]:
    """Row_Dates of the stored body's Data_Rows, in body order (Comment_Lines excluded, F16)."""
    path = evidence_root / entry.path
    return _row_dates(parse_body(path.read_bytes(), path).rows, oracle.row_date_format)


def run_pl6(ctx: PulseContext, classification: Classification) -> PropertyResult:
    """PL6 (Req 5.2-5.5): replay every Replay_Capture once, in ascending key order.

    Fewer than MIN_REPLAYS Replay_Captures give `gap` with no request sent (Req 5.4).
    `--examples` is ignored. The first failing capture is the counterexample; its
    Evidence_Index key leads `expected` (Req 5.3).
    """
    start = ctx.clock()
    keys = sorted(classification.replay_keys)
    summary = ReplaySummary(
        text=f"replayed {len(keys)} of {len(ctx.index.entries)}",
        replay_keys=keys,
        self_keys=sorted(classification.self_keys),
        reasons=dict(classification.reasons),
    )
    if len(keys) < MIN_REPLAYS:
        return _pl6("gap", 0, ctx.elapsed_ms(start), summary)
    first: Failure | None = None
    for key in keys:
        entry = ctx.index.entries[key]
        archived = _archived_dates(ctx.oracle, entry, ctx.evidence_root)
        request = ctx.oracle.endpoint_path + "?" + replay_query(entry.original)
        observed = ctx.target.get(request, PL6_ID)
        failure = judge_replay(
            archived, observed, row_date_format=ctx.oracle.row_date_format, request=request
        )
        if failure is not None and first is None:
            first = replace(failure, expected=f"{key}: {failure.expected}")
    status: Status = "pass" if first is None else "fail"
    return _pl6(status, len(keys), ctx.elapsed_ms(start), summary, first)


def _pl6(
    status: Status,
    examples_run: int,
    elapsed_ms: int,
    summary: ReplaySummary,
    failure: Failure | None = None,
) -> PropertyResult:
    return property_result(
        PL6_ID, PL6_TITLE, PL6_CITES, status, examples_run, elapsed_ms, failure, summary
    )
