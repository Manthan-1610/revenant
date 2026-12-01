"""In-process sanity checks of the Mutant_Server ASGI app (task 7.1); the runner tests are 7.2."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.pulse.fixtures.defects import CRYPT

pytestmark = pytest.mark.skipif(
    not (CRYPT / "server.py").is_file(), reason="crypt/yahoo-finance-ichart/server.py not built"
)

DEMO = "/table.csv?s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv"


def client(defect: str, log: Path | None = None) -> TestClient:
    from tests.pulse.fixtures.mutant import build_app

    return TestClient(build_app(defect, str(log) if log else None))


def test_none_passes_through_and_logs_raw_target(tmp_path: Path) -> None:
    from tests.pulse.fixtures.mutant import load_revenant

    log = tmp_path / "targets.log"
    got = client("none", log).get(DEMO)
    want = TestClient(load_revenant()).get(DEMO)
    assert (got.status_code, got.content, got.headers.items()) == (
        want.status_code,
        want.content,
        want.headers.items(),
    )
    client("none", log).get("/table.csv?s=MSFT")
    assert log.read_bytes() == DEMO.encode() + b"\n/table.csv?s=MSFT\n"


def test_response_defect_keeps_headers_in_order() -> None:
    plain = client("none").get(DEMO)
    mutated = client("oldest_first").get(DEMO)
    lines = plain.content.splitlines()
    assert mutated.content.splitlines() == [lines[0], *lines[:0:-1]]
    assert [n for n, _ in mutated.headers.items()] == [n for n, _ in plain.headers.items()]
    assert mutated.headers["content-length"] == str(len(mutated.content))
    assert mutated.headers.get_list("x-revenant-donor") == plain.headers.get_list(
        "x-revenant-donor"
    )


def test_one_indexed_months_rewrites_request() -> None:
    shifted = client("one_indexed_months").get(DEMO.replace("a=0", "a=1").replace("d=0", "d=1"))
    assert shifted.content == client("none").get(DEMO).content


def test_unknown_200_answers_header_only() -> None:
    got = client("unknown_200").get("/table.csv?s=NOPE")
    assert got.status_code == 200
    assert got.headers["content-type"].startswith("text/csv")
    assert got.headers.get_list("x-revenant-donor") == ["none"]
    assert got.content == b"Date,Open,High,Low,Close,Volume,Adj Close\n"
    assert got.headers["content-length"] == str(len(got.content))


def test_unknown_defect_is_rejected() -> None:
    from tests.pulse.fixtures.mutant import Mutant, load_revenant

    with pytest.raises(ValueError, match="MUTANT_DEFECT"):
        Mutant(load_revenant(), "bogus")
