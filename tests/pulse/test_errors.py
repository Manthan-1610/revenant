"""Unit tests for the Pulse failure types."""

from __future__ import annotations

import pytest

from revenant.pulse.errors import PropertyFailure, PulseError
from revenant.pulse.query import Failure


def test_pulse_error_carries_stage_message_and_code() -> None:
    err = PulseError("preflight", "tombstones/x.toml: missing", 2)
    assert (err.stage, err.message, err.code) == ("preflight", "tombstones/x.toml: missing", 2)
    assert str(err) == "preflight: tombstones/x.toml: missing"
    assert PulseError("target", "no answer").code == 1


def test_pulse_error_rejects_unknown_stage() -> None:
    with pytest.raises(ValueError, match="unknown pulse stage"):
        PulseError("haunt", "x")  # type: ignore[arg-type]


def test_property_failure_is_an_assertion_error_holding_the_failure() -> None:
    failure = Failure(request="/table.csv?s=AAPL", expected="200", observed="no response")
    exc = PropertyFailure(failure)
    assert isinstance(exc, AssertionError)
    assert exc.failure is failure
    assert "no response" in str(exc)
