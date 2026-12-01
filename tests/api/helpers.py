"""Shared helpers for the graveyard tests (tests/api/)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]

ALIVE_LOG = "victims/ystockquote/evidence/2026-11-30T075705Z-alive.json"
DEAD_LOG = "victims/ystockquote/evidence/2026-12-01T003401Z-dead.json"

# The nine files build_graveyard reads (graveyard Req 2.1), root-relative with forward slashes.
GRAVEYARD_INPUTS = (
    "tombstones/yahoo-finance-ichart.toml",
    "evidence/yahoo-finance-ichart/index.json",
    "crypt/yahoo-finance-ichart/contract.json",
    "crypt/yahoo-finance-ichart/reanimate.json",
    "crypt/yahoo-finance-ichart/pulse.json",
    "crypt/yahoo-finance-ichart/haunt.json",
    "crypt/yahoo-finance-ichart/donor/index.json",
    ALIVE_LOG,
    DEAD_LOG,
)


def copy_graveyard_inputs(dest: Path, src: Path = REPO) -> Path:
    """Copy the nine Req 2.1 files from `src` into `dest`, keeping their relative paths."""
    for rel in GRAVEYARD_INPUTS:
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / rel, target)
    return dest


def _private_reason(text: str) -> str | None:
    if "Users" in text:
        return "contains 'Users'"
    if ":\\" in text:
        return "contains ':\\'"
    if "traceback" in text.lower():
        return "contains 'traceback'"
    return None


def assert_no_private_data(obj: Any, where: str = "$") -> None:
    """Req 2.12: no key or string value at any depth holds `Users`, `:\\` or `traceback` (any case)."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(key, str):
                reason = _private_reason(key)
                assert reason is None, f"key {key!r} at {where} {reason}"
            assert_no_private_data(value, f"{where}.{key}")
    elif isinstance(obj, list | tuple):
        for index, value in enumerate(obj):
            assert_no_private_data(value, f"{where}[{index}]")
    elif isinstance(obj, str):
        reason = _private_reason(obj)
        assert reason is None, f"value at {where} {reason}: {obj[:80]!r}"
