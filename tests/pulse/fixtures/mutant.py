"""Mutant_Server: one ASGI app wrapping the committed revenant (design, Mutant_Servers).

Run with `sys.executable -B -m uvicorn tests.pulse.fixtures.mutant:app` from the repo root.
`MUTANT_DEFECT` (env, default `none`) picks one defect of `defects.DEFECTS`; `MUTANT_LOG` (env,
optional) names a file to which each raw request target is appended, one per line.

The inner app is `crypt/yahoo-finance-ichart/server.py`, imported with `importlib` under
`sys.dont_write_bytecode = True`, so "otherwise identical" holds by construction. The middleware
applies a request defect to the query string before the inner app, or buffers the inner response
and applies a response defect to it; `Content-Length` is recomputed and every other header
(including the single `X-Revenant-Donor`) is copied in order.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from collections.abc import Awaitable, Callable, MutableMapping
from functools import cache
from pathlib import Path
from typing import Any

from revenant.pulse.query import Observed, Query
from tests.pulse.fixtures.defects import CRYPT, DEFECTS, committed_oracle

SERVER = CRYPT / "server.py"
INNER_MODULE = "revenant_mutant_inner"

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]


@cache
def load_revenant(server: Path = SERVER) -> ASGIApp:
    """Import the committed revenant's `server.py` without writing bytecode; return its `app`."""
    spec = importlib.util.spec_from_file_location(INNER_MODULE, server)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {server}")
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module.app


def parse_query(raw: str) -> Query:
    """Split a raw query string into pairs, keeping each value in its wire spelling."""
    pairs = []
    for piece in raw.split("&") if raw else []:
        name, _, value = piece.partition("=")
        pairs.append((name, value))
    return Query(tuple(pairs))


def raw_target(scope: Scope) -> bytes:
    """The request target as received: raw path plus `?` and the raw query when present."""
    path: bytes = scope.get("raw_path") or scope["path"].encode()
    query: bytes = scope.get("query_string", b"")
    return path + b"?" + query if query else path


class Mutant:
    """ASGI middleware applying one defect of `defects.DEFECTS` around `inner`."""

    def __init__(self, inner: ASGIApp, defect: str = "none", log: str | None = None) -> None:
        if defect not in DEFECTS:
            raise ValueError(f"unknown MUTANT_DEFECT {defect!r}; expected one of {sorted(DEFECTS)}")
        self.inner = inner
        self.defect = DEFECTS[defect]
        self.log = Path(log) if log else None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.inner(scope, receive, send)
            return
        if self.log is not None:
            with self.log.open("ab") as f:
                f.write(raw_target(scope) + b"\n")
        query = parse_query(scope.get("query_string", b"").decode("latin-1"))
        if self.defect.request is not None:
            sent = self.defect.request(query)
            if sent != query:
                scope = {**scope, "query_string": sent.encode().encode("latin-1")}
        if self.defect.response is None:
            await self.inner(scope, receive, send)
            return
        await self._transform_response(scope, receive, send, query)

    async def _transform_response(
        self, scope: Scope, receive: Receive, send: Send, query: Query
    ) -> None:
        start: Message | None = None
        chunks: list[bytes] = []

        async def buffer(message: Message) -> None:
            nonlocal start
            if message["type"] == "http.response.start":
                start = message
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))

        await self.inner(scope, receive, buffer)
        if start is None:
            raise RuntimeError("inner app sent no response")
        observed = Observed(
            status=start["status"],
            headers=[(n.decode("latin-1"), v.decode("latin-1")) for n, v in start["headers"]],
            body=b"".join(chunks),
        )
        assert self.defect.response is not None
        out = self.defect.response(committed_oracle(), query, observed)
        headers = [(n.encode("latin-1"), v.encode("latin-1")) for n, v in out.headers]
        if not any(n.lower() == b"content-length" for n, _ in headers):
            headers.append((b"content-length", str(len(out.body)).encode()))
        await send({**start, "status": out.status, "headers": headers})
        await send({"type": "http.response.body", "body": out.body, "more_body": False})


def build_app(defect: str = "none", log: str | None = None) -> Mutant:
    """A Mutant_Server around the committed revenant."""
    return Mutant(load_revenant(), defect, log)


app = build_app(os.environ.get("MUTANT_DEFECT", "none"), os.environ.get("MUTANT_LOG") or None)
