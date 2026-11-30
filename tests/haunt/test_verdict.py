"""Example tests for the Victim helpers and the Alive_Verdict (Req 1.5, 3.5, 4.3, 4.4, 4.7)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from revenant.haunt.events import UNROUTED, HauntEvent, TimedEvent
from revenant.haunt.routing import RoutingTable
from revenant.haunt.victim import (
    COND_EXIT,
    COND_LOG_ALIVE,
    COND_NEW_LOG,
    COND_RELAYED_200,
    COND_ROUTED_URL,
    VictimResult,
    new_alive_logs,
    run_victim,
    snapshot,
    valid_name,
    verdict,
    victim_env,
)

SLUG = "yahoo-finance-ichart"
TABLE = RoutingTable(
    slug=SLUG,
    hosts=frozenset(
        {"ichart.yahoo.com", "ichart.finance.yahoo.com", "real-chart.finance.yahoo.com"}
    ),
)
WINDOW = (10.0, 20.0)
URL = "http://ichart.yahoo.com/table.csv?s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv"


def _result(exit_code: int | None = 0, timed_out: bool = False) -> VictimResult:
    return VictimResult(
        exit_code=exit_code, timed_out=timed_out, stdout="", stderr="", started=10.0, ended=20.0
    )


def _log(**overrides: object) -> dict[str, object]:
    log: dict[str, object] = {"status": "ALIVE", "library_unmodified": True, "urls_called": [URL]}
    log.update(overrides)
    return log


def _event(status: int = 200, slug: str = SLUG, received: float = 15.0) -> TimedEvent:
    return TimedEvent(
        HauntEvent(host="ichart.yahoo.com", slug=slug, status=status, bytes=390), received
    )


# --- verdict: the passing case and one example per failed condition ----------------------


def test_all_conditions_hold_gives_alive_verdict() -> None:
    assert verdict(_result(), _log(), [_event()], TABLE, WINDOW) == []


@pytest.mark.parametrize(
    "result",
    [_result(exit_code=1), _result(exit_code=None, timed_out=True)],
    ids=["nonzero-exit", "terminated"],
)
def test_exit_condition_fails(result: VictimResult) -> None:
    assert verdict(result, _log(), [_event()], TABLE, WINDOW) == [COND_EXIT]


def test_no_new_alive_log_fails_the_log_conditions() -> None:
    assert verdict(_result(), None, [_event()], TABLE, WINDOW) == [
        COND_NEW_LOG,
        COND_LOG_ALIVE,
        COND_ROUTED_URL,
    ]


@pytest.mark.parametrize(
    "log",
    [
        _log(status="DEAD"),
        _log(library_unmodified=False),
        {"status": "ALIVE", "urls_called": [URL]},  # library_unmodified missing
        _log(library_unmodified="true"),  # a string is not the JSON value true
    ],
    ids=["dead", "modified", "missing-flag", "string-flag"],
)
def test_log_alive_condition_fails(log: dict[str, object]) -> None:
    assert verdict(_result(), log, [_event()], TABLE, WINDOW) == [COND_LOG_ALIVE]


@pytest.mark.parametrize(
    "urls",
    [[], ["http://nohost.invalid/table.csv"], ["not a url"], None],
    ids=["empty", "unrouted", "garbage", "missing"],
)
def test_routed_url_condition_fails(urls: list[str] | None) -> None:
    log = (
        _log(urls_called=urls)
        if urls is not None
        else {"status": "ALIVE", "library_unmodified": True}
    )
    assert verdict(_result(), log, [_event()], TABLE, WINDOW) == [COND_ROUTED_URL]


def test_routed_url_matches_case_and_port() -> None:
    log = _log(urls_called=["http://ICHART.Finance.Yahoo.com:80/table.csv?s=IBM"])
    assert verdict(_result(), log, [_event()], TABLE, WINDOW) == []


@pytest.mark.parametrize(
    "events",
    [
        [],
        [_event(status=404)],
        [_event(slug=UNROUTED)],
        [_event(received=9.9), _event(received=20.1)],  # outside the Victim's window
    ],
    ids=["none", "non-200", "unrouted", "outside-window"],
)
def test_relayed_200_condition_fails(events: list[TimedEvent]) -> None:
    assert verdict(_result(), _log(), events, TABLE, WINDOW) == [COND_RELAYED_200]


def test_every_failed_condition_is_named_once() -> None:
    failed = verdict(_result(exit_code=None, timed_out=True), None, [], TABLE, WINDOW)
    assert failed == [COND_EXIT, COND_NEW_LOG, COND_LOG_ALIVE, COND_ROUTED_URL, COND_RELAYED_200]


# --- valid_name ------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["", ".", "..", "a/b", "a b", "a\\b", "ystock\u00e9"])
def test_valid_name_rejects(name: str) -> None:
    assert not valid_name(name)


@pytest.mark.parametrize("name", ["ystockquote", "pandas-datareader_0.2.x", "a..b"])
def test_valid_name_accepts(name: str) -> None:
    assert valid_name(name)


# --- victim_env ------------------------------------------------------------------------


def test_victim_env_sets_proxy_pair_and_drops_no_proxy() -> None:
    base = {
        "PATH": "/bin",
        "NO_PROXY": "*",
        "no_proxy": "localhost",
        "HTTP_PROXY": "http://old:1",
    }
    before = dict(base)
    env = victim_env(base, "http://127.0.0.1:8080")
    assert env == {
        "PATH": "/bin",
        "HTTP_PROXY": "http://127.0.0.1:8080",
        "http_proxy": "http://127.0.0.1:8080",
    }
    assert base == before  # the input mapping is not modified


# --- snapshot / new_alive_logs ---------------------------------------------------------


def test_new_alive_logs_lists_only_new_alive_files(tmp_path: Path) -> None:
    (tmp_path / "20160101-000000-alive.json").write_text("{}")
    before = snapshot(tmp_path)
    (tmp_path / "20260101-000000-dead.json").write_text("{}")
    (tmp_path / "20260101-000001-alive.json").write_text("{}")
    assert new_alive_logs(before, tmp_path) == [tmp_path / "20260101-000001-alive.json"]


def test_snapshot_of_missing_folder_is_empty(tmp_path: Path) -> None:
    assert snapshot(tmp_path / "missing") == set()


# --- run_victim: a sleeping stub is terminated and fails the verdict -------------------


def test_sleeping_victim_is_terminated_and_fails_verdict(tmp_path: Path) -> None:
    script = tmp_path / "sleep.py"
    script.write_text("import time\nprint('started', flush=True)\ntime.sleep(60)\n")
    result = run_victim(
        Path(sys.executable), script, tmp_path, dict(os.environ), timeout=0.5, stop_timeout=5.0
    )
    assert result.timed_out
    assert result.exit_code is None
    assert result.ended - result.started < 10
    assert "started" in result.stdout
    assert COND_EXIT in verdict(result, None, [], TABLE, (result.started, result.ended))


def test_victim_output_is_captured(tmp_path: Path) -> None:
    script = tmp_path / "ok.py"
    script.write_text("import sys\nprint('[ALIVE] x')\nprint('oops', file=sys.stderr)\n")
    result = run_victim(Path(sys.executable), script, tmp_path, dict(os.environ))
    assert (result.exit_code, result.timed_out) == (0, False)
    assert "[ALIVE] x" in result.stdout
    assert "oops" in result.stderr
