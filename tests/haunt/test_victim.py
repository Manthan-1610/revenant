"""Offline Victim run through Haunt (task 6.2): the real runner in Victim_Mode.

The real revenant (from a `tmp_path` copy of `crypt/yahoo-finance-ichart/`), the real mitmdump
and the real ystockquote Victim_Python run a byte-for-byte copy of `call_dead_api.py` placed in
`tmp_path`, so the Victim_Log lands under `tmp_path/evidence/` and the Haunt_Record under the
`tmp_path` crypt copy (Req 5.5). Only 127.0.0.1 is contacted: the Victim sends absolute-form
requests to the proxy, which answers them from the revenant (Req 5.4). Skipped when mitmproxy,
the built revenant or the Victim's venv is missing (Req 5.6).
"""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path

import pytest

from revenant.haunt import victim
from revenant.haunt.proxy import mitmdump_path, mitmproxy_available
from revenant.haunt.runner import HauntDeps, HauntLimits, haunt
from revenant.reanimate.check import free_port
from revenant.reanimate.scope import snapshot

REPO = Path(__file__).resolve().parents[2]
SLUG = "yahoo-finance-ichart"
SLUG_DIR = REPO / "crypt" / SLUG
REAL_RECORD = SLUG_DIR / "haunt.json"
VICTIM = "ystockquote"
VICTIM_DIR = REPO / "victims" / VICTIM
VICTIM_PYTHON = victim.victim_python(VICTIM_DIR)

pytestmark = pytest.mark.skipif(
    not mitmproxy_available()
    or not mitmdump_path().exists()
    or not (SLUG_DIR / "server.py").exists()
    or not VICTIM_PYTHON.exists(),
    reason=(
        "needs mitmproxy (pip install -e \".[haunt]\"), crypt/yahoo-finance-ichart/server.py "
        "and victims/ystockquote/.venv"
    ),
)


def _fingerprint(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def test_victim_alive_through_haunt(tmp_path: Path) -> None:
    """Req 4.3-4.6, 5.1, 5.4, 5.5: the unmodified Victim comes back ALIVE through Haunt."""
    script = tmp_path / "call_dead_api.py"
    shutil.copyfile(VICTIM_DIR / "call_dead_api.py", script)
    assert script.read_bytes() == (VICTIM_DIR / "call_dead_api.py").read_bytes()
    crypt = tmp_path / "crypt"
    shutil.copytree(
        SLUG_DIR, crypt / SLUG, ignore=shutil.ignore_patterns("__pycache__", "haunt.json")
    )

    victims_before = snapshot(REPO / "victims")
    real_record_before = _fingerprint(REAL_RECORD)

    deps = HauntDeps(
        repo_root=REPO,
        crypt_dir=crypt,
        victim_script=script,
        victim_python=VICTIM_PYTHON,
        print_line=lambda _line: None,
        print_error=lambda _line: None,
        limits=HauntLimits(listen=15.0),
    )
    started = time.monotonic()
    outcome = haunt(SLUG, free_port(), VICTIM, deps)
    elapsed = time.monotonic() - started

    output = "\n".join(outcome.lines)
    assert outcome.code == 0, output
    assert f"victim {VICTIM} ALIVE through Haunt ({SLUG})" in outcome.lines
    assert any(line.startswith("[ALIVE] ystockquote.get_historical_prices") for line in outcome.lines)
    assert any(line.startswith(f"HAUNT ichart.yahoo.com -> {SLUG}  200") for line in outcome.lines)

    alive_logs = sorted((tmp_path / "evidence").glob("*-alive.json"))
    assert len(alive_logs) == 1
    log = json.loads(alive_logs[0].read_text(encoding="utf-8"))
    assert log["status"] == "ALIVE"
    assert log["rows"] == 5
    assert log["library_unmodified"] is True

    record = json.loads((crypt / SLUG / "haunt.json").read_text(encoding="utf-8"))
    assert record["status"] == "alive"
    assert record["slug"] == SLUG
    assert record["victim"] == VICTIM
    assert record["victim_exit_code"] == 0
    assert record["victim_log"] == f"evidence/{alive_logs[0].name}"
    assert any(r["slug"] == SLUG and r["status"] == 200 for r in record["requests"])
    assert not list((crypt / SLUG).glob("*.tmp"))

    assert snapshot(REPO / "victims") == victims_before
    assert _fingerprint(REAL_RECORD) == real_record_before
    print(f"Victim_Mode run took {elapsed:.1f} s")
