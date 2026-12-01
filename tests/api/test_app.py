"""Property tests and examples for the Graveyard_App (graveyard Req 1)."""

from __future__ import annotations

import string
import tomllib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hypothesis import event, given, settings
from hypothesis import strategies as st

from revenant.api.app import app as graveyard_app
from revenant.api.app import dist_file, load_revenant, resolve_root

DIST_FILES = ("index.html", "favicon.svg", "assets/app.js")


@pytest.fixture(scope="module")
def dist(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A small `web/dist/` in a temp dir, next to a secret file and a look-alike sibling folder.

    Module-scoped (built with `tmp_path_factory`) so Hypothesis does not re-use a function-scoped
    fixture across examples.
    """
    base = tmp_path_factory.mktemp("graveyard-dist")
    (base / "secret.txt").write_text("secret", encoding="utf-8")
    (base / "dist-evil").mkdir()
    (base / "dist-evil" / "index.html").write_text("evil", encoding="utf-8")
    root = base / "dist"
    for name in DIST_FILES:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(name, encoding="utf-8")
    return root


def _path_strategy(dist: Path) -> st.SearchStrategy[str]:
    secret = dist.parent / "secret.txt"
    prefixes = st.sampled_from(
        [
            "",
            "/",
            "//",
            "\\",
            "%2f",
            "%5c",
            "C:",
            "C:\\",
            "C:/",
            "c%3a/",
            str(secret),
            str(dist.resolve()),
            secret.as_posix(),
        ]
    )
    segments = st.sampled_from(
        [
            "..",
            "%2e%2e",
            "%2E%2E",
            ".%2e",
            "%252e",
            "%252e%252e",
            ".",
            "",
            "dist",
            "dist-evil",
            "secret.txt",
            "index.html",
            "favicon.svg",
            "assets",
            "app.js",
        ]
    )
    separators = st.sampled_from(["", "/", "\\", "%2f", "%5c", "%252f"])
    return st.builds(
        lambda prefix, parts: prefix + "".join(sep + segment for sep, segment in parts),
        prefixes,
        st.lists(st.tuples(separators, segments), max_size=6),
    )


# Feature: graveyard, Property 1: dist_file containment
@settings(max_examples=100)
@given(data=st.data())
def test_dist_file_containment(dist: Path, data: st.DataObject) -> None:
    """**Validates: Requirements 1.4, 1.10**"""
    path = data.draw(_path_strategy(dist), label="path")
    hit = dist_file(dist, path)
    if hit is not None:
        assert hit.is_file()
        assert hit.is_relative_to(dist.resolve())


def test_dist_file_finds_real_files_and_not_the_secret(dist: Path) -> None:
    """Guards Property 1 against a vacuous pass: real names hit, escapes miss."""
    for name in DIST_FILES:
        assert dist_file(dist, "/" + name) == (dist / name).resolve()
    assert dist_file(dist, "/assets\\app.js") == (dist / "assets" / "app.js").resolve()
    escapes = (
        "/../secret.txt",
        "/%2e%2e/secret.txt",
        "/..\\secret.txt",
        "/../dist-evil/index.html",
        str(dist.parent / "secret.txt"),
    )
    for escape in escapes:
        assert dist_file(dist, escape) is None
    assert dist_file(dist, "/assets") is None


TOMBSTONE = resolve_root() / "tombstones" / "yahoo-finance-ichart.toml"
DONOR_SYMBOLS: list[str] = tomllib.loads(TOMBSTONE.read_text(encoding="utf-8"))["donor_symbols"]
JUNK_ALPHABET = string.ascii_letters + string.digits + "^.-=&%+ "


@pytest.fixture(scope="module")
def graveyard_client() -> TestClient:
    """TestClient on the Graveyard_App (`revenant.api.app:app`). The revenant reads only crypt/ on disk."""
    return TestClient(graveyard_app)


@pytest.fixture(scope="module")
def revenant_client() -> TestClient:
    """TestClient on the Revenant_Server's own app, loaded from the same Repository_Root."""
    return TestClient(load_revenant(resolve_root()))


def _number(low: int, high: int) -> st.SearchStrategy[str | None]:
    """A query value: omitted (None), empty, or an integer written as text."""
    return st.one_of(st.none(), st.just(""), st.integers(low, high).map(str))


def _query() -> st.SearchStrategy[dict[str, str]]:
    # Donor symbols weighted 3:1 over junk so the 200 CSV path is exercised, not only 404s.
    donors = st.sampled_from(DONOR_SYMBOLS)
    symbols = st.one_of(donors, donors, donors, st.text(alphabet=JUNK_ALPHABET, max_size=8))
    fields = st.fixed_dictionaries(
        {
            "s": st.one_of(st.none(), symbols),
            "a": _number(-2, 13),
            "b": _number(0, 32),
            "c": _number(2003, 2018),
            "d": _number(-2, 13),
            "e": _number(0, 32),
            "f": _number(2003, 2018),
            "g": st.sampled_from([None, "", "d", "d", "w", "m"]),
            "ignore": st.sampled_from([None, ".csv"]),
        }
    )
    return fields.map(lambda raw: {key: value for key, value in raw.items() if value is not None})


# Feature: graveyard, Property 3: Fall-through equality
@settings(max_examples=50, deadline=None)
@given(params=_query())
def test_fall_through_equality(
    graveyard_client: TestClient, revenant_client: TestClient, params: dict[str, str]
) -> None:
    """**Validates: Requirements 1.7, 1.8**"""
    via_graveyard = graveyard_client.get("/table.csv", params=params)
    via_revenant = revenant_client.get("/table.csv", params=params)
    event(f"status {via_revenant.status_code}")
    assert via_graveyard.status_code == via_revenant.status_code
    assert via_graveyard.headers.get("content-type") == via_revenant.headers.get("content-type")
    assert via_graveyard.headers.get("x-revenant-donor") == via_revenant.headers.get(
        "x-revenant-donor"
    )
    assert via_graveyard.content == via_revenant.content
