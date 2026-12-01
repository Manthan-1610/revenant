"""Preflight examples: committed inputs pass, breakages are all listed, parse_url (Req 1.2, 1.3)."""

from __future__ import annotations

import contextlib
import importlib.util
import json
import shutil
import tempfile
from pathlib import Path
from unittest import mock

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from revenant.pulse.errors import PulseError
from revenant.pulse.preflight import INSTALL_HINT, RemoteSpec, parse_url, preflight

REPO = Path(__file__).resolve().parents[2]
SLUG = "yahoo-finance-ichart"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """A copy of the committed inputs: tombstones/, crypt/<slug>/, evidence/<slug>/ without cdx/."""
    shutil.copytree(REPO / "tombstones", tmp_path / "tombstones")
    shutil.copytree(
        REPO / "crypt" / SLUG,
        tmp_path / "crypt" / SLUG,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    shutil.copytree(
        REPO / "evidence" / SLUG, tmp_path / "evidence" / SLUG, ignore=shutil.ignore_patterns("cdx")
    )
    return tmp_path


def _snapshot(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _problems(root: Path, url: str | None = None) -> list[str]:
    with pytest.raises(PulseError) as info:
        preflight(SLUG, url, root)
    assert info.value.stage == "preflight"
    assert info.value.code == 2
    return info.value.message.splitlines()


def test_committed_inputs_pass(root: Path) -> None:
    before = _snapshot(root)
    inputs = preflight(SLUG, None, root)
    assert inputs.remote is None
    assert sorted(inputs.donor_bytes) == sorted(inputs.donor_index.entries)
    assert inputs.oracle.header == "Date,Open,High,Low,Close,Volume,Adj Close"
    assert inputs.evidence_root == root / "evidence" / SLUG
    assert len(inputs.index.entries) == 160
    assert inputs.error_page == (root / "crypt" / SLUG / "error-404.html").read_bytes()
    assert _snapshot(root) == before


def test_url_given_does_not_need_server(root: Path) -> None:
    (root / "crypt" / SLUG / "server.py").unlink()
    inputs = preflight(SLUG, "http://127.0.0.1:8000", root)
    assert inputs.remote == RemoteSpec("http", "127.0.0.1", 8000, "")


def test_every_failure_listed(root: Path) -> None:
    slug_dir = root / "crypt" / SLUG
    (slug_dir / "server.py").unlink()
    (slug_dir / "error-404.html").unlink()
    (root / "evidence" / SLUG / "index.json").unlink()
    (slug_dir / "donor" / "MSFT.csv").write_bytes(b"tampered\n")
    contract = json.loads((slug_dir / "contract.json").read_text("utf-8"))
    contract["months"]["indexing"] = "undetermined"
    (slug_dir / "contract.json").write_text(json.dumps(contract), "utf-8")
    before = _snapshot(root)

    problems = _problems(root)

    assert len(problems) == 5, problems
    assert any("server.py" in p for p in problems)
    assert any("error-404.html" in p for p in problems)
    assert any("index.json" in p and "Evidence_Index" in p for p in problems)
    assert any("MSFT.csv" in p and "SHA-256" in p for p in problems)
    assert any("months.indexing" in p and "undetermined" in p for p in problems)
    assert _snapshot(root) == before


def test_missing_tombstone_and_contract(root: Path) -> None:
    (root / "tombstones" / f"{SLUG}.toml").unlink()
    (root / "crypt" / SLUG / "contract.json").unlink()
    problems = _problems(root)
    assert len(problems) == 2, problems
    assert any(f"{SLUG}.toml" in p for p in problems)
    assert any("contract.json" in p for p in problems)


def test_missing_tombstone_still_checks_contract(root: Path) -> None:
    (root / "tombstones" / f"{SLUG}.toml").unlink()
    contract_path = root / "crypt" / SLUG / "contract.json"
    contract = json.loads(contract_path.read_text("utf-8"))
    contract["months"]["indexing"] = "undetermined"
    contract_path.write_text(json.dumps(contract), "utf-8")
    problems = _problems(root)
    assert len(problems) == 2, problems
    assert any(f"{SLUG}.toml" in p for p in problems)
    assert any("months.indexing" in p and "undetermined" in p for p in problems)


def test_missing_hypothesis_names_install_command(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name, *a: None if name == "hypothesis" else real(name, *a),
    )
    assert _problems(root) == [
        'hypothesis: package not importable; install it with pip install -e ".[pulse]"'
    ]


def test_bad_url_named(root: Path) -> None:
    assert _problems(root, "ftp://example.org") == [
        "--url 'ftp://example.org': needs scheme http or https, a host, and no query or fragment"
    ]


@pytest.fixture(scope="module")
def template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A pristine minimal tree: only the files preflight reads."""
    base = tmp_path_factory.mktemp("p9-template")
    (base / "tombstones").mkdir()
    shutil.copy2(REPO / "tombstones" / f"{SLUG}.toml", base / "tombstones")
    slug_dir = base / "crypt" / SLUG
    shutil.copytree(REPO / "crypt" / SLUG / "donor", slug_dir / "donor")
    for name in ("contract.json", "error-404.html", "server.py"):
        shutil.copy2(REPO / "crypt" / SLUG / name, slug_dir / name)
    (base / "evidence" / SLUG).mkdir(parents=True)
    shutil.copy2(REPO / "evidence" / SLUG / "index.json", base / "evidence" / SLUG)
    return base


DONOR_FILES = {"AAPL": "AAPL.csv", "MSFT": "MSFT.csv", "YHOO": "YHOO.csv", "^GSPC": "%5EGSPC.csv"}
BAD_URLS = ["ftp://example.org", "127.0.0.1:8000", "http://", "http://example.org?s=AAPL"]


@st.composite
def breakages(draw: st.DrawFn) -> dict[str, object]:
    """A subset of breakages; mutually exclusive ones share one key."""
    donors = draw(st.sampled_from([None, "missing_index", "files"]))
    files: dict[str, str] = {}
    if donors == "files":
        files = draw(
            st.dictionaries(
                st.sampled_from(sorted(DONOR_FILES)),
                st.sampled_from(["missing", "tampered"]),
                min_size=1,
            )
        )
    return {
        "tombstone": draw(st.sampled_from([None, "missing", "invalid"])),
        "contract": draw(st.sampled_from([None, "missing", "invalid", "months"])),
        "donor_index_missing": donors == "missing_index",
        "donor_files": files,
        "error_page": draw(st.booleans()),
        "evidence_index": draw(st.booleans()),
        "url": draw(st.sampled_from([None, "http://127.0.0.1:8000", *BAD_URLS])),
        "server": draw(st.booleans()),
        "hypothesis": draw(st.booleans()),
    }


def _break(root: Path, b: dict[str, object]) -> list[str]:
    """Inject the breakages into `root`; return one expected substring per breakage."""
    slug_dir = root / "crypt" / SLUG
    expected: list[str] = []
    tombstone = root / "tombstones" / f"{SLUG}.toml"
    if b["tombstone"] == "missing":
        tombstone.unlink()
    elif b["tombstone"] == "invalid":
        tombstone.write_text("slug = [\n", "utf-8")
    if b["tombstone"]:
        expected.append(f"{SLUG}.toml")
    contract = slug_dir / "contract.json"
    if b["contract"] == "missing":
        contract.unlink()
        expected.append(contract.as_posix())
    elif b["contract"] == "invalid":
        contract.write_text("{}", "utf-8")
        expected.append(contract.as_posix())
    elif b["contract"] == "months":
        data = json.loads(contract.read_text("utf-8"))
        data["months"]["indexing"] = "undetermined"
        contract.write_text(json.dumps(data), "utf-8")
        expected.append("months.indexing: 'undetermined'")
    if b["donor_index_missing"]:
        (slug_dir / "donor" / "index.json").unlink()
        expected.append((slug_dir / "donor" / "index.json").as_posix())
    files = b["donor_files"]
    assert isinstance(files, dict)
    for symbol, kind in files.items():
        file = slug_dir / "donor" / DONOR_FILES[symbol]
        if kind == "missing":
            file.unlink()
        else:
            file.write_bytes(b"tampered\n")
        expected.append(file.as_posix())
    if b["error_page"]:
        (slug_dir / "error-404.html").unlink()
        expected.append((slug_dir / "error-404.html").as_posix())
    if b["evidence_index"]:
        (root / "evidence" / SLUG / "index.json").unlink()
        expected.append((root / "evidence" / SLUG / "index.json").as_posix())
    if b["url"] in BAD_URLS:
        expected.append(f"--url {b['url']!r}")
    if b["server"]:
        (slug_dir / "server.py").unlink()
        if b["url"] is None:
            expected.append((slug_dir / "server.py").as_posix())
    if b["hypothesis"]:
        expected.append(INSTALL_HINT)
    return expected


# Feature: pulse, Property 9 (P9): Preflight lists every failed check and touches nothing
# 20 examples keep P9 within its 3 s share of the 60 s test budget (tasks.md, Execution rules).
@settings(max_examples=20, deadline=None)
@given(b=breakages())
def test_p9_preflight_lists_every_failure_and_touches_nothing(
    template: Path, b: dict[str, object]
) -> None:
    """**Validates: Requirements 1.2, 1.3**"""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "tree"
        shutil.copytree(template, root)
        expected = _break(root, b)
        assume(expected)
        before = _snapshot(root)
        real = importlib.util.find_spec

        def find_spec(name: str, *args: object) -> object:
            return None if name == "hypothesis" else real(name, *args)

        with contextlib.ExitStack() as stack:
            if b["hypothesis"]:
                stack.enter_context(mock.patch.object(importlib.util, "find_spec", find_spec))
            with pytest.raises(PulseError) as info:
                preflight(SLUG, b["url"], root)  # type: ignore[arg-type]
        assert info.value.stage == "preflight"
        assert info.value.code == 2
        lines = info.value.message.splitlines()
        assert len(lines) == len(expected), (expected, lines)
        for needle in expected:
            assert sum(needle in line for line in lines) == 1, (needle, lines)
        assert _snapshot(root) == before


@pytest.mark.parametrize(
    ("text", "display", "path"),
    [
        ("http://127.0.0.1:8000", "http://127.0.0.1:8000", ""),
        ("http://localhost", "http://localhost:80", ""),
        ("https://revenant.example.org/", "https://revenant.example.org:443", ""),
        ("HTTP://Example.ORG:9", "http://example.org:9", ""),
        ("http://[::1]:8080", "http://[::1]:8080", ""),
        ("https://demo.example.org/revenant", "https://demo.example.org:443", "/revenant"),
        ("https://demo.example.org/revenant/", "https://demo.example.org:443", "/revenant"),
        ("http://127.0.0.1:9000/a/b//", "http://127.0.0.1:9000", "/a/b"),
    ],
)
def test_parse_url_accepts(text: str, display: str, path: str) -> None:
    spec = parse_url(text)
    assert spec is not None
    assert spec.display() == display  # the Pulse_Record target never carries the path
    assert spec.path == path
    assert spec.base() == display + path
    assert not spec.path.endswith("/")


@pytest.mark.parametrize(
    "text",
    [
        "",
        "127.0.0.1:8000",
        "ftp://example.org",
        "http://",
        "http:///table.csv",
        "http://example.org?s=AAPL",
        "http://example.org/?",
        "http://example.org#top",
        "http://example.org/revenant?s=AAPL",
        "http://example.org/revenant/#top",
        "http://example.org:notaport",
    ],
)
def test_parse_url_rejects(text: str) -> None:
    assert parse_url(text) is None
