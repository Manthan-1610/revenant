"""Property tests and examples for the Graveyard_App (graveyard Req 1)."""

from __future__ import annotations

import asyncio
import shutil
import string
import tomllib
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from hypothesis import event, given, settings
from hypothesis import strategies as st
from starlette.types import ASGIApp

from revenant.api.app import DistOrRevenant, create_app, dist_file, load_revenant, resolve_root
from revenant.api.app import app as graveyard_app
from revenant.api.graveyard import CRYPT, build_graveyard
from tests.api.helpers import REPO, assert_no_private_data, copy_graveyard_inputs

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


# ---------------------------------------------------------------------------------------------
# Examples (task 2.4)
# ---------------------------------------------------------------------------------------------

DEMO_QUERY = "s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv"
CHANGED_NAME = "Yahoo Finance historical prices (tmp copy)"


def _same_four(left: Response, right: Response) -> None:
    """Req 1.7: status, Content-Type, X-Revenant-Donor and body bytes all equal."""
    assert left.status_code == right.status_code
    assert left.headers.get("content-type") == right.headers.get("content-type")
    assert left.headers.get("x-revenant-donor") == right.headers.get("x-revenant-donor")
    assert left.content == right.content


@pytest.mark.parametrize(
    "query",
    [DEMO_QUERY, DEMO_QUERY.replace("s=AAPL", "s=ZZZZ"), DEMO_QUERY.replace("g=d", "g=w")],
    ids=["demo", "unknown_symbol", "weekly"],
)
def test_req_1_8_three_requests_fall_through(
    graveyard_client: TestClient, revenant_client: TestClient, query: str
) -> None:
    via_graveyard = graveyard_client.get(f"/table.csv?{query}")
    via_revenant = revenant_client.get(f"/table.csv?{query}")
    _same_four(via_graveyard, via_revenant)
    if query == DEMO_QUERY:
        assert via_graveyard.status_code == 200
        assert via_graveyard.headers["content-type"].startswith("text/csv")


def _copy_root(dest: Path) -> Path:
    """A Repository_Root copy: all of crypt/yahoo-finance-ichart/ plus the Req 2.1 files, no web/."""
    shutil.copytree(
        REPO / CRYPT,
        dest / CRYPT,
        ignore=shutil.ignore_patterns("__pycache__", "reanimate.log"),
    )
    return copy_graveyard_inputs(dest)


