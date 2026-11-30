"""Minimal mitmproxy addon for the Haunt Task 1 spike (loaded with `mitmdump -s`).

Every plain-HTTP request is sent to `127.0.0.1:<spike_upstream_port>` with the original `Host`
header restored. Two modes (option `spike_mode`):
- `primary`: mitmproxy forwards the request itself (design Q2 primary path); `error(flow)` sets a
  marked 502 response to see whether it reaches the client (S4) and logs when it fires (S5).
- `self`: fallback F; the addon forwards with stdlib `http.client` (timeout `spike_timeout`) and
  sets `flow.response` itself, so mitmproxy opens no upstream connection.

Each hook call prints one `SPIKE-EVENT {json}` line to stdout and flushes.
"""

from __future__ import annotations

import http.client as httpclient  # `http` below is mitmproxy.http
import json
import sys
import time

from mitmproxy import http

PREFIX = "SPIKE-EVENT "
MARKER = "X-Spike-Error"


def _emit(**fields: object) -> None:
    sys.stdout.write(PREFIX + json.dumps(fields) + "\n")
    sys.stdout.flush()


class Spike:
    def load(self, loader) -> None:
        loader.add_option("spike_upstream_port", int, 0, "Upstream port on 127.0.0.1.")
        loader.add_option("spike_mode", str, "primary", "primary or self (fallback F).")
        loader.add_option("spike_timeout", str, "10", "Fallback F upstream timeout in seconds.")

    def request(self, flow: http.HTTPFlow) -> None:
        from mitmproxy import ctx

        flow.metadata["spike_started"] = time.monotonic()
        port = ctx.options.spike_upstream_port
        if ctx.options.spike_mode == "self":
            self._forward_self(flow, port, float(ctx.options.spike_timeout))
            return
        original = flow.request.host_header
        flow.request.scheme = "http"
        flow.request.host = "127.0.0.1"
        flow.request.port = port
        flow.request.host_header = original
        _emit(hook="request", host_header=original, authority=flow.request.authority)

    def _forward_self(self, flow: http.HTTPFlow, port: int, timeout: float) -> None:
        req = flow.request
        conn = httpclient.HTTPConnection("127.0.0.1", port, timeout=timeout)
        try:
            conn.putrequest(
                req.method,
                req.data.path.decode("latin-1"),
                skip_host=True,
                skip_accept_encoding=True,
            )
            for name, value in req.headers.fields:
                conn.putheader(name.decode("latin-1"), value.decode("latin-1"))
            conn.endheaders(req.raw_content or None)
            reply = conn.getresponse()
            body = reply.read()
            headers = [
                (k.encode("latin-1"), v.encode("latin-1")) for k, v in reply.getheaders()
            ]
            flow.response = http.Response.make(reply.status, body, headers)
            _emit(hook="self", status=reply.status)
        # Any failure must answer here: an uncaught one makes mitmproxy forward to the
        # original host itself (DNS lookup), as seen in the spike.
        except Exception as exc:  # noqa: BLE001
            elapsed = time.monotonic() - flow.metadata["spike_started"]
            flow.response = http.Response.make(
                502,
                b"haunt-spike: revenant unavailable\n",
                {"Content-Type": "text/plain", MARKER: "self"},
            )
            _emit(hook="self-error", error=type(exc).__name__, elapsed=elapsed)
        finally:
            conn.close()

    def error(self, flow: http.HTTPFlow) -> None:
        elapsed = time.monotonic() - flow.metadata.get("spike_started", time.monotonic())
        flow.response = http.Response.make(
            502, b"haunt-spike: error hook\n", {"Content-Type": "text/plain", MARKER: "error"}
        )
        _emit(hook="error", error=str(flow.error), elapsed=elapsed)


addons = [Spike()]
