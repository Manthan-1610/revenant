"""Example tests for the Haunt_Record (Req 5.1, 5.2, 5.3)."""

from __future__ import annotations

import json
from pathlib import Path

from revenant.haunt.events import UNROUTED, HauntEvent
from revenant.haunt.record import RECORD_NAME, HauntRecord, write_record
from revenant.reanimate.redact import Redactor

SLUG = "yahoo-finance-ichart"
FAKE_KEY = "ksk-fake-0123456789abcdef"
HOME = r"C:\Users\ghost"
# The native spelling reaches the file JSON-escaped (`C:\\Users\\ghost`), covering that form too.
HOME_SPELLINGS = [
    r"C:\Users\ghost",
    "C:/Users/ghost",
    "c:/Users/ghost",  # lower-case drive letter
    "C%3A%5CUsers%5Cghost",
    "c%3a/Users/ghost",
]


def _record(**overrides: object) -> HauntRecord:
    fields: dict[str, object] = {
        "slug": SLUG,
        "victim": "ystockquote",
        "status": "alive",
        "victim_exit_code": 0,
        "victim_log": "victims/ystockquote/evidence/20261120-101500-alive.json",
        "urls_called": [
            "http://ichart.yahoo.com/table.csv?s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv"
        ],
        "requests": [
            HauntEvent(host="ichart.yahoo.com", slug=SLUG, status=200, bytes=390),
            HauntEvent(host="nohost.invalid", slug=UNROUTED, status=502, bytes=36),
        ],
        "started_at": "2026-11-20T10:15:00Z",
        "ended_at": "2026-11-20T10:15:03Z",
    }
    fields.update(overrides)
    return HauntRecord.model_validate(fields)


def test_record_holds_every_field(tmp_path: Path) -> None:
    path = write_record(_record(), tmp_path, Redactor(None, HOME))
    assert path == tmp_path / RECORD_NAME
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data == {
        "slug": SLUG,
        "victim": "ystockquote",
        "status": "alive",
        "victim_exit_code": 0,
        "victim_log": "victims/ystockquote/evidence/20261120-101500-alive.json",
        "urls_called": [
            "http://ichart.yahoo.com/table.csv?s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv"
        ],
        "requests": [
            {"host": "ichart.yahoo.com", "slug": SLUG, "status": 200, "bytes": 390},
            {"host": "nohost.invalid", "slug": UNROUTED, "status": 502, "bytes": 36},
        ],
        "started_at": "2026-11-20T10:15:00Z",
        "ended_at": "2026-11-20T10:15:03Z",
    }
    assert "\\" not in data["victim_log"]


def test_dead_record_allows_nulls_and_empty_lists(tmp_path: Path) -> None:
    record = _record(
        status="dead", victim_exit_code=None, victim_log=None, urls_called=[], requests=[]
    )
    data = json.loads(write_record(record, tmp_path, Redactor(None, HOME)).read_text("utf-8"))
    assert data["status"] == "dead"
    assert data["victim_exit_code"] is None
    assert data["victim_log"] is None
    assert data["urls_called"] == [] and data["requests"] == []


def test_record_redacts_key_email_and_home_in_every_spelling(tmp_path: Path) -> None:
    secrets = [FAKE_KEY, "ghost@example.com", *HOME_SPELLINGS]
    urls = [f"http://ichart.yahoo.com/table.csv?s={s}" for s in secrets]
    record = _record(urls_called=urls, victim=f"{HOME}\\x")
    text = write_record(record, tmp_path, Redactor(FAKE_KEY, HOME)).read_text(encoding="utf-8")
    assert FAKE_KEY not in text
    assert "ghost@example.com" not in text
    assert "ghost" not in text.lower()  # no Home_Path spelling survives
    assert "[REDACTED]" in text
    json.loads(text)  # still valid JSON


def test_replace_leaves_no_temp_file(tmp_path: Path) -> None:
    (tmp_path / RECORD_NAME).write_text("old", encoding="utf-8")
    (tmp_path / "server.py").write_text("# untouched", encoding="utf-8")
    write_record(_record(), tmp_path, Redactor(None, HOME))
    assert sorted(p.name for p in tmp_path.iterdir()) == [RECORD_NAME, "server.py"]
    assert json.loads((tmp_path / RECORD_NAME).read_text(encoding="utf-8"))["slug"] == SLUG
    assert (tmp_path / "server.py").read_text(encoding="utf-8") == "# untouched"
