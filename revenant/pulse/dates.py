"""Row_Date parsing shared by the Oracle, the judges and PL6 replay.

Pure: imports neither Hypothesis (Req 1.7) nor any other `revenant.pulse` module, so oracle.py,
judges.py and replay.py can all import it without a cycle.
"""

from __future__ import annotations

import re
from datetime import date, datetime

from revenant.autopsy.body import ISO_FORMAT

# Exactly the strings strptime("%Y-%m-%d") accepts with 4-2-2 digits (both take Unicode digits);
# date() rejects 2015-02-30 like strptime does. Every other string falls back to strptime.
# Not date.fromisoformat: on 3.12 it also accepts "20160106", which strptime rejects.
_ISO_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def parse_row_date(text: str, fmt: str) -> date:
    """One Row_Date, with the same result or ValueError as `datetime.strptime(text, fmt)`."""
    if fmt == ISO_FORMAT:
        m = _ISO_DATE.fullmatch(text)
        if m is not None:
            return date(int(m[1]), int(m[2]), int(m[3]))
    return datetime.strptime(text, fmt).date()
