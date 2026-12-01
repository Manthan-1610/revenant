"""The failure types of the Pulse_Runner."""

from __future__ import annotations

from typing import Literal

from revenant.pulse.query import Failure

Stage = Literal["preflight", "target", "pulse"]
STAGES: tuple[Stage, ...] = ("preflight", "target", "pulse")


class PulseError(Exception):
    """A Pulse_Runner stage failed; `code` is the process exit code (1 or 2)."""

    def __init__(self, stage: Stage, message: str, code: int = 1) -> None:
        if stage not in STAGES:
            raise ValueError(f"unknown pulse stage: {stage!r}")
        super().__init__(f"{stage}: {message}")
        self.stage: Stage = stage
        self.message = message
        self.code = code


class PropertyFailure(AssertionError):
    """A failed example inside a Property body; Hypothesis shrinks and replays it (design D4)."""

    def __init__(self, failure: Failure) -> None:
        super().__init__(f"{failure.request}: expected {failure.expected}, observed {failure.observed}")
        self.failure = failure
