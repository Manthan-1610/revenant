"""The Haunt_Proxy addon, loaded by `mitmdump -s` (design Q2, fallback F).

The only module of Revenant that imports mitmproxy. It is never imported by the CLI process
(Req 1.6); the runner starts mitmdump with the repo root on `PYTHONPATH` so the imports of
`revenant.haunt.routing` and `revenant.haunt.events` below resolve.

- Routed_Host: the addon forwards the request itself with stdlib `http.client` to
  `127.0.0.1:<haunt_upstream_port>` (worker thread, `haunt_upstream_timeout` seconds) and sets
  `flow.response`, so mitmproxy never connects upstream (Req 2.2, 2.3). Any failure answers 502
  naming the slug (Req 2.4); an uncaught exception would make mitmproxy contact the dead host.
- Unrouted_Host and `CONNECT`: 502 from the addon, no DNS and no connection (Req 2.5, 2.6).
- Every answered request prints one `HAUNT-EVENT {json}` line to stdout, flushed (Req 2.7).
"""

from __future__ import annotations

import asyncio
import http.client as httpclient  # `http` below is mitmproxy.http
import socket
import sys
import time

from mitmproxy import ctx, http
from mitmproxy.addonmanager import Loader
from mitmproxy.http import Headers

from revenant.haunt.events import UNROUTED, HauntEvent, encode
from revenant.haunt.routing import RoutingTable, parse_hosts, route

HAUNT_HEADER = "X-Revenant-Haunt"
DEFAULT_TIMEOUT = 10.0
UPSTREAM_HOST = "127.0.0.1"


class _RawConnection(httpclient.HTTPConnection):
    """Sends the request line as latin-1 so every path byte goes out unchanged (Req 2.2)."""

    def _encode_request(self, request: str) -> bytes:
        return request.encode("latin-1")


def _emit(event: HauntEvent) -> None:
    sys.stdout.write(encode(event) + "\n")
    sys.stdout.flush()


def _plain_502(text: str, marker: str) -> http.Response:
    return http.Response.make(
        502,
        (text + "\n").encode("utf-8", errors="replace"),
        {"Content-Type": "text/plain", HAUNT_HEADER: marker},
    )


def _forward(conn: _RawConnection, req: http.Request) -> http.Response:
    """Blocking: send `req` byte for byte to the revenant and build the relayed response."""
    try:
        conn.putrequest(
            req.method,
            req.data.path.decode("latin-1"),
            skip_host=True,
            skip_accept_encoding=True,
        )
        for name, value in req.headers.fields:  # in order, repeats kept, Host unchanged
            conn.putheader(name, value)
        conn.endheaders(req.raw_content or None)
        reply = conn.getresponse()
        body = reply.read()
        fields = [(k.encode("latin-1"), v.encode("latin-1")) for k, v in reply.getheaders()]
        now = time.time()
        # Built directly, not with Response.make: assigning `.content` would re-encode the
        # body per Content-Encoding and rewrite Content-Length (Req 2.3).
        return http.Response(
            b"HTTP/1.1",
            reply.status,
            reply.reason.encode("latin-1", errors="replace"),
            Headers(fields),
            body,
            None,
            now,
            now,
        )
    finally:
        conn.close()


def _abort(conn: _RawConnection) -> None:
    """Unblock a worker thread stuck on the revenant's socket."""
    sock = conn.sock
    if sock is not None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


class Haunt:
    def __init__(self) -> None:
        self.table = RoutingTable(slug="", hosts=frozenset())
        self.upstream_port = 0
        self.timeout = DEFAULT_TIMEOUT

    def load(self, loader: Loader) -> None:
        loader.add_option("haunt_slug", str, "", "Slug of the revenant to route to.")
        loader.add_option("haunt_hosts", str, "", "Comma-separated Routed_Hosts.")
        loader.add_option("haunt_upstream_port", int, 0, "Revenant_Server port on 127.0.0.1.")
        loader.add_option(
            "haunt_upstream_timeout", str, str(DEFAULT_TIMEOUT), "Upstream timeout in seconds."
        )

    def configure(self, updated: set[str]) -> None:
        opts = ctx.options
        self.table = RoutingTable(slug=opts.haunt_slug, hosts=parse_hosts(opts.haunt_hosts))
        self.upstream_port = int(opts.haunt_upstream_port)
        try:
            timeout = float(opts.haunt_upstream_timeout)
        except ValueError:
            timeout = DEFAULT_TIMEOUT
        self.timeout = timeout if timeout > 0 else DEFAULT_TIMEOUT

    async def request(self, flow: http.HTTPFlow) -> None:
        host = flow.request.host  # absolute-form target host, before any change
        slug = route(self.table, host)
        if slug is None:
            flow.response = _plain_502(f"haunt: no revenant for {host}", UNROUTED)
            self._answered(host, UNROUTED, flow.response)
            return
        try:
            flow.response = await self._relay(flow.request, slug)
        except Exception:  # noqa: BLE001 - never let mitmproxy forward on its own
            flow.response = _plain_502(f"haunt: revenant {slug} unavailable", slug)
        self._answered(host, slug, flow.response)

    async def _relay(self, req: http.Request, slug: str) -> http.Response:
        conn = _RawConnection(UPSTREAM_HOST, self.upstream_port, timeout=self.timeout)
        try:
            # The socket timeout bounds each read; wait_for bounds the whole exchange (Req 2.4).
            reply = await asyncio.wait_for(asyncio.to_thread(_forward, conn, req), self.timeout)
        except Exception:  # noqa: BLE001 - refused, timeout, malformed reply, anything
            _abort(conn)
            return _plain_502(f"haunt: revenant {slug} unavailable", slug)
        reply.headers[HAUNT_HEADER] = slug  # the only change to the relayed response
        return reply

    def http_connect(self, flow: http.HTTPFlow) -> None:
        host = flow.request.host
        flow.response = _plain_502(f"haunt: no tunnels; {host} is not routed", UNROUTED)
        self._answered(host, UNROUTED, flow.response)

    @staticmethod
    def _answered(host: str, slug: str, response: http.Response) -> None:
        size = len(response.raw_content or b"")
        _emit(HauntEvent(host=host, slug=slug, status=response.status_code, bytes=size))


addons = [Haunt()]
