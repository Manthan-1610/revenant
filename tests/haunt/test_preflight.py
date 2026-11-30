"""Preflight examples for `revenant haunt` (Req 1.1-1.7, 3.4).

One example per exit-2 row of the design's Error Handling table. Each asserts exit code 2, the
reported findings, the Req 1.7 order (an earlier failure hides the later checks), that no process
was started (`subprocess.Popen` is blocked) and that no file under the test repo changed.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from typer.testing import CliRunner

from revenant.cli import app
from revenant.haunt.runner import INSTALL_HINT, haunt

from .conftest import REPO, SLUG, VICTIM, World, tree


def _confdirs() -> set[str]:
    return {p.name for p in Path(tempfile.gettempdir()).glob("revenant-haunt-*")}


@pytest.fixture(autouse=True)
def no_popen(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*args: object, **kwargs: object) -> None:
        raise AssertionError("preflight must start no process")

    monkeypatch.setattr(subprocess, "Popen", blocked)


def _run(world: World, port: int | str = 18080, victim: str | None = None) -> list[str]:
    """Run the runner, assert exit 2 with no file written, and return the printed lines."""
    before, confdirs = tree(world.root), _confdirs()
    outcome = haunt(SLUG, port, victim, world.deps())
    assert outcome.code == 2
    assert outcome.lines == world.printed
    assert all(line.startswith("error: preflight: ") for line in outcome.lines)
    assert tree(world.root) == before
    assert _confdirs() == confdirs
    return outcome.lines


# --- 1.1 port range ----------------------------------------------------------------------


@pytest.mark.parametrize("port", ["0", "65536", "-1", "abc", "", "80.0", " ", "\u0661", 0, 70000])
def test_bad_port_is_reported_first(world: World, port: int | str) -> None:
    world.tombstone.unlink()  # a later failure stays hidden (Req 1.7)
    world.available = False
    lines = _run(world, port)
    assert len(lines) == 1
    assert "--port" in lines[0] and "1 to 65535" in lines[0]
    assert world.calls == []


@pytest.mark.parametrize("port", ["1", "65535", " 18080 "])
def test_port_edges_pass_the_range_check(world: World, port: str) -> None:
    world.probe_ok = False  # stop at the bind probe, which proves 1.1-1.3 passed
    lines = _run(world, port)
    assert len(lines) == 1 and "--port" in lines[0] and "in use" in lines[0]
    assert world.calls[-1] == f"probe_port:{int(port)}"


def test_cli_rejects_bad_port_with_exit_2() -> None:
    result = CliRunner().invoke(app, ["haunt", SLUG, "--port", "abc"])
    assert result.exit_code == 2
    assert "--port" in result.output and "1 to 65535" in result.output


# --- 1.2 Tombstone and server.py ---------------------------------------------------------


def test_missing_tombstone_and_server_are_both_reported(world: World) -> None:
    world.tombstone.unlink()
    world.server.unlink()
    world.available = False
    lines = _run(world)
    assert len(lines) == 2
    assert f"{SLUG}.toml" in lines[0] and "not found" in lines[0]
    assert f"crypt/{SLUG}/server.py" in lines[1]
    assert world.calls == []  # the mitmproxy check and the probe never ran


def test_invalid_tombstone_is_reported(world: World) -> None:
    world.tombstone.write_text("slug = [\n", encoding="utf-8")
    lines = _run(world)
    assert len(lines) == 1
    assert f"{SLUG}.toml" in lines[0] and "invalid TOML" in lines[0]
    assert world.calls == []


def test_unknown_slug_is_reported(world: World) -> None:
    deps = world.deps()
    outcome = haunt("no-such-api", 18080, None, deps)
    assert outcome.code == 2
    assert any("no-such-api.toml" in line for line in outcome.lines)
    assert any("crypt/no-such-api/server.py" in line for line in outcome.lines)


# --- 1.3 mitmproxy -----------------------------------------------------------------------


def test_missing_mitmproxy_package_gives_install_hint(world: World) -> None:
    world.available = False
    lines = _run(world)
    assert len(lines) == 1
    assert "mitmproxy" in lines[0] and INSTALL_HINT in lines[0]
    assert not any(c.startswith("probe_port") for c in world.calls)


def test_missing_mitmdump_gives_install_hint(world: World) -> None:
    world.mitmdump.unlink()
    lines = _run(world)
    assert len(lines) == 1
    assert world.mitmdump.as_posix() in lines[0] and INSTALL_HINT in lines[0]
    assert not any(c.startswith("probe_port") for c in world.calls)


def test_both_mitmproxy_findings_are_reported(world: World) -> None:
    world.available = False
    world.mitmdump.unlink()
    lines = _run(world)
    assert len(lines) == 2 and all(INSTALL_HINT in line for line in lines)


# --- 1.4 bind probe ----------------------------------------------------------------------


def test_busy_proxy_port_is_reported_before_the_victim(world: World) -> None:
    world.probe_ok = False
    lines = _run(world, 18081, victim="../bad name")  # the Victim check stays hidden
    assert len(lines) == 1
    assert "18081" in lines[0] and "--port" in lines[0]
    assert "victim" not in lines[0]


# --- 1.5 Victim --------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["", ".", "..", "a/b", "a b", "a\\b", "v\u00e9"])
def test_invalid_victim_name_is_reported(world: World, name: str) -> None:
    lines = _run(world, victim=name)
    assert len(lines) == 1 and "--victim" in lines[0] and repr(name) in lines[0]


def test_missing_victim_folder_reports_every_path(world: World) -> None:
    lines = _run(world, victim="nobody")
    victim_dir = world.root / "victims" / "nobody"
    assert len(lines) == 3
    assert victim_dir.as_posix() in lines[0] and "folder" in lines[0]
    assert (victim_dir / "call_dead_api.py").as_posix() in lines[1]
    assert "interpreter" in lines[2]


def test_missing_victim_script_is_reported(world: World) -> None:
    world.script.unlink()
    lines = _run(world, victim=VICTIM)
    assert len(lines) == 1 and world.script.as_posix() in lines[0]


def test_missing_victim_python_is_reported(world: World) -> None:
    world.victim_python.unlink()
    lines = _run(world, victim=VICTIM)
    assert len(lines) == 1 and world.victim_python.as_posix() in lines[0]


def test_full_order_of_probes_when_victim_fails(world: World) -> None:
    world.script.unlink()
    _run(world, 18082, victim=VICTIM)
    assert world.calls == ["mitmdump_path", "mitmproxy_available", "probe_port:18082"]


# --- 3.4 the runner's own environment ----------------------------------------------------


def test_os_environ_is_unchanged_by_a_runner_call(world: World) -> None:
    before = dict(os.environ)
    _run(world, victim="nobody")
    assert dict(os.environ) == before


# --- 1.6 the CLI process never imports mitmproxy -----------------------------------------

# `sys.modules["mitmproxy"] = None` makes any import of mitmproxy raise ImportError and makes
# `importlib.util.find_spec("mitmproxy")` return None, as if the package were not installed.
SHIM = (
    "import sys\n"
    "sys.modules['mitmproxy'] = None\n"
    "from revenant.cli import app\n"
    "app(sys.argv[1:], prog_name='revenant')\n"
)


def _cli_without_mitmproxy(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", SHIM, *args],
        cwd=REPO,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )


@pytest.fixture
def real_popen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()  # these tests start the CLI as a child on purpose


@pytest.mark.usefixtures("real_popen")
def test_exhume_help_runs_without_mitmproxy() -> None:
    result = _cli_without_mitmproxy("exhume", "--help")
    assert result.returncode == 0, result.stderr
    assert "exhume" in result.stdout.lower()


@pytest.mark.usefixtures("real_popen")
def test_haunt_without_mitmproxy_exits_2_with_hint() -> None:
    if not (REPO / "crypt" / SLUG / "server.py").is_file():
        pytest.skip("crypt/yahoo-finance-ichart/server.py not built")
    result = _cli_without_mitmproxy("haunt", SLUG)
    assert result.returncode == 2, result.stderr
    assert "mitmproxy" in result.stderr and INSTALL_HINT in result.stderr
