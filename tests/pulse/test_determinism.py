"""Determinism of the Pulse_Runner (Req 7.1, 7.2; design D1).

In-process: two `runner.pulse()` runs with the same seed against the same in-memory Target
(`httpx.MockTransport` over a responder from `defects.py`) send the same requests, give the same
Statuses and write the same record apart from the time fields. No network (Req 8.7); the runs
write into a `tmp_path` copy of the inputs, never the committed Pulse_Record.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import httpx
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from revenant.pulse.query import Query
from revenant.pulse.record import PULSE_FILE
from revenant.pulse.runner import PulseDeps, pulse
from tests.pulse.fixtures.defects import REPO, SLUG, committed_oracle, respond

URL = "http://127.0.0.1:1"  # never contacted: every request goes to the MockTransport
EXAMPLES = 5
RESPONDERS = ("none", "dropped_row", "fixed6_prices")  # `none` is the reference responder
TIME_FIELDS = ("started_at", "ended_at")


@pytest.fixture(scope="module")
def root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One copy of the inputs for the module: tombstones/, crypt/<slug>/, evidence/<slug>/."""
    base = tmp_path_factory.mktemp("p11-root")
    shutil.copytree(REPO / "tombstones", base / "tombstones")
    shutil.copytree(
        REPO / "crypt" / SLUG,
        base / "crypt" / SLUG,
        ignore=shutil.ignore_patterns("__pycache__", PULSE_FILE),
    )
    shutil.copytree(
        REPO / "evidence" / SLUG, base / "evidence" / SLUG, ignore=shutil.ignore_patterns("cdx")
    )
    return base


def _query(raw: bytes) -> Query:
    pairs = []
    for part in raw.decode("ascii").split("&"):
        if part:
            name, _, value = part.partition("=")
            pairs.append((name, value))
    return Query(tuple(pairs))


def _transport(defect: str) -> httpx.MockTransport:
    responder = respond(committed_oracle(), defect)

    def handler(request: httpx.Request) -> httpx.Response:
        observed = responder(_query(request.url.query))
        return httpx.Response(observed.status, headers=observed.headers, content=observed.body)

    return httpx.MockTransport(handler)


def _without_times(record: dict[str, Any]) -> dict[str, Any]:
    """The record minus `started_at`, `ended_at`, every `elapsed_ms` and every Beat `ms`."""
    out = {k: v for k, v in record.items() if k not in TIME_FIELDS}
    out["properties"] = [
        {k: v for k, v in p.items() if k != "elapsed_ms"} for p in record["properties"]
    ]
    out["beats"] = [{k: v for k, v in b.items() if k != "ms"} for b in record["beats"]]
    return out


def _run(root: Path, defect: str, seed: int) -> tuple[int, list[tuple[str, str]], dict[str, Any]]:
    sent: list[tuple[str, str]] = []
    deps = PulseDeps(
        root=root,
        transport=_transport(defect),
        on_send=lambda prop, target: sent.append((prop, target)),
    )
    outcome = pulse(SLUG, URL, EXAMPLES, seed, deps)
    assert outcome.errors == [], outcome.errors
    record = json.loads((root / "crypt" / SLUG / PULSE_FILE).read_bytes())
    return outcome.code, sent, record


# Feature: pulse, Property 11 (P11): A fixed seed gives the same run
# The runner calls Hypothesis as a library inside this test, so the outer test suppresses
# `nested_given` (Hypothesis' own advice); the inner run's settings are the runner's own.
@settings(max_examples=10, deadline=None, suppress_health_check=[HealthCheck.nested_given])
@given(seed=st.integers(min_value=0, max_value=2**32 - 1), defect=st.sampled_from(RESPONDERS))
def test_fixed_seed_gives_the_same_run(root: Path, seed: int, defect: str) -> None:
    """**Validates: Requirements 7.1, 7.2**"""
    code1, sent1, rec1 = _run(root, defect, seed)
    code2, sent2, rec2 = _run(root, defect, seed)
    assert rec1["seed"] == rec2["seed"] == seed
    assert rec1["examples"] == EXAMPLES
    assert sent1 == sent2
    assert code1 == code2
    assert [p["status"] for p in rec1["properties"]] == [p["status"] for p in rec2["properties"]]
    assert _without_times(rec1) == _without_times(rec2)
    if defect == "none":
        assert rec1["overall"] == "alive" and code1 == 0