def _asgi_get(asgi: ASGIApp, path: str, raw_path: str) -> tuple[int, bytes]:
    """Send one GET with a hand-built scope, so `..` and `%2e%2e` reach the app unnormalized."""
    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": raw_path.encode("latin-1"),
        "root_path": "",
        "query_string": b"",
        "headers": [(b"host", b"testserver")],
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
    }
    messages: list[dict[str, Any]] = []

    async def run() -> None:
        # Starlette responses poll `receive` for `http.disconnect`; send the request once, then
        # report a disconnect only after the response body is complete.
        done = asyncio.Event()
        requested = False

        async def receive() -> dict[str, Any]:
            nonlocal requested
            if not requested:
                requested = True
                return {"type": "http.request", "body": b"", "more_body": False}
            await done.wait()
            return {"type": "http.disconnect"}

        async def send(message: dict[str, Any]) -> None:
            messages.append(message)
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                done.set()

        await asgi(scope, receive, send)

    asyncio.run(run())
    start = next(m for m in messages if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    return start["status"], body


@pytest.fixture(scope="module")
def dist_or_revenant(tmp_path_factory: pytest.TempPathFactory) -> tuple[DistOrRevenant, Path]:
    """`DistOrRevenant` over a tmp `web/dist/`, with `pyproject.toml` copies one and two levels up.

    The copies make an escape observable: if `..` got out of `dist`, the body would be those bytes.
    """
    base = tmp_path_factory.mktemp("graveyard-root")
    dist = base / "web" / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>dist</title>", encoding="utf-8")
    shutil.copyfile(REPO / "pyproject.toml", base / "pyproject.toml")
    shutil.copyfile(REPO / "pyproject.toml", base / "web" / "pyproject.toml")
    return DistOrRevenant(dist, load_revenant(REPO)), dist


def test_req_1_10_hand_built_scope_reaches_dist(
    dist_or_revenant: tuple[DistOrRevenant, Path],
) -> None:
    """Control: the hand-built scope does serve a real dist file, so the escape test is not vacuous."""
    asgi, dist = dist_or_revenant
    status, body = _asgi_get(asgi, "/index.html", "/index.html")
    assert status == 200
    assert body == (dist / "index.html").read_bytes()


@pytest.mark.parametrize(
    ("path", "raw_path"),
    [
        ("/../pyproject.toml", "/../pyproject.toml"),
        ("/../pyproject.toml", "/%2e%2e/pyproject.toml"),
        ("/%2e%2e/pyproject.toml", "/%2e%2e/pyproject.toml"),
    ],
    ids=["dotdot", "encoded-raw", "encoded-both"],
)
def test_req_1_10_traversal_does_not_leak(
    dist_or_revenant: tuple[DistOrRevenant, Path], path: str, raw_path: str
) -> None:
    asgi, _ = dist_or_revenant
    _, body = _asgi_get(asgi, path, raw_path)
    assert body != (REPO / "pyproject.toml").read_bytes()


def test_req_1_9_fallback_page_without_dist(tmp_path: Path) -> None:
    root = _copy_root(tmp_path / "root")
    assert not (root / "web" / "dist").exists()
    response = TestClient(create_app(root)).get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "yahoo-finance-ichart" in response.text
    assert 'href="/api/graveyard"' in response.text


def test_req_1_11_revenant_root_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _copy_root(tmp_path / "root")
    tombstone = root / "tombstones" / "yahoo-finance-ichart.toml"
    original = tombstone.read_text(encoding="utf-8")
    changed = original.replace(
        'name = "Yahoo Finance historical prices"', f'name = "{CHANGED_NAME}"'
    )
    assert changed != original
    tombstone.write_text(changed, encoding="utf-8")
    monkeypatch.setenv("REVENANT_ROOT", str(root))

    assert resolve_root() == root
    response = TestClient(create_app(resolve_root())).get("/api/graveyard")
    assert response.status_code == 200
    assert response.json() == build_graveyard(root).model_dump(mode="json")
    assert response.json()["tombstone"]["name"] == CHANGED_NAME


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_req_1_1_docs_paths_reach_revenant(
    graveyard_client: TestClient, revenant_client: TestClient, path: str
) -> None:
    assert (graveyard_app.docs_url, graveyard_app.redoc_url, graveyard_app.openapi_url) == (
        None,
        None,
        None,
    )
    _same_four(graveyard_client.get(path), revenant_client.get(path))


def test_req_1_2_api_graveyard(graveyard_client: TestClient) -> None:
    response = graveyard_client.get("/api/graveyard")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert "x-revenant-donor" not in response.headers
    body = response.json()
    assert body == build_graveyard(resolve_root()).model_dump(mode="json")
    assert_no_private_data(body)  # Req 2.12 on the served response


def _snapshot(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(folder.iterdir()) if p.is_file()}


def test_req_1_6_load_revenant_writes_nothing() -> None:
    server = REPO / CRYPT / "server.py"
    pycache = REPO / CRYPT / "__pycache__"
    server_before = server.read_bytes()
    pycache_before = _snapshot(pycache) if pycache.is_dir() else {}

    load_revenant(REPO)

    assert server.read_bytes() == server_before
    pycache_after = _snapshot(pycache) if pycache.is_dir() else {}
    assert pycache_after == pycache_before


# Req 1.12, 1.13: HEAD on the UI routes answers like GET with an empty body.


def _same_head(head: Response, get: Response) -> None:
    """Req 1.12: HEAD has the GET status and Content-Type, and no body."""
    assert head.status_code == get.status_code == 200
    assert head.headers["content-type"] == get.headers["content-type"]
    assert head.content == b""
    assert "x-revenant-donor" not in head.headers


@pytest.fixture(scope="module")
def root_with_dist(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A Repository_Root copy with a small `web/dist/` (index.html and favicon.svg)."""
    root = _copy_root(tmp_path_factory.mktemp("graveyard-head") / "root")
    dist = root / "web" / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>dist</title>", encoding="utf-8")
    (dist / "favicon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    return root


def test_req_1_13_head_index_with_dist(root_with_dist: Path) -> None:
    client = TestClient(create_app(root_with_dist))
    get = client.get("/")
    assert get.content == (root_with_dist / "web" / "dist" / "index.html").read_bytes()
    _same_head(client.head("/"), get)


def test_req_1_13_head_index_without_dist(tmp_path: Path) -> None:
    root = _copy_root(tmp_path / "root")
    assert not (root / "web" / "dist").exists()
    client = TestClient(create_app(root))
    get = client.get("/")
    assert "yahoo-finance-ichart" in get.text  # the fallback page
    _same_head(client.head("/"), get)


def test_req_1_13_head_api_graveyard(graveyard_client: TestClient) -> None:
    _same_head(graveyard_client.head("/api/graveyard"), graveyard_client.get("/api/graveyard"))


def test_req_1_13_head_dist_file(root_with_dist: Path) -> None:
    client = TestClient(create_app(root_with_dist))
    get = client.get("/favicon.svg")
    assert get.content == (root_with_dist / "web" / "dist" / "favicon.svg").read_bytes()
    _same_head(client.head("/favicon.svg"), get)


def test_req_1_13_head_table_csv_reaches_revenant(
    graveyard_client: TestClient, revenant_client: TestClient
) -> None:
    via_graveyard = graveyard_client.head(f"/table.csv?{DEMO_QUERY}")
    via_revenant = revenant_client.head(f"/table.csv?{DEMO_QUERY}")
    _same_four(via_graveyard, via_revenant)
