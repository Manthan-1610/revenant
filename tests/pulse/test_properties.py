"""PL1 to PL8 against `HttpTarget` over `httpx.MockTransport` with the reference responder.

No network: every request goes to an in-memory transport (Req 8.7). The committed Oracle and
Evidence_Index are read only; nothing is written under `crypt/`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import httpx
import pytest

from revenant.exhume.models import Index
from revenant.pulse import judges
from revenant.pulse.engine import isolated_storage
from revenant.pulse.properties import SPECS
from revenant.pulse.query import Query, path_query
from revenant.pulse.record import PropertyResult
from revenant.pulse.replay import MIN_REPLAYS, classify
from revenant.pulse.target import HttpTarget, PulseContext, RunConfig
from tests.pulse.fixtures.defects import REPO, SLUG, Responder, committed_oracle, respond

SEED = 20261204
EXAMPLES = 10
BASE = "http://127.0.0.1:8000"
EVIDENCE_ROOT = REPO / "evidence" / SLUG
EVIDENCE_INDEX = Index.model_validate_json((EVIDENCE_ROOT / "index.json").read_bytes())
SPEC = {spec.id: spec for spec in SPECS}


@dataclass
class Run:
    results: dict[str, PropertyResult]
    sent: list[tuple[str, str]]


def _query(raw: bytes) -> Query:
    """The request's raw query as wire-spelled pairs, exactly as `Query.encode()` wrote it."""
    pairs = []
    for part in raw.decode("ascii").split("&"):
        if part:
            name, _, value = part.partition("=")
            pairs.append((name, value))
    return Query(tuple(pairs))


def _transport(responder: Responder) -> httpx.MockTransport:
    endpoint = committed_oracle().endpoint_path

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == endpoint
        observed = responder(_query(request.url.query))
        return httpx.Response(observed.status, headers=observed.headers, content=observed.body)

    return httpx.MockTransport(handler)


def _run(
    ids: list[str],
    months: Literal["roll", "cap"] = "roll",
    index: Index = EVIDENCE_INDEX,
) -> Run:
    oracle = committed_oracle()
    sent: list[tuple[str, str]] = []

    def on_send(prop: str, target: str) -> None:
        sent.append((prop, target))

    with (
        HttpTarget(
            BASE, transport=_transport(respond(oracle, months=months)), on_send=on_send
        ) as target,
        isolated_storage(),
    ):
        ctx = PulseContext(oracle, target, RunConfig(SEED, EXAMPLES), index, EVIDENCE_ROOT)
        results = {pid: SPEC[pid].run(ctx) for pid in ids}
    return Run(results, sent)


@pytest.fixture(scope="module")
def full_run() -> Run:
    """One run of PL1..PL8 for the whole module."""
    return _run([spec.id for spec in SPECS])


EXPECTED = {f"PL{n}": "pass" for n in range(1, 7)} | {"PL7": "gap", "PL8": "gap"}


def test_reference_passes_every_property(full_run: Run) -> None:
    """Req 6.2, 6.6, 7.1: PL1-PL6 pass; PL7 and PL8 are `gap` when the responder gives
    404 + `X-Revenant-Note` for other intervals and 404 for Lowercase_Variants."""
    statuses = {pid: r.status for pid, r in full_run.results.items()}
    assert statuses == EXPECTED
    assert all(r.counterexample is None for r in full_run.results.values())
    assert list(full_run.results) == [spec.id for spec in SPECS]
    for pid in ("PL1", "PL2", "PL3", "PL4", "PL5", "PL7", "PL8"):
        assert full_run.results[pid].examples_run > EXAMPLES // 2


def test_explicit_examples_are_sent(full_run: Run) -> None:
    """Design D3: month 12 (PL3), `s` absent and empty (PL5), one per non-`d` `g` (PL7)."""
    oracle = committed_oracle()
    assert ("PL3", path_query(oracle, judges.MONTH12)) in full_run.sent
    pl5 = [t for p, t in full_run.sent if p == "PL5"]
    assert any("s=" not in t for t in pl5) and any("?s=&" in t for t in pl5)
    pl7 = [t for p, t in full_run.sent if p == "PL7"]
    for g in oracle.g_values:
        assert any(f"&g={g}&" in t for t in pl7)


def test_pl6_replays_every_capture_once(full_run: Run) -> None:
    """Req 5.4, 5.5: `--examples` is ignored; each Replay_Capture is sent once."""
    pl6 = full_run.results["PL6"]
    replayed = [t for p, t in full_run.sent if p == "PL6"]
    assert pl6.replay is not None
    assert len(replayed) == pl6.examples_run == len(pl6.replay.replay_keys)
    assert pl6.replay.text == f"replayed {len(replayed)} of {len(EVIDENCE_INDEX.entries)}"


@pytest.mark.parametrize("months", ["roll", "cap"])
def test_month12_passes_under_both_readings(months: Literal["roll", "cap"]) -> None:
    """Req 4.4: the month-12 example passes when the Target caps or rolls months over."""
    oracle = committed_oracle()
    assert judges.judge_month12(oracle, respond(oracle, months=months)(judges.MONTH12)) is None
    run = _run(["PL3"], months=months)
    assert run.results["PL3"].status == "pass"
    assert ("PL3", path_query(oracle, judges.MONTH12)) in run.sent


def test_four_replays_give_gap_and_send_nothing() -> None:
    """Req 5.4: fewer than 5 Replay_Captures give PL6 `gap` with no replay request."""
    oracle = committed_oracle()
    keys = classify(oracle, EVIDENCE_INDEX, EVIDENCE_ROOT).replay_keys[:4]
    assert len(keys) == 4 < MIN_REPLAYS
    index = Index(slug=SLUG, entries={k: EVIDENCE_INDEX.entries[k] for k in keys})
    run = _run(["PL6"], index=index)
    pl6 = run.results["PL6"]
    assert pl6.status == "gap" and pl6.examples_run == 0
    assert pl6.replay is not None and pl6.replay.text == "replayed 4 of 4"
    assert run.sent == []
