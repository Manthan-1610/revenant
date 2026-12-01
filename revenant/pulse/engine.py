"""The Hypothesis harness: Properties run as a library, outside pytest (design D1, D2, D4).

`run_property` builds one Hypothesis test at run time, fixes its seed with `@seed`, counts
every call of the body (generation, shrinking and the final replay) and returns the shrunk
counterexample. `isolated_storage` keeps Hypothesis' constant cache out of the repository.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace

from hypothesis import HealthCheck, Phase, Verbosity, given, seed, settings
from hypothesis.configuration import set_hypothesis_home_dir
from hypothesis.errors import FlakyFailure
from hypothesis.strategies import SearchStrategy

from revenant.pulse.errors import PropertyFailure
from revenant.pulse.query import Failure
from revenant.pulse.target import RunConfig

HOME_PREFIX = "revenant-pulse-hyp-"
FLAKY = "flaky: "

PULSE_SETTINGS = settings(
    settings.get_profile("default"),  # never inherit a loaded profile (Hypothesis loads "ci" on CI)
    database=None,
    deadline=None,
    derandomize=False,
    phases=(Phase.generate, Phase.shrink),  # no explain phase: it re-runs the failing example
    report_multiple_bugs=False,  # stop generating at the first bug (design D1)
    suppress_health_check=list(HealthCheck),
    verbosity=Verbosity.quiet,
)


@dataclass(frozen=True)
class EngineOutcome:
    """The shrunk counterexample (None when every example passed) and the body call count."""

    failure: Failure | None
    calls: int


def _first_property_failure(group: BaseExceptionGroup[BaseException]) -> Failure:
    """The first PropertyFailure inside a FlakyFailure, with `observed` prefixed `flaky: `."""
    matched, _ = group.split(PropertyFailure)
    found: Failure | None = None
    if matched is not None:
        stack: list[BaseException] = [matched]
        while stack and found is None:
            exc = stack.pop(0)
            if isinstance(exc, PropertyFailure):
                found = exc.failure
            elif isinstance(exc, BaseExceptionGroup):
                stack[:0] = list(exc.exceptions)
    if found is None:
        return Failure("", "the same result when the example is replayed", FLAKY + str(group))
    return replace(found, observed=FLAKY + found.observed)


def run_property[T](
    prop_id: str,
    strategy: SearchStrategy[T],
    body: Callable[[T], None],
    cfg: RunConfig,
) -> EngineOutcome:
    """Run `body` on up to `cfg.examples` examples of `strategy` with seed `cfg.seed`.

    `body` raises PropertyFailure for a failed example. Hypothesis shrinks the first failure
    and re-runs the minimal example last, so the PropertyFailure caught here is the shrunk
    counterexample (design D4). Any other exception is a Pulse bug and propagates.
    """
    calls = 0

    def test(example: T) -> None:
        nonlocal calls
        calls += 1
        body(example)

    test.__name__ = test.__qualname__ = f"pulse_{prop_id}"
    configured = settings(PULSE_SETTINGS, max_examples=cfg.examples)
    wrapped = seed(cfg.seed)(configured(given(strategy)(test)))
    try:
        wrapped()
    except PropertyFailure as exc:
        return EngineOutcome(failure=exc.failure, calls=calls)
    except FlakyFailure as group:  # the replay did not fail the same way
        return EngineOutcome(failure=_first_property_failure(group), calls=calls)
    return EngineOutcome(failure=None, calls=calls)


@contextmanager
def isolated_storage() -> Iterator[str]:
    """Point Hypothesis' storage (its constant cache) at a temp dir for the block (design D2).

    On exit the lazy default is restored (`HYPOTHESIS_STORAGE_DIRECTORY` or
    `<cwd>/.hypothesis`) and the temp dir is removed.
    """
    with tempfile.TemporaryDirectory(prefix=HOME_PREFIX, ignore_cleanup_errors=True) as tmp:
        set_hypothesis_home_dir(tmp)
        try:
            yield tmp
        finally:
            set_hypothesis_home_dir(None)
