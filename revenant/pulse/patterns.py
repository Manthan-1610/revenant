"""Hard-coded value patterns for Pulse (no Hypothesis import)."""

from __future__ import annotations

import re

# Yahoo_Number (F23, Autopsy glossary): a value formatted with 6 decimals, trailing zeros
# stripped, keeping at least 2 decimals. So `60.860001`, `61.18` and `52.00` match;
# `52.100`, `52.1` and `52` do not. The integer part has no leading zero (`0.50` matches,
# `00.00` and `052.00` do not), matching what `yahoo_number` produces.
YAHOO_NUMBER_RE: re.Pattern[str] = re.compile(r"^(?:0|[1-9][0-9]*)\.[0-9]{2}(?:[0-9]{0,3}[1-9])?$")

# Volume (F24): a positive integer without leading zeros, or `000` for a zero Volume.
VOLUME_RE: re.Pattern[str] = re.compile(r"^(?:000|[1-9][0-9]*)$")

# The Contract's Number_Hypothesis name selects the pattern (Req 3.4).
NUMBER_PATTERNS: dict[str, re.Pattern[str]] = {"yahoo": YAHOO_NUMBER_RE}


def media_type(content_type: str | None) -> str:
    """Return the Media_Type of a Content-Type value: the part before the first `;`,
    trimmed and lower-cased (`text/csv; charset=utf-8` -> `text/csv`). None gives ``""``."""
    if content_type is None:
        return ""
    return content_type.split(";", 1)[0].strip().lower()
