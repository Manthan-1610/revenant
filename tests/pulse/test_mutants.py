"""Each Mutant_Server fails exactly the Properties of the Req 8.2 table (Req 8.1, 8.2, 8.6, 8.7).

One uvicorn process per defect (module-scoped, started once, stopped with `check.stop`), on
127.0.0.1 only; one Pulse_Runner run per defect (`--examples 20`, fixed seed) on a `tmp_path`
input copy, so the committed Pulse_Record is never written. Every assertion reads that run.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from revenant.pulse.record import PULSE_FILE
from revenant.pulse.runner import PulseDeps, PulseOutcome, pulse
from revenant.reanimate.check import base_url, free_port, stop, wait_ready
from tests.pulse.fixtures.defects import CRYPT, REPO, SLUG

pytestmark = pytest.mark.skipif(
    not (CRYPT / "server.py").is_file(), reason="crypt/yahoo-finance-ichart/server.py not built"
)

SEED = 20261204
EXAMPLES = 20
PL_IDS = [f"PL{n}" for n in range(1, 9)]
BASELINE = {**{f"PL{n}": "pass" for n in range(1, 7)}, "PL7": "gap", "PL8": "gap"}

# Req 8.2: defect -> (Properties that fail, Properties left unconstrained).
TABLE: dict[str, tuple[set[str], set[str]]] = {
    "oldest_first": ({"PL2", "PL6"}, set()),
    "one_indexed_months": ({"PL3", "PL6"}, {"PL1"}),
    "fixed6_prices": ({"PL4"}, set()),
    "unknown_200": ({"PL5"}, set()),
    "dropped_row": ({"PL3"}, set()),
    "wrong_header": ({"PL1"}, set()),
}


@pytest.fixture(scope="module")
def inputs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The runner's read-only inputs: tombstones, the slug's crypt and evidence (no `cdx/`)."""
    base = tmp_path_factory.mktemp("mutant-inputs")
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


@pytest.fixture(scope="module", params=list(TABLE))
def mutant(request: pytest.FixtureRequest) -> Iterator[tuple[str, str]]:
    """One Mutant_Server per defect, shared by every test of that defect; yields (defect, url)."""
    defect: str = request.param
    port = free_port()
    proc = subprocess.Popen(
        [
            sys.executable,
            "-B",
            "-m",
            "uvicorn",
            "tests.pulse.fixtures.mutant:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=REPO,
        env={**os.environ, "MUTANT_DEFECT": defect},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        wait_ready(proc, port)
        yield defect, base_url(port)
    finally:
        stop(proc)


@dataclass(frozen=True)
class MutantRun:
    defect: str
    outcome: PulseOutcome
    record: dict[str, Any]

    @property
    def statuses(self) -> dict[str, str]:
        return {p["id"]: p["status"] for p in self.record["properties"]}


@pytest.fixture(scope="module")
def run(
    mutant: tuple[str, str], inputs: Path, tmp_path_factory: pytest.TempPathFactory
) -> MutantRun:
    """One Pulse_Runner run against the defect's Mutant_Server on a fresh input copy."""
    defect, url = mutant
    root = Path(shutil.copytree(inputs, tmp_path_factory.mktemp(f"mutant-{defect}") / "root"))
    outcome = pulse(SLUG, url, EXAMPLES, SEED, PulseDeps(root=root))
    record = json.loads((root / "crypt" / SLUG / PULSE_FILE).read_bytes())
    return MutantRun(defect, outcome, record)


def _describe(run: MutantRun) -> str:
    return f"{run.defect}: {run.statuses} errors={run.outcome.errors} lines={run.outcome.lines}"


def test_statuses_follow_the_req_8_2_table(run: MutantRun) -> None:
    """Req 8.2: the defect fails exactly its Properties; every other one ends as baseline."""
    failing, unconstrained = TABLE[run.defect]
    statuses = run.statuses
    assert list(statuses) == PL_IDS
    for pid in PL_IDS:
        if pid in unconstrained:
            continue
        want = "fail" if pid in failing else BASELINE[pid]
        assert statuses[pid] == want, f"{pid}: {_describe(run)}"


def test_failing_run_exits_1_with_counterexamples(run: MutantRun) -> None:
    """Req 1.5, 8.6: a failing Mutant_Server gives exit 1, overall `failing`, and a
    counterexample in the record for each failed Property, also printed to the console."""
    assert run.outcome.code == 1, _describe(run)
    assert run.record["overall"] == "failing"
    failed = [p for p in run.record["properties"] if p["status"] == "fail"]
    assert run.record["failed"] == [p["id"] for p in failed]
    assert failed and all(p.get("counterexample") for p in failed), _describe(run)
    assert len(run.outcome.lines) > len(PL_IDS)  # the per-Property lines plus counterexamples
