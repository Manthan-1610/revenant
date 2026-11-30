"""Minimal mitmproxy addon for the Haunt Task 1 spike (loaded with `mitmdump -s`).

Every plain-HTTP request is sent to `127.0.0.1:<spike_upstream_port>` with the original `Host`
header restored, and mitmproxy forwards it itself (design Q2 primary path, S1-S3).

Each hook call prints one `SPIKE-EVENT {json}` line to stdout and flushes.
"""

from __future__ import annotations

import json
import sys

from mitmproxy import http

PREFIX = "SPIKE-EVENT "


def _emit(**fields: object) -> None:
    sys.stdout.write(PREFIX + json.dumps(fields) + "\n")
    sys.stdout.flush()


class Spike:
    def load(self, loader) -> None:
        loader.add_option("spike_upstream_port", int, 0, "Upstream port on 127.0.0.1.")

    def request(self, flow: http.HTTPFlow) -> None:
        from mitmproxy import ctx

        original = flow.request.host_header
        flow.request.scheme = "http"
        flow.request.host = "127.0.0.1"
        flow.request.port = ctx.options.spike_upstream_port
        flow.request.host_header = original
        _emit(hook="request", host_header=original, authority=flow.request.authority)


addons = [Spike()]
