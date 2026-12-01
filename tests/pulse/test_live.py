"""Live Pulse run against a running revenant at `$REVENANT_URL` (Req 2.2, 8.7).

Marked `live`, so the default suite (`-m 'not live'` in `addopts`) deselects it; it is also
skipped when `REVENANT_URL` is unset. The runner reads a `tmp_path` copy of the inputs
(tombstones, the slug's crypt and evidence without `cdx/`), so the committed Pulse_Record is
never written. Run it with, for example:

    $env:REVENANT_URL = "http://127.0.0.1:8000"
    .venv\\Scripts\\python -m pytest tests/pulse/test_live.py -m live
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from revenant.pulse.record import PULSE_FILE
from revenant.pulse.runner import PulseDeps, pulse
from tests.pulse.fixtures.defects import REPO, SLUG

SEED = 20261204
EXAMPLES = 20


@pytest.mark.live
@pytest.mark.skipif(not os.environ.get("REVENANT_URL"), reason="REVENANT_URL is not set")
def test_live_remote_revenant_is_alive(tmp_path: Path) -> None:
    """Req 2.2: `pulse --url $REVENANT_URL` on a Remote_Target ends `alive` with exit 0."""
    url = os.environ["REVENANT_URL"]
    shutil.copytree(REPO / "tombstones", tmp_path / "tombstones")
    shutil.copytree(
        REPO / "crypt" / SLUG,
        tmp_path / "crypt" / SLUG,
        ignore=shutil.ignore_patterns("__pycache__", PULSE_FILE),
    )
    shutil.copytree(
        REPO / "evidence" / SLUG,
        tmp_path / "evidence" / SLUG,
        ignore=shutil.ignore_patterns("cdx"),
    )

    outcome = pulse(SLUG, url, EXAMPLES, SEED, PulseDeps(root=tmp_path))

    detail = f"errors={outcome.errors} lines={outcome.lines}"
    assert outcome.code == 0, detail
    record = json.loads((tmp_path / "crypt" / SLUG / PULSE_FILE).read_bytes())
    assert record["overall"] == "alive", detail
