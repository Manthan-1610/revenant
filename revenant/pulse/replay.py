"""PL6 Archive replay: classify the Evidence_Index and judge one replayed capture (Req 5).

Classification is pure apart from reading the stored capture bodies. Keys are visited in
ascending order and the reason counts are built in a fixed order (design D1).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit

from revenant.autopsy.body import ISO_FORMAT, parse_body
from revenant.autopsy.evidence import AutopsyError
from revenant.exhume.models import Index, IndexEntry
from revenant.pulse.oracle import DAILY, Oracle, donor_for
from revenant.pulse.query import Failure, Observed, Query

FIXED_REASONS = ("error", "older_era")
LATER_REASONS = ("other_header", "no_donor", "out_of_coverage", "self")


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


def _row_dates(rows: Sequence[str], fmt: str) -> list[date]:
    return [datetime.strptime(row.split(",", 1)[0], fmt).date() for row in rows]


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
