"""The single failure type of the Haunt_Runner."""

from __future__ import annotations

from typing import Literal

Stage = Literal["preflight", "revenant", "proxy", "victim", "cleanup"]
STAGES: tuple[Stage, ...] = ("preflight", "revenant", "proxy", "victim", "cleanup")


class HauntError(Exception):
    """A Haunt_Runner stage failed; `code` is the process exit code (1 or 2)."""

    def __init__(self, stage: Stage, message: str, code: int = 1) -> None:
        if stage not in STAGES:
            raise ValueError(f"unknown haunt stage: {stage!r}")
        super().__init__(f"{stage}: {message}")
        self.stage: Stage = stage
        self.message = message
        self.code = code
