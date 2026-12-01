"""Build the Graveyard_Document from committed files (graveyard spec, Requirement 2).

`build_graveyard(root)` reads exactly nine committed files under `root` and nothing else: no
network, no other file. Every model forbids extra fields, so only whitelisted values can reach
the public page (Req 2.9).
"""

from __future__ import annotations

import json
import tomllib
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

SLUG = "yahoo-finance-ichart"
TOMBSTONE = f"tombstones/{SLUG}.toml"
EVIDENCE_INDEX = f"evidence/{SLUG}/index.json"
CRYPT = f"crypt/{SLUG}"
CONTRACT = f"{CRYPT}/contract.json"
REANIMATE = f"{CRYPT}/reanimate.json"
PULSE = f"{CRYPT}/pulse.json"
HAUNT = f"{CRYPT}/haunt.json"
DONOR_INDEX = f"{CRYPT}/donor/index.json"
VICTIM_EVIDENCE = "victims/ystockquote/evidence"

MAX_BEATS = 300
VICTIM_FIELDS = (
    "status",
    "call",
    "library",
    "library_unmodified",
    "rows",
    "sample",
    "error",
    "ran_at_utc",
)

# Any of these, raised while reading or parsing one file, means that file is missing or unparseable.
# json/toml/unicode decode errors and pydantic ValidationError are all ValueError subclasses.
_PARSE_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError)


class GraveyardError(Exception):
    """A Req 2.1 input is missing or unparseable; the message names it relative to `root`."""

    def __init__(self, path_rel: str, reason: str) -> None:
        self.path_rel = path_rel
        self.reason = reason
        super().__init__(f"{path_rel}: {reason}")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TombstoneView(_Model):
    name: str
    died: str
    hosts: list[str]
    donor_symbols: list[str]
    donor_cover: list[str]


class ExhumeView(_Model):
    captures: int
    hosts: int
    by_kind: dict[str, int]
    per_host: dict[str, int]
    oldest: str
    newest: str


class AutopsyView(_Model):
    documented_parameters: int
    quirks: list[str]


class ReanimateView(_Model):
    kiro_version: str
    build_seconds: int
    checks_passed: int
    checks_total: int
    check_names: list[str]


class PropertyView(_Model):
    id: str
    title: str
    status: str


class BeatView(_Model):
    property: str
    status_code: int | None
    ms: int = Field(ge=0)


class PulseView(_Model):
    overall: str
    gaps: list[str]
    properties: list[PropertyView]
    replay_text: str
    beats: list[BeatView]


class VictimLogView(_Model):
    status: str | None = None
    call: str | None = None
    library: str | None = None
    library_unmodified: bool | None = None
    rows: int | None = None
    sample: dict[str, dict[str, str]] | None = None
    error: str | None = None
    ran_at_utc: str | None = None


class HauntView(_Model):
    status: str
    dead: VictimLogView
    alive: VictimLogView


class DonorRange(_Model):
    first_date: str
    last_date: str


class Graveyard(_Model):
    tombstone: TombstoneView
    exhume: ExhumeView
    autopsy: AutopsyView
    reanimate: ReanimateView
    pulse: PulseView
    haunt: HauntView
    donors: dict[str, DonorRange]


def _load[T](root: Path, rel: str, parser: Callable[[bytes], T]) -> T:
    """Read `root/rel` and parse it; any read or parse failure becomes a GraveyardError."""
    try:
        data = (root / rel).read_bytes()
    except OSError as exc:
        raise GraveyardError(rel, f"cannot read ({exc.__class__.__name__})") from exc
    try:
        return parser(data)
    except _PARSE_ERRORS as exc:
        raise GraveyardError(rel, f"cannot parse ({exc.__class__.__name__}: {exc})") from exc


def _json(data: bytes) -> Any:
    return json.loads(data.decode("utf-8"))


def _first_line(text: str) -> str:
    lines = text.splitlines()
    return lines[0] if lines else ""


def victim_log_view(raw: dict[str, Any]) -> VictimLogView:
    """Keep only the eight whitelisted victim-log fields (Req 2.8, 2.9); absent ones are None."""
    fields = {key: raw.get(key) for key in VICTIM_FIELDS}
    if isinstance(fields["error"], str):
        fields["error"] = _first_line(fields["error"])
    return VictimLogView(**fields)


def _iso_date(timestamp: str) -> str:
    digits = timestamp[:8]
    if len(digits) != 8 or not digits.isdigit():
        raise ValueError(f"bad served_timestamp {timestamp!r}")
    return f"{digits[:4]}-{digits[4:6]}-{digits[6:]}"


def _tombstone(data: bytes) -> TombstoneView:
    toml = tomllib.loads(data.decode("utf-8"))
    return TombstoneView(
        name=toml["name"],
        died=toml["died"],
        hosts=toml["hosts"],
        donor_symbols=toml["donor_symbols"],
        donor_cover=toml["donor_cover"],
    )


