"""Preflight examples: committed inputs pass, breakages are all listed, parse_url (Req 1.2, 1.3)."""

from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

import pytest

from revenant.pulse.errors import PulseError
from revenant.pulse.preflight import RemoteSpec, parse_url, preflight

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
    assert inputs.remote == RemoteSpec("http", "127.0.0.1", 8000)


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


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("http://127.0.0.1:8000", "http://127.0.0.1:8000"),
        ("http://localhost", "http://localhost:80"),
        ("https://revenant.example.org/", "https://revenant.example.org:443"),
        ("HTTP://Example.ORG:9", "http://example.org:9"),
        ("http://[::1]:8080", "http://[::1]:8080"),
    ],
)
def test_parse_url_accepts(text: str, expected: str) -> None:
    spec = parse_url(text)
    assert spec is not None
    assert spec.display() == expected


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
        "http://example.org:notaport",
    ],
)
def test_parse_url_rejects(text: str) -> None:
    assert parse_url(text) is None
