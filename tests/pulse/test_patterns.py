"""Tests for the hard-coded Pulse value patterns (Req 4.5, 8.4)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from revenant.autopsy.body import yahoo_number
from revenant.pulse.patterns import VOLUME_RE, YAHOO_NUMBER_RE

# Req 8.4, verbatim.
MATCH = ["60.860001", "61.18", "52.00", "000", "12345"]
NO_MATCH = ["52.100", "52.1", "52", "0", "0123"]


def _matches_number(text: str) -> bool:
    return YAHOO_NUMBER_RE.fullmatch(text) is not None


def _matches_volume(text: str) -> bool:
    return VOLUME_RE.fullmatch(text) is not None


@pytest.mark.parametrize("text", MATCH)
def test_req_8_4_values_match(text: str) -> None:
    # Prices match the Yahoo_Number_Pattern; `000` and `12345` are Volumes.
    if "." in text:
        assert _matches_number(text)
    else:
        assert _matches_volume(text)


@pytest.mark.parametrize("text", NO_MATCH)
def test_req_8_4_values_do_not_match(text: str) -> None:
    # Prices fail the Yahoo_Number_Pattern; `0` and `0123` fail the Volume_Pattern.
    if "." in text or text == "52":
        assert not _matches_number(text)
    else:
        assert not _matches_volume(text)


# Feature: pulse, Property 3 (P3): The number patterns accept exactly the Yahoo spellings
@settings(max_examples=100)
@given(
    value=st.decimals(
        min_value=0, max_value=10**9, places=6, allow_nan=False, allow_infinity=False
    ),
    matched=st.from_regex(YAHOO_NUMBER_RE, fullmatch=True),
    n=st.integers(min_value=0, max_value=10**12),
    zeros=st.integers(min_value=1, max_value=5),
)
def test_p3_number_patterns_accept_exactly_yahoo_spellings(
    value: Decimal, matched: str, n: int, zeros: int
) -> None:
    """**Validates: Requirements 4.5, 8.4**"""
    # Every Yahoo_Number spelling matches the pattern.
    assert _matches_number(yahoo_number(value))
    # Every matched string is the Yahoo_Number spelling of its own value.
    assert yahoo_number(Decimal(matched)) == matched

    # Volume: the plain spelling matches exactly when n > 0; `000` always matches.
    assert _matches_volume(str(n)) == (n > 0)
    assert _matches_volume("000")
    # Every other leading-zero spelling is rejected.
    padded = "0" * zeros + str(n)
    assert _matches_volume(padded) == (padded == "000")
