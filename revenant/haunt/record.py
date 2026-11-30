"""Haunt_Record `crypt/<slug>/haunt.json`, written only in Victim_Mode (Req 5.1-5.3)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from revenant.exhume.store import atomic_write
from revenant.haunt.events import HauntEvent

RECORD_NAME = "haunt.json"


class HauntRecord(BaseModel):
    """One judged Victim_Mode run. Holds no absolute path (Req 5.2)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    slug: str
    victim: str
    status: Literal["alive", "dead"]
    victim_exit_code: int | None  # None when the Victim never started or was terminated
    victim_log: str | None  # repo-relative, forward slashes
    urls_called: list[str]
    requests: list[HauntEvent]  # in answer order
    started_at: str  # ISO 8601 UTC with "Z"
    ended_at: str


def write_record(record: HauntRecord, slug_dir: Path, redactor: Callable[[str], str]) -> Path:
    """Redact the record's JSON and atomically replace `slug_dir/haunt.json` with it."""
    text = redactor(record.model_dump_json(indent=2)) + "\n"
    path = slug_dir / RECORD_NAME
    atomic_write(path, text.encode("utf-8"))
    return path
