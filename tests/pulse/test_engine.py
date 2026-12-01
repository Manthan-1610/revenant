"""Tests for `revenant.pulse.engine`: storage isolation (design D2) and shrinking (design D4)."""

from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import configuration
from hypothesis import strategies as st

from revenant.pulse.engine import HOME_PREFIX, isolated_storage, run_property
from revenant.pulse.errors import PropertyFailure
from revenant.pulse.query import Failure
from revenant.pulse.target import RunConfig

SEED = 20261204


def test_set_hypothesis_home_dir_is_importable() -> None:
    """Design D2 / Open item 2: the undocumented hook engine.py relies on still exists."""
    from hypothesis.configuration import set_hypothesis_home_dir

    assert callable(set_hypothesis_home_dir)


def _over_1000(n: int) -> None:
    if n > 1000:
        raise PropertyFailure(Failure(f"n={n}", "n <= 1000", str(n)))


def test_run_writes_nothing_under_cwd_hypothesis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Req 1.6, design D2: with cwd = tmp_path and Hypothesis' lazy default pointed at
    `<cwd>/.hypothesis`, a run inside `isolated_storage()` stores under a temp dir only."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("HYPOTHESIS_STORAGE_DIRECTORY", raising=False)
    monkeypatch.setattr(
        configuration, "__hypothesis_home_directory_default", tmp_path / ".hypothesis"
    )
    monkeypatch.setattr(configuration, "__hypothesis_home_directory", None)
    with isolated_storage() as home:
        where = configuration.storage_directory("constants").path
        assert Path(home).name.startswith(HOME_PREFIX)
        assert where.is_relative_to(Path(home))
        run_property("T", st.integers() | st.text(), lambda _: None, RunConfig(SEED, 20))
    assert not (tmp_path / ".hypothesis").exists()
    assert not Path(home).exists()


def test_failure_is_shrunk_to_1001() -> None:
    """Req 4.7, design D4: the caught PropertyFailure is Hypothesis' shrunk counterexample."""
    with isolated_storage():
        outcome = run_property("T", st.integers(), _over_1000, RunConfig(SEED, 100))
    assert outcome.failure is not None
    assert outcome.failure.observed == "1001"
    assert outcome.failure.request == "n=1001"
    assert outcome.calls > 1


def test_passing_run_counts_calls() -> None:
    with isolated_storage():
        outcome = run_property("T", st.integers(0, 1000), _over_1000, RunConfig(SEED, 15))
    assert outcome.failure is None
    assert 1 <= outcome.calls <= 15
