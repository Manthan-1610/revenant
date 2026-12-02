"""The Graveyard_App: page, `/api/graveyard` and the revenant on one origin (graveyard spec, Req 1).

`uvicorn revenant.api.app:app` serves:
- GET `/api/graveyard`: the Graveyard_Document, built once at startup (Req 1.2);
- GET `/`: `web/dist/index.html`, or a small fallback page when no build exists (Req 1.3, 1.5);
- HEAD on those two paths: the GET status and headers with an empty body (Req 1.12);
- any file inside `web/dist/` (Req 1.4);
- everything else: the unmodified Revenant_Server from `crypt/yahoo-finance-ichart/server.py`,
  loaded from its file path without import machinery and without writing anything (Req 1.6, 1.7).

UI_Routes add no `X-Revenant-Donor` header; only the Revenant_Server sets it.
"""

from __future__ import annotations

import os
import types
from pathlib import Path
from urllib.parse import unquote

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from starlette.responses import FileResponse
from starlette.types import ASGIApp, Receive, Scope, Send

import revenant
from revenant.api.graveyard import CRYPT, build_graveyard

SERVER = f"{CRYPT}/server.py"
REVENANT_MODULE = "revenant_crypt_yahoo_finance_ichart"
DIST = "web/dist"

FALLBACK_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Revenant: the Yahoo Finance API, resurrected</title>
</head>
<body>
<h1>Revenant: yahoo-finance-ichart</h1>
<p>The page build (<code>web/dist/</code>) is missing. The resurrected API still answers at
<code>/table.csv</code>.</p>
<p><a href="/api/graveyard">/api/graveyard</a></p>
</body>
</html>
"""


def resolve_root() -> Path:
    """Repository_Root: `REVENANT_ROOT` when set, else the parent of the `revenant` package."""
    env = os.environ.get("REVENANT_ROOT")
    if env:
        return Path(env)
    return Path(revenant.__file__).parent.parent


def load_revenant(root: Path) -> FastAPI:
    """Run `crypt/yahoo-finance-ichart/server.py` in a fresh module and return its `app` (Req 1.6).

    The file is read, compiled and executed in memory: no `sys.modules` entry, no `__pycache__`,
    no write to the file. `__file__` is the real path, so `Path(__file__).parent` still works.
    """
    path = (root / SERVER).resolve()
    code = compile(path.read_bytes(), str(path), "exec")
    module = types.ModuleType(REVENANT_MODULE)
    module.__file__ = str(path)
    exec(code, module.__dict__)  # noqa: S102 - the committed revenant, run unmodified (Req 1.6)
    revenant_app: FastAPI = module.app
    return revenant_app


def dist_file(dist: Path, path: str) -> Path | None:
    """The regular file inside `dist` that request `path` names, else None (Req 1.4).

    Percent-escapes are decoded and backslashes read as `/` before `..` is resolved, so
    `%2e%2e`, `..\\` and absolute or drive-letter paths cannot escape `dist`.
    """
    relative = unquote(path).replace("\\", "/").lstrip("/")
    try:
        base = dist.resolve()
        candidate = (base / relative).resolve()
        if candidate.is_relative_to(base) and candidate.is_file():
            return candidate
    except (OSError, ValueError):
        return None
    return None


class DistOrRevenant:
    """Serve a file from `web/dist/` when the request names one; send everything else to the revenant.

    A file is served only for `http` GET/HEAD and only when both `scope["path"]` and the raw,
    undecoded `scope["raw_path"]` name a file inside `dist`. Misses, other methods and other
    scope types (such as `lifespan`) reach the revenant untouched (Req 1.7).
    """

    def __init__(self, dist: Path, revenant: ASGIApp) -> None:
        self.dist = dist
        self.revenant = revenant

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] in ("GET", "HEAD"):
            path: str = scope["path"]
            raw = scope.get("raw_path")
            raw_path = raw.decode("latin-1") if raw is not None else path
            hit = dist_file(self.dist, path)
            if hit is not None and dist_file(self.dist, raw_path) is not None:
                await FileResponse(hit)(scope, receive, send)
                return
        await self.revenant(scope, receive, send)


def for_method(request: Request, response: Response) -> Response:
    """`response` for GET; for HEAD, its status and headers with an empty body (Req 1.12).

    The headers keep the GET `Content-Type` and `Content-Length`, as HTTP asks of HEAD.
    """
    if request.method != "HEAD":
        return response
    return Response(status_code=response.status_code, headers=dict(response.headers))


def create_app(root: Path) -> FastAPI:
    """Build the Graveyard_App for Repository_Root `root`.

    The document is built once; a GraveyardError propagates so startup fails loudly instead of
    serving a half page.
    """
    doc = build_graveyard(root)
    document = doc.model_dump(mode="json")
    dist = root / DIST
    index_html = dist / "index.html"
    revenant_app = load_revenant(root)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    # `@app.get` adds no HEAD route, so HEAD used to fall through to the revenant mount (404).
    @app.api_route("/api/graveyard", methods=["GET", "HEAD"], response_model=None)
    def graveyard(request: Request) -> Response:
        return for_method(request, JSONResponse(document))

    @app.api_route("/", methods=["GET", "HEAD"], response_model=None)
    def index(request: Request) -> Response:
        try:
            body = index_html.read_bytes()
        except OSError:
            return for_method(request, Response(content=FALLBACK_HTML, media_type="text/html"))
        return for_method(request, Response(content=body, media_type="text/html"))

    app.mount("/", DistOrRevenant(dist, revenant_app))
    return app


app = create_app(resolve_root())
