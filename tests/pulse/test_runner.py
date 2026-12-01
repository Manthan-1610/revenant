"""Exit codes and write scope of the Pulse_Runner (Req 1.2, 1.3, 1.6-1.8, 2.3-2.5, 2.7, 2.8, 8.6).

Kept cheap for the 60 s budget: the exit-2 rows stop in Typer or in preflight, the donor
mismatch and the Flatlines stop after the Demo_Request, Ctrl+C and the internal error stop at
the first Property request, and only one module-scoped run goes through PL1..PL8
(`--examples 1`, MockTransport). Every socket is on 127.0.0.1; no Wayback request (Req 8.7).
The committed Pulse_Record is never written: every run uses a `tmp_path` root.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from typer.testing import CliRunner

from revenant import cli
from revenant.pulse import runner as runner_module
from revenant.pulse import target as target_module
from revenant.pulse.query import Query
from revenant.pulse.record import PULSE_FILE
from revenant.pulse.runner import PulseDeps, PulseOutcome, pulse
from revenant.reanimate.check import Limits, free_port
from revenant.reanimate.redact import Redactor
from tests.pulse.fixtures.defects import REPO, SLUG, committed_oracle, respond

URL = "http://127.0.0.1:1"  # never contacted when a MockTransport is given
NEWEST = "Date,Open,High,Low,Close,Volume,Adj Close"
PL_IDS = [f"PL{n}" for n in range(1, 9)]
SILENT_SERVER = REPO / "tests" / "reanimate" / "fixtures" / "server_silent.py"


# --- Input trees -----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def minimal(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Only the files preflight reads (no capture bodies): enough for runs that stop before PL6."""
    base = tmp_path_factory.mktemp("runner-minimal")
    (base / "tombstones").mkdir()
    shutil.copy2(REPO / "tombstones" / f"{SLUG}.toml", base / "tombstones")
    slug_dir = base / "crypt" / SLUG
    shutil.copytree(REPO / "crypt" / SLUG / "donor", slug_dir / "donor")
    _trim_donors(slug_dir / "donor")
    for name in ("contract.json", "error-404.html", "server.py"):
        shutil.copy2(REPO / "crypt" / SLUG / name, slug_dir / name)
    (base / "evidence" / SLUG).mkdir(parents=True)
    shutil.copy2(REPO / "evidence" / SLUG / "index.json", base / "evidence" / SLUG)
    return base


TRIM_LINES = 80  # newest Data_Rows kept per Donor_File in the minimal tree


