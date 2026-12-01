"""Property tests and examples for the Graveyard_App (graveyard Req 1)."""

from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from revenant.api.app import dist_file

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
