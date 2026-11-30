"""Shared fixtures for the Haunt runner tests: a throwaway repo layout in `tmp_path`.

The `World` holds a copy of the real Tombstone, a stub `crypt/<slug>/server.py`, a stub Victim
folder (script + empty Victim_Python file) and a fake `mitmdump` file. Its `deps()` returns
`HauntDeps` whose process starters fail the test when called, so a preflight test proves that no
child was started; lifecycle tests override them with stub children.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from revenant.haunt.runner import HauntDeps, HauntLimits
from revenant.haunt.victim import victim_python

SLUG = "yahoo-finance-ichart"
VICTIM = "stub-victim"
REPO = Path(__file__).resolve().parents[2]

FAST = HauntLimits(
    ready=10.0, listen=10.0, stop=5.0, victim=10.0, upstream=2.0, cleanup=2.0, poll=0.05,
    exit_grace=0.1,
)  # fmt: skip


def tree(root: Path) -> dict[str, tuple[int, int]]:
    """Every file under `root` with its size and mtime, to prove nothing was written."""
    return {
        p.relative_to(root).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns)
        for p in root.rglob("*")
        if p.is_file()
    }


class World:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.printed: list[str] = []
        self.calls: list[str] = []
        (root / "tombstones").mkdir()
        self.tombstone = root / "tombstones" / f"{SLUG}.toml"
        shutil.copyfile(REPO / "tombstones" / f"{SLUG}.toml", self.tombstone)
        self.slug_dir = root / "crypt" / SLUG
        self.slug_dir.mkdir(parents=True)
        self.server = self.slug_dir / "server.py"
        self.server.write_text("# stub revenant, never run\n", encoding="utf-8")
        self.victim_dir = root / "victims" / VICTIM
        self.victim_dir.mkdir(parents=True)
        self.script = self.victim_dir / "call_dead_api.py"
        self.script.write_text("raise SystemExit('stub victim, never run')\n", encoding="utf-8")
        self.victim_python = victim_python(self.victim_dir)
        self.victim_python.parent.mkdir(parents=True)
        self.victim_python.write_bytes(b"")
        self.mitmdump = root / "bin" / "mitmdump.exe"
        self.mitmdump.parent.mkdir()
        self.mitmdump.write_bytes(b"")
        self.available = True
        self.probe_ok = True

    def _forbidden(self, name: str) -> Callable[..., Any]:
        def call(*args: object, **kwargs: object) -> Any:
            self.calls.append(name)
            raise AssertionError(f"{name} must not be called")

        return call

    def _mitmproxy_available(self) -> bool:
        self.calls.append("mitmproxy_available")
        return self.available

    def _mitmdump_path(self) -> Path:
        self.calls.append("mitmdump_path")
        return self.mitmdump

    def _probe_port(self, port: int) -> bool:
        self.calls.append(f"probe_port:{port}")
        return self.probe_ok

    def deps(self, **overrides: Any) -> HauntDeps:
        fields: dict[str, Any] = {
            "repo_root": self.root,
            "redactor": lambda text: text,  # paths under tmp_path stay readable
            "print_line": self.printed.append,
            "print_error": self.printed.append,
            "environ": dict(os.environ),
            "limits": FAST,
            "serve": self._forbidden("serve"),
            "wait_ready": self._forbidden("wait_ready"),
            "proxy_argv": self._forbidden("proxy_argv"),
            "start_proxy": self._forbidden("start_proxy"),
            "wait_listening": self._forbidden("wait_listening"),
            "run_victim": self._forbidden("run_victim"),
            "mitmproxy_available": self._mitmproxy_available,
            "mitmdump_path": self._mitmdump_path,
            "probe_port": self._probe_port,
            "free_port": self._forbidden("free_port"),
        }
        fields.update(overrides)
        return HauntDeps(**fields)


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)