def _trim_donors(donor_dir: Path) -> None:
    """Keep the Header_Line and the Data_Rows around the Demo range (2016-01-04..08) and
    re-hash, so the Donor_Index still verifies. Parsing ~39,000 donor dates is most of a
    preflight's cost; the runs in this tree stop before any Property needs the full history."""
    index_path = donor_dir / "index.json"
    index = json.loads(index_path.read_text("utf-8"))
    for entry in index["entries"].values():
        path = donor_dir / entry["file"]
        header, *rows = path.read_bytes().split(b"\n")
        rows = [row for row in rows if row]
        demo = next(i for i, row in enumerate(rows) if row.startswith(b"2016-01-04,"))
        start = max(0, demo - TRIM_LINES // 2)
        data = b"\n".join([header, *rows[start : start + TRIM_LINES]]) + b"\n"
        path.write_bytes(data)
        entry["sha256"] = hashlib.sha256(data).hexdigest()
    index_path.write_text(json.dumps(index), "utf-8")


@pytest.fixture
def root(minimal: Path, tmp_path: Path) -> Path:
    """A fresh, writable copy of the minimal tree for one test."""
    return Path(shutil.copytree(minimal, tmp_path / "root"))


def _snapshot(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _record_path(root: Path) -> Path:
    return root / "crypt" / SLUG / PULSE_FILE


def _query(raw: bytes) -> Query:
    pairs = []
    for part in raw.decode("ascii").split("&"):
        if part:
            name, _, value = part.partition("=")
            pairs.append((name, value))
    return Query(tuple(pairs))


Handler = Callable[[httpx.Request], httpx.Response]


def _reference_handler() -> Handler:
    responder = respond(committed_oracle(), "none")

    def handler(request: httpx.Request) -> httpx.Response:
        observed = responder(_query(request.url.query))
        return httpx.Response(observed.status, headers=observed.headers, content=observed.body)

    return handler


@pytest.fixture
def no_launch(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any attempt to start a server process or open an HttpTarget fails the test."""

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("a process or socket was started")

    monkeypatch.setattr(target_module, "serve", forbidden)
    monkeypatch.setattr(runner_module, "start_local", forbidden)
    monkeypatch.setattr(runner_module, "HttpTarget", forbidden)


# --- Exit 2: Typer argument errors (Req 1.8) ---------------------------------------------------


@pytest.mark.parametrize(
    ("args", "named"),
    [
        (["pulse"], "Missing argument 'slug'"),
        (["pulse", SLUG, "--examples", "0"], "--examples"),
        (["pulse", SLUG, "--examples", "many"], "--examples"),
        (["pulse", SLUG, "--seed", "-1"], "--seed"),
        (["pulse", SLUG, "--seed", "x"], "--seed"),
        (["pulse", SLUG, "--bogus"], "--bogus"),
    ],
    ids=[
        "missing-slug",
        "examples-0",
        "examples-not-int",
        "seed-negative",
        "seed-not-int",
        "unknown-option",
    ],
)
def test_typer_argument_errors_exit_2_and_run_nothing(
    args: list[str], named: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Req 1.8: an error naming the argument, exit 2, no run (so no process, request or file)."""
    calls: list[object] = []
    monkeypatch.setattr(runner_module, "pulse", lambda *a, **k: calls.append(a))
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(cli.app, args)
    assert result.exit_code == 2, result.output
    assert named in result.output
    assert calls == []
    assert list(tmp_path.iterdir()) == []


# --- Exit 2: each preflight row (Req 1.2, 1.3) -------------------------------------------------


def _edit_contract(root: Path, edit: Callable[[dict[str, Any]], None]) -> None:
    path = root / "crypt" / SLUG / "contract.json"
    data = json.loads(path.read_text("utf-8"))
    edit(data)
    path.write_text(json.dumps(data), "utf-8")


def _newest_daily(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [n for n in data["numbers"] if n["interval"] == "d" and n["header"] == NEWEST]


def _no_hypothesis(data: dict[str, Any]) -> None:
    for entry in _newest_daily(data):
        for h in entry["hypotheses"]:
            if h["name"] == "yahoo":
                h["supported"] = 0


def _zero_volume_other(data: dict[str, Any]) -> None:
    _newest_daily(data)[0]["volume_zero_other"] = 1


def _months(data: dict[str, Any]) -> None:
    data["months"]["indexing"] = "undetermined"


@dataclass(frozen=True)
class Row:
    """One preflight row: how to break the tree, the `--url` to pass, the expected substring."""

    breaks: Callable[[Path], None]
    needle: str
    url: str | None = None


def _unlink(rel: str) -> Callable[[Path], None]:
    return lambda root: (root / rel).unlink()


def _write(rel: str, data: bytes) -> Callable[[Path], None]:
    return lambda root: (root / rel).write_bytes(data)


CRYPT_REL = f"crypt/{SLUG}"
PREFLIGHT_ROWS = {
    "tombstone-missing": Row(_unlink(f"tombstones/{SLUG}.toml"), f"{SLUG}.toml"),
    "tombstone-invalid": Row(_write(f"tombstones/{SLUG}.toml", b"slug = [\n"), f"{SLUG}.toml"),
    "contract-missing": Row(_unlink(f"{CRYPT_REL}/contract.json"), "Contract not found"),
    "contract-invalid": Row(_write(f"{CRYPT_REL}/contract.json", b"{}"), "invalid Contract"),
    "months-indexing": Row(lambda r: _edit_contract(r, _months), "months.indexing"),
    "number-hypothesis": Row(
        lambda r: _edit_contract(r, _no_hypothesis), "Number_Hypothesis fitting every daily"
    ),
    "zero-volume": Row(
        lambda r: _edit_contract(r, _zero_volume_other), "zero-Volume format undetermined"
    ),
    "donor-index-missing": Row(_unlink(f"{CRYPT_REL}/donor/index.json"), "Donor_Index not found"),
    "donor-file-missing": Row(_unlink(f"{CRYPT_REL}/donor/MSFT.csv"), "MSFT.csv"),
    "donor-sha256": Row(_write(f"{CRYPT_REL}/donor/YHOO.csv", b"tampered\n"), "SHA-256"),
    "error-page-missing": Row(_unlink(f"{CRYPT_REL}/error-404.html"), "Error_Page not found"),
    "evidence-index-missing": Row(
        _unlink(f"evidence/{SLUG}/index.json"), "Evidence_Index not found"
    ),
    "bad-url": Row(lambda r: None, "--url 'ftp://example.org'", url="ftp://example.org"),
    "server-missing": Row(_unlink(f"{CRYPT_REL}/server.py"), "server.py: server not found"),
}


@pytest.mark.parametrize("row", list(PREFLIGHT_ROWS.values()), ids=list(PREFLIGHT_ROWS))
@pytest.mark.usefixtures("no_launch")
def test_preflight_row_exits_2_and_writes_nothing(root: Path, row: Row) -> None:
    """Req 1.2, 1.3: the failed check is named, exit 2, no process or socket, no file."""
    row.breaks(root)
    before = _snapshot(root)
    outcome = pulse(SLUG, row.url, 1, 0, PulseDeps(root=root))
    assert outcome.code == 2
    assert outcome.lines == []
    assert len(outcome.errors) == 1, outcome.errors
    assert outcome.errors[0].startswith("error: preflight: ")
    assert row.needle in outcome.errors[0]
    assert _snapshot(root) == before


@pytest.mark.usefixtures("no_launch")
def test_missing_hypothesis_exits_2_naming_the_install_command(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Req 1.2, 1.3: the `hypothesis` row names `pip install -e ".[pulse]"`."""
    import importlib.util

    real = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name, *a: None if name == "hypothesis" else real(name, *a),
    )
    before = _snapshot(root)
    outcome = pulse(SLUG, None, 1, 0, PulseDeps(root=root))
    assert outcome.code == 2
    assert outcome.errors == [
        'error: preflight: hypothesis: package not importable; install it with pip install -e ".[pulse]"'
    ]
    assert _snapshot(root) == before


@pytest.mark.usefixtures("no_launch")
def test_preflight_lists_every_failure_redacted(root: Path) -> None:
    """Req 1.3, 1.6: several failures, one redacted line each; the tmp root path never printed."""
    PREFLIGHT_ROWS["error-page-missing"].breaks(root)
    PREFLIGHT_ROWS["evidence-index-missing"].breaks(root)
    redactor = Redactor(api_key=None, home=root)
    outcome = pulse(SLUG, None, 1, 0, PulseDeps(root=root, redactor=redactor))
    assert outcome.code == 2
    assert len(outcome.errors) == 2, outcome.errors
    assert all("~/crypt/" in e or "~/evidence/" in e for e in outcome.errors), outcome.errors
    assert not any(root.as_posix() in e or str(root) in e for e in outcome.errors)


# --- Exit 2: Remote_Target donor mismatch (Req 2.4) --------------------------------------------


def test_remote_donor_mismatch_exits_2_and_writes_nothing(root: Path) -> None:
    """Req 2.4: the Target's header differs from the tmp Donor_Index: both values, exit 2."""
    index_path = root / "crypt" / SLUG / "donor" / "index.json"
    index = json.loads(index_path.read_text("utf-8"))
    served = index["entries"]["AAPL"]["served_timestamp"]
    index["entries"]["AAPL"]["served_timestamp"] = "20000101000000"
    index_path.write_text(json.dumps(index), "utf-8")
    before = _snapshot(root)
    sent: list[tuple[str, str]] = []
    deps = PulseDeps(
        root=root,
        transport=httpx.MockTransport(_reference_handler()),
        on_send=lambda prop, target: sent.append((prop, target)),
    )

    outcome = pulse(SLUG, URL, 1, 0, deps)

    assert outcome.code == 2
    assert outcome.lines == []
    assert len(outcome.errors) == 1
    error = outcome.errors[0]
    assert error.startswith("error: target: target serves different donor data")
    assert "/20000101000000" in error and f"/{served}" in error
    assert [prop for prop, _ in sent] == ["demo"]  # no Property ran
    assert _snapshot(root) == before


# --- Exit 1: Flatlines (Req 2.5) ---------------------------------------------------------------


def _assert_flatline_record(root: Path, outcome: PulseOutcome) -> dict[str, Any]:
    assert outcome.code == 1
    assert any(e.startswith("error: target: flatline: ") for e in outcome.errors), outcome.errors
    record = json.loads(_record_path(root).read_bytes())
    assert record["overall"] == "flatline"
    assert [p["id"] for p in record["properties"]] == PL_IDS
    assert all(p["status"] == "not_run" and p["examples_run"] == 0 for p in record["properties"])
    assert record["failed"] == [] and record["gaps"] == [] and record["beats"] == []
    assert outcome.lines == [line for line in outcome.lines if line.endswith(": not_run")]
    assert len(outcome.lines) == 8
    return record


def test_refused_remote_port_is_a_flatline(root: Path) -> None:
    """Req 2.5: a refused connection to the Demo_Request is no response: Flatline, exit 1."""
    port = free_port()  # nothing listens on it
    url = f"http://127.0.0.1:{port}"
    # Windows retries a refused 127.0.0.1 connect for ~2 s; a short limit keeps it a no-response.
    outcome = pulse(SLUG, url, 1, 0, PulseDeps(root=root, limits=Limits(request=0.2)))
    record = _assert_flatline_record(root, outcome)
    assert record["target"] == url


def test_silent_local_target_is_a_flatline_and_leaves_no_process(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Req 2.5, 2.7: a Local_Target that never answers within `ready` is a Flatline; stopped."""
    shutil.copyfile(SILENT_SERVER, root / "crypt" / SLUG / "server.py")
    procs: list[subprocess.Popen[bytes]] = []
    original = target_module.serve

    def spy(*args: Any, **kwargs: Any) -> subprocess.Popen[bytes]:
        procs.append(original(*args, **kwargs))
        return procs[-1]

    monkeypatch.setattr(target_module, "serve", spy)
    limits = Limits(ready=0.5, request=0.5, stop=5.0)

    outcome = pulse(SLUG, None, 1, 0, PulseDeps(root=root, limits=limits))

    record = _assert_flatline_record(root, outcome)
    assert record["target"] == "local"
    assert len(procs) == 1 and procs[0].poll() is not None


# --- Exit 1, no record: Ctrl+C and an internal error (Req 2.7, 2.8) ----------------------------


class _FakeLocal:
    """Stands in for a started Local_Target; records `stop()`. Requests go to the MockTransport."""

    base = URL

    def __init__(self) -> None:
        self.stopped = 0

    def stop(self) -> None:
        self.stopped += 1


@pytest.mark.parametrize(
    ("raised", "message"),
    [(KeyboardInterrupt, "error: pulse: interrupted"), (RuntimeError, "error: pulse: internal: ")],
    ids=["ctrl-c", "internal-error"],
)
def test_interrupt_or_internal_error_stops_target_and_keeps_record(
    root: Path, monkeypatch: pytest.MonkeyPatch, raised: type[BaseException], message: str
) -> None:
    """Req 2.7, 2.8 (design D4): stop the Local_Target, exit 1, earlier record byte-identical."""
    earlier = b'{"earlier": "record"}\n'
    _record_path(root).write_bytes(earlier)
    before = _snapshot(root)
    local = _FakeLocal()
    monkeypatch.setattr(runner_module, "start_local", lambda *a, **k: local)
    reference = _reference_handler()
    sent: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if sent:  # the Demo_Request passes; the first Property request is interrupted
            raise raised("boom")
        sent.append(str(request.url))
        return reference(request)

    deps = PulseDeps(root=root, transport=httpx.MockTransport(handler))
    outcome = pulse(SLUG, None, 1, 0, deps)

    assert outcome.code == 1
    assert outcome.lines == []
    assert len(outcome.errors) == 1 and outcome.errors[0].startswith(message), outcome.errors
    assert local.stopped == 1
    assert _record_path(root).read_bytes() == earlier
    assert _snapshot(root) == before


# --- One full run: Demo_Request once, write scope, redacted lines (Req 1.4, 1.6, 2.3) ----------


@dataclass(frozen=True)
class FullRun:
    root: Path
    before: dict[str, bytes]
    after: dict[str, bytes]
    sent: list[tuple[str, str]]
    outcome: PulseOutcome


@pytest.fixture(scope="module")
def full_run(tmp_path_factory: pytest.TempPathFactory) -> FullRun:
    """One PL1..PL8 run on a full input copy (capture bodies included, for PL6), `--examples 1`,
    against the reference responder; the redactor hides the word `Shape` so the test can see
    that every console line went through it."""
    base = tmp_path_factory.mktemp("runner-full")
    shutil.copytree(REPO / "tombstones", base / "tombstones")
    shutil.copytree(
        REPO / "crypt" / SLUG,
        base / "crypt" / SLUG,
        ignore=shutil.ignore_patterns("__pycache__", PULSE_FILE),
    )
    shutil.copytree(
        REPO / "evidence" / SLUG, base / "evidence" / SLUG, ignore=shutil.ignore_patterns("cdx")
    )
    before = _snapshot(base)
    sent: list[tuple[str, str]] = []
    deps = PulseDeps(
        root=base,
        transport=httpx.MockTransport(_reference_handler()),
        on_send=lambda prop, target: sent.append((prop, target)),
        redactor=lambda text: text.replace("Shape", "[REDACTED]"),
    )
    outcome = pulse(SLUG, URL, 1, 20261204, deps)
    return FullRun(base, before, _snapshot(base), sent, outcome)


def test_full_run_is_alive_with_one_line_per_property(full_run: FullRun) -> None:
    """Req 1.4: every Property `pass` or `gap`, one line each in PL order, exit 0."""
    outcome = full_run.outcome
    assert outcome.errors == []
    assert outcome.code == 0
    assert [line.split(" ", 1)[0] for line in outcome.lines] == PL_IDS
    assert all(line.endswith((": pass", ": gap")) for line in outcome.lines), outcome.lines


def test_demo_request_sent_exactly_once_and_first(full_run: FullRun) -> None:
    """Req 2.3: the Demo_Request is sent once, before any Property request."""
    demo = "/table.csv?s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv"
    assert full_run.sent[0] == ("demo", demo)
    assert [prop for prop, _ in full_run.sent].count("demo") == 1
    assert len(full_run.sent) > 1


def test_only_the_pulse_record_changed(full_run: FullRun) -> None:
    """Req 1.6: the run created or modified nothing but `crypt/<slug>/pulse.json`."""
    rel = f"crypt/{SLUG}/{PULSE_FILE}"
    changed = {
        key
        for key in full_run.before.keys() | full_run.after.keys()
        if full_run.before.get(key) != full_run.after.get(key)
    }
    assert changed == {rel}
    assert json.loads(full_run.after[rel])["overall"] == "alive"


def test_console_lines_are_redacted(full_run: FullRun) -> None:
    """Req 1.6: every console line passed through the Redactor."""
    assert full_run.outcome.lines[0] == "PL1 [REDACTED]: pass"
    assert not any("Shape" in line for line in full_run.outcome.lines)


# --- Req 1.7: other commands work without hypothesis -------------------------------------------

BLOCKED = (
    "import sys; sys.modules['hypothesis'] = None; sys.argv = ['revenant', 'exhume', '--help']; "
    "from revenant.cli import main; main()"
)


def test_exhume_help_works_without_hypothesis() -> None:
    """Req 1.7: with `hypothesis` unimportable, `revenant exhume --help` still works."""
    # The child writes UTF-8 (Rich box characters); decode it as UTF-8 whatever the console
    # code page is (cp1252 on a default Windows terminal).
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    result = subprocess.run(
        [sys.executable, "-B", "-c", BLOCKED],
        check=False,
        cwd=REPO,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "exhume" in result.stdout.lower()
    assert "max-captures" in result.stdout
