"""The committed revenant passes Pulse end to end (Req 2.1, 2.7, 5.5, 8.3).

One Pulse_Runner run for the module (module-scoped fixture): Local_Target started and stopped
by the runner from a `tmp_path` copy of the inputs (tombstones, the slug's crypt and evidence
without `cdx/`), `--examples 20` and a fixed seed, so the committed Pulse_Record is never
written. Every assertion reads that run.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from revenant.pulse.record import PULSE_FILE
from revenant.pulse.runner import PulseDeps, PulseOutcome, pulse
from tests.pulse.fixtures.defects import CRYPT, REPO, SLUG

pytestmark = pytest.mark.skipif(
    not (CRYPT / "server.py").is_file(), reason="crypt/yahoo-finance-ichart/server.py not built"
)

SEED = 20261204
EXAMPLES = 20
EXPECTED = {**{f"PL{n}": "pass" for n in range(1, 7)}, "PL7": "gap", "PL8": "gap"}


@dataclass(frozen=True)
class CommittedRun:
    outcome: PulseOutcome
    record: dict[str, Any]
    before: frozenset[Path]
    after: frozenset[Path]

    @property
    def statuses(self) -> dict[str, str]:
        return {p["id"]: p["status"] for p in self.record["properties"]}

    def describe(self) -> str:
        return f"{self.statuses} errors={self.outcome.errors} lines={self.outcome.lines}"


def _tree(root: Path) -> frozenset[Path]:
    return frozenset(p.relative_to(root) for p in root.rglob("*"))


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> CommittedRun:
    """The one Pulse_Runner run against the committed revenant as a Local_Target."""
    root = tmp_path_factory.mktemp("committed")
    shutil.copytree(REPO / "tombstones", root / "tombstones")
    shutil.copytree(
        REPO / "crypt" / SLUG,
        root / "crypt" / SLUG,
        ignore=shutil.ignore_patterns("__pycache__", PULSE_FILE),
    )
    shutil.copytree(
        REPO / "evidence" / SLUG, root / "evidence" / SLUG, ignore=shutil.ignore_patterns("cdx")
    )
    before = _tree(root)
    outcome = pulse(SLUG, None, EXAMPLES, SEED, PulseDeps(root=root))
    after = _tree(root)
    record = json.loads((root / "crypt" / SLUG / PULSE_FILE).read_bytes())
    return CommittedRun(outcome, record, before, after)


def test_every_property_passes_or_is_a_gap(run: CommittedRun) -> None:
    """Req 8.3: PL1-PL6 `pass`, PL7 and PL8 `gap` on the committed revenant."""
    assert run.statuses == EXPECTED, run.describe()


def test_overall_alive_and_exit_0(run: CommittedRun) -> None:
    """Req 2.1, 8.3: a Local_Target run ends `alive` with exit 0 and no failure."""
    assert run.outcome.code == 0, run.describe()
    assert run.record["overall"] == "alive"
    assert run.record["target"] == "local"
    assert run.record["failed"] == []
    assert run.record["gaps"] == ["PL7", "PL8"]


def test_pl6_replays_7_of_160(run: CommittedRun) -> None:
    """Req 5.5: PL6 replays the 7 Replay_Captures of the 160 Evidence_Index entries."""
    pl6 = next(p for p in run.record["properties"] if p["id"] == "PL6")
    assert pl6["replay"]["text"] == "replayed 7 of 160", run.describe()


def test_no_pycache_added_and_only_the_record_is_new(run: CommittedRun) -> None:
    """Req 2.7: the Local_Target writes no `__pycache__/` into the copy; the run adds only
    the Pulse_Record."""
    added = run.after - run.before
    assert not [p for p in run.after if "__pycache__" in p.parts]
    assert added == {Path("crypt") / SLUG / PULSE_FILE}