def _exhume(data: bytes) -> ExhumeView:
    entries = list(_json(data)["entries"].values())
    if not entries:
        raise ValueError("no entries")
    dates = sorted(_iso_date(entry["served_timestamp"]) for entry in entries)
    per_host = Counter(entry["host"] for entry in entries)
    by_kind = Counter(entry["kind"] for entry in entries)
    return ExhumeView(
        captures=len(entries),
        hosts=len(per_host),
        by_kind=dict(sorted(by_kind.items())),
        per_host=dict(sorted(per_host.items())),
        oldest=dates[0],
        newest=dates[-1],
    )


def _autopsy(data: bytes) -> AutopsyView:
    contract = _json(data)
    documented = sum(1 for param in contract["parameters"] if param["documented"] is True)
    rows = contract["row_order"]
    conditions = (
        ("months are 0-indexed", contract["months"]["indexing"] == "0-indexed"),
        ("rows newest first", rows["descending"]["count"] > 0 and rows["ascending"]["count"] == 0),
        ("trailing server comment line", contract["comments"]["total"] > 0),
        ("header-only body is valid", contract["header_only"]["count"] > 0),
    )
    return AutopsyView(
        documented_parameters=documented,
        quirks=[label for label, holds in conditions if holds],
    )


def _reanimate(data: bytes) -> ReanimateView:
    run = _json(data)
    started = datetime.fromisoformat(run["started_at"])
    ended = datetime.fromisoformat(run["ended_at"])
    checks: dict[str, Any] = run["checks"]
    return ReanimateView(
        kiro_version=run["kiro_version"],
        build_seconds=int((ended - started).total_seconds()),
        checks_passed=sum(1 for check in checks.values() if check["result"] == "pass"),
        checks_total=len(checks),
        check_names=sorted(checks),
    )


def _pulse(data: bytes) -> PulseView:
    pulse = _json(data)
    properties = pulse["properties"]
    pl6 = next(prop for prop in properties if prop["id"] == "PL6")
    return PulseView(
        overall=pulse["overall"],
        gaps=pulse["gaps"],
        properties=[
            PropertyView(id=prop["id"], title=prop["title"], status=prop["status"])
            for prop in properties
        ],
        replay_text=pl6["replay"]["text"],
        beats=[BeatView(**beat) for beat in pulse["beats"][:MAX_BEATS]],
    )


def _donors(data: bytes) -> dict[str, DonorRange]:
    entries: dict[str, Any] = _json(data)["entries"]
    return {
        symbol: DonorRange(first_date=entry["first_date"], last_date=entry["last_date"])
        for symbol, entry in entries.items()
    }


def _victim(data: bytes) -> VictimLogView:
    raw = _json(data)
    if not isinstance(raw, dict):
        raise TypeError("victim log is not a JSON object")
    return victim_log_view(raw)


def _dead_log_rel(root: Path) -> str:
    names = sorted(path.name for path in (root / VICTIM_EVIDENCE).glob("*-dead.json"))
    if not names:
        raise GraveyardError(f"{VICTIM_EVIDENCE}/*-dead.json", "no dead victim log found")
    return f"{VICTIM_EVIDENCE}/{names[-1]}"


def build_graveyard(root: Path) -> Graveyard:
    """Build the Graveyard_Document from the nine Req 2.1 files under `root` (Req 2.1-2.10)."""
    tombstone = _load(root, TOMBSTONE, _tombstone)
    exhume = _load(root, EVIDENCE_INDEX, _exhume)
    autopsy = _load(root, CONTRACT, _autopsy)
    reanimate = _load(root, REANIMATE, _reanimate)
    pulse = _load(root, PULSE, _pulse)
    haunt = _load(root, HAUNT, _json)
    donors = _load(root, DONOR_INDEX, _donors)

    try:
        haunt_status = haunt["status"]
        alive_rel = haunt.get("victim_log")
    except (KeyError, AttributeError) as exc:
        raise GraveyardError(HAUNT, f"cannot parse ({exc.__class__.__name__}: {exc})") from exc
    if not isinstance(alive_rel, str) or not alive_rel:
        raise GraveyardError(HAUNT, "no victim_log")
    alive = _load(root, alive_rel, _victim)
    dead_rel = _dead_log_rel(root)
    dead = _load(root, dead_rel, _victim)

    try:
        haunt_view = HauntView(status=haunt_status, dead=dead, alive=alive)
    except ValueError as exc:
        raise GraveyardError(HAUNT, f"cannot parse ({exc.__class__.__name__}: {exc})") from exc

    return Graveyard(
        tombstone=tombstone,
        exhume=exhume,
        autopsy=autopsy,
        reanimate=reanimate,
        pulse=pulse,
        haunt=haunt_view,
        donors=donors,
    )
