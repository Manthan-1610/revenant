# Design Document: Haunt

## Overview

`revenant haunt <slug>` runs the preflight of Req 1.7, starts the Revenant_Server with Reanimate's `serve`, starts
`mitmdump` with the Haunt addon in regular mode on `127.0.0.1:<Proxy_Port>`, and then either prints the
`$env:HTTP_PROXY` line and waits for Ctrl+C (Serve_Mode) or runs the Victim through the proxy and judges the
Alive_Verdict (Victim_Mode). Every exit stops all children and deletes the temporary mitmproxy confdir; only
Victim_Mode runs write `crypt/<slug>/haunt.json`. New optional dependency: `haunt = ["mitmproxy>=12,<13"]` (Req 1.6).

Reused from `revenant.reanimate.check`: `free_port`, `serve`, `wait_ready`, `stop`, `base_url`. From
`revenant.reanimate.redact`: `Redactor.from_env()`. From `revenant.exhume`: `load_tombstone`, `TombstoneError`,
`atomic_write` (only if it accepts a target in `crypt/<slug>/`; otherwise `record.py` does temp file + `os.replace`).

## Decisions

### Q1: mitmproxy runs as a subprocess (`mitmdump -s addon.py`), not in-process (`DumpMaster`)

- **Windows Ctrl+C.** The console sends `CTRL_C_EVENT` to every process attached to it, so the Haunt_Runner
  (as `KeyboardInterrupt`), mitmdump and uvicorn all receive it. The runner then calls `stop()` on each `Popen`,
  which is `terminate()` (TerminateProcess on Windows) and `kill()` after the 10 s grace, the same path Reanimate
  uses for uvicorn. In-process `DumpMaster` runs an asyncio Proactor loop, where `loop.add_signal_handler` is not
  implemented on Windows. Ctrl+C would then depend on `KeyboardInterrupt` surfacing inside mitmproxy's loop and
  its shutdown coroutine, and a hang there would also block the code that must stop the revenant child (Req 4.9).
- **Isolation.** mitmproxy is never imported into the `revenant` CLI process (Req 1.6). A mitmproxy crash ends
  only its child, which the runner sees through `poll()` (Req 4.8). Both children share one `Popen`/`stop`
  lifecycle.
- **Preflight (Req 1.3).** `importlib.util.find_spec("mitmproxy") is not None` (no import), and the executable
  `Path(sys.executable).parent / ("mitmdump.exe" if os.name == "nt" else "mitmdump")` exists. Either failure
  prints the `pip install -e ".[haunt]"` hint and exits 2. This is exactly Req 1.3 and keeps Req 1.6 (no import).
- **Command line** (flags verified in the Task 1 spike):

  ```
  <mitmdump> --mode regular --listen-host 127.0.0.1 --listen-port <Proxy_Port>
             --set confdir=<tmp dir> --set connection_strategy=lazy
             --set flow_detail=0 --set termlog_verbosity=error
             -s <revenant/haunt/addon.py>
             --set haunt_slug=<slug> --set haunt_hosts=<comma list> --set haunt_upstream_port=<revenant port>
  ```

  The addon registers `haunt_slug`, `haunt_hosts` and `haunt_upstream_port` in `load(loader)` with
  `loader.add_option`. `--mode regular` with `--listen-host 127.0.0.1` is the only mode (Req 3.1).
  `connection_strategy=lazy` makes mitmproxy open no upstream connection before the `request` hook has run, so an
  Unrouted_Host or a `CONNECT` costs no DNS lookup and no connection (Req 2.5, 2.6).
- **Event channel.** For every answered request the addon writes one line `HAUNT-EVENT {json}` to stdout and
  flushes. A reader thread in the runner parses these lines into a list of `HauntEvent`s (for the Haunt_Record
  and the Alive_Verdict's "relayed a 200") and prints each Haunt_Line through the Redactor (Req 2.7, 5.2). Other
  mitmdump output is kept in a bounded buffer (last 50 lines) for failure messages. `stdin=DEVNULL`; stdout and
  stderr are piped and decoded `utf-8`, `errors="replace"`.
- **Process groups (Windows).** Children use the default `creationflags`, not `CREATE_NEW_PROCESS_GROUP`, so
  Ctrl+C reaches uvicorn and mitmdump directly. Trade-off: the children may start shutting down before the
  runner calls `stop()`, so a child exit after Ctrl+C is not reported as a Req 4.8 failure. A separate group
  would make the runner the only Ctrl+C receiver, but on Windows a child in its own group can then only be
  stopped with `CTRL_BREAK_EVENT` or TerminateProcess, so it gains nothing here.

### Q2: rewriting the destination while keeping the original `Host` header

mitmproxy 12 `http.Request` ([API docs](https://docs.mitmproxy.org/stable/api/mitmproxy/http.html)): the `host`
setter "also updates the host header and authority information, if present" (it calls
`_update_host_and_authority`), and so does the `port` setter. On HTTP/1 the `host_header` setter writes
`headers["Host"]`. The addon's hooks:

- **`request(flow)`**. Route on `flow.request.host`, the absolute-form target host the client sent, before any
  rewrite. `pretty_host` and the `Host` header are never used for routing.
  - Routed_Host:
    ```python
    original = flow.request.host_header
    flow.request.scheme = "http"
    flow.request.host = "127.0.0.1"
    flow.request.port = upstream_port
    flow.request.host_header = original      # Host: ichart.yahoo.com again
    ```
    `flow.request.path` / `flow.request.data.path` (bytes) is never touched, so path and query stay byte for
    byte (Req 2.2, H2). The setters also rewrite the absolute-form authority to `127.0.0.1:<port>`; mitmproxy
    is expected to send origin-form upstream in regular mode. If the client sent no `Host` header, `original`
    is `None` and the setter removes the header the `host` setter added, so no header is added (Req 2.2).
  - Unrouted_Host: `flow.response = http.Response.make(502, b"haunt: no revenant for <host>\n",
    {"Content-Type": "text/plain", "X-Revenant-Haunt": "unrouted"})`. A response set in `request` means
    mitmproxy opens no upstream connection; with `connection_strategy=lazy` there is also no DNS (Req 2.5).
- **`http_connect(flow)`**. Always `flow.response = http.Response.make(502, ..., {"X-Revenant-Haunt":
  "unrouted"})`; a non-2xx response here refuses the tunnel, so no TLS and no upstream connection (Req 2.6, 3.2).
  Emits an event with the host named in the `CONNECT` line.
- **`response(flow)`**. For a routed flow: `flow.response.headers["X-Revenant-Haunt"] = slug` and nothing else
  (Req 2.3); emit the event. For a response the addon made itself, only emit the event.
- **`error(flow)`**. Upstream refused or timed out (Req 2.4); see below.

**Verified vs assumed.** Verified from the docs: the `host`/`port`/`host_header` setter behaviour above.
Assumed, checked in the Task 1 spike against a 127.0.0.1 echo server:

| # | Spike check | Fallback if it fails |
|---|---|---|
| S1 | The revenant sees `Host: ichart.yahoo.com`, origin-form target, the original path and query bytes (`^`, `%5E`) | Set `flow.request.authority = ""` after the rewrite to force origin-form |
| S2 | All flags in the command line above exist in mitmproxy 12 | Drop `flow_detail` / `termlog_verbosity` (cosmetic); `confdir` and `connection_strategy` are required |
| S3 | mitmproxy writes its CA into `confdir` at startup and nothing under `~/.mitmproxy` (Open item 1) | Also set `HOME`/`USERPROFILE` of the mitmdump child to the tmp dir |
| S4 | A `flow.response` set in `error(flow)` is sent to the client in place of mitmproxy's own 502 | Fallback F below |
| S5 | A revenant that accepts but never answers ends in `error(flow)` within 10 s | Fallback F below |

mitmproxy has no option known to us for a per-request upstream read timeout, so the 10 s limit of Req 2.4 is
**not verified**. Fallback F: in the `request` hook for a Routed_Host the addon forwards the request itself with
stdlib `http.client.HTTPConnection("127.0.0.1", upstream_port, timeout=10)` (`putrequest(method, raw_path,
skip_host=True, skip_accept_encoding=True)`, then every original header, then the body), and sets
`flow.response` from the reply. mitmproxy then opens no upstream connection at all, and the addon owns the 502
(`Content-Type: text/plain`, one line naming the slug, `X-Revenant-Haunt: <slug>`) for refusal and timeout. Its
cost: header order and repeated headers must be preserved by hand, and the event path changes from
`response`/`error` to `request`. Task 1 picks the primary path or F and records the result in this section.

**Spike results (Task 1, mitmproxy 12.3.1, Python 3.12.3, Windows).** Kept as `tests/haunt/test_spike.py` with
`tests/haunt/spike_addon.py`; the request was `http://ichart.yahoo.com/table.csv?s=^DJI&x=%5EGSPC` via `urllib`
`ProxyHandler`, upstream a 127.0.0.1 echo server.

| # | Result | Evidence |
|---|---|---|
| S1 | **Pass** | Echo server saw `GET /table.csv?s=^DJI&x=%5EGSPC HTTP/1.1` (origin-form, raw `^` and `%5E`) and `Host: ichart.yahoo.com`; after the `host`/`port`/`host_header` setters `flow.request.authority` was `""`, so the `authority` fallback is not needed |
| S2 | **Pass** | mitmdump started and listened on 127.0.0.1 with every flag of the Q1 command line plus three addon `--set` options |
| S3 | **Pass** | `mitmproxy-ca.pem` and `mitmproxy-ca-cert.pem` appeared in the temp `confdir` at startup with no TLS traffic; the listing of `~/.mitmproxy` was unchanged, so the `HOME`/`USERPROFILE` fallback is not needed |
| S4 | **Fail** | Upstream port closed: `error(flow)` fired (~2 s, `[WinError 1225] ... refused`), but the client got mitmproxy's own `502`, `Content-Type: text/html`, without the addon's marker. mitmproxy 12's `handle_protocol_error` sends its own error response after the `error` hook and ignores `flow.response` |
| S5 | **Fail** | Upstream accepts and never answers: no `error(flow)` and no client response within 12 s. The only related option, `tcp_timeout` (default 600), is an idle-connection timeout, not a per-request upstream timeout |

**Chosen path: fallback F.** The addon forwards routed requests itself with `http.client` (timeout 10 s) inside
`request(flow)` and sets `flow.response`; mitmproxy never connects upstream. The spike proved F on the same
request: the echo server saw the same request line and `Host: ichart.yahoo.com`; a closed upstream and a silent
upstream (2 s limit in the test) both gave the addon's `502 text/plain` with its marker header. Consequences for
`addon.py` (Task 3):
- The routed event is emitted from `request`, not `response`/`error`; `response(flow)` and `error(flow)` serve
  only as a safety net.
- `request` must catch every exception for a Routed_Host and answer 502 itself. In the spike an uncaught
  exception in `request` made mitmproxy forward the request to the original host itself, which cost a real DNS
  lookup (`getaddrinfo failed`); this would break Req 2.2 and 2.5.
- On Windows a refused connection to 127.0.0.1 takes about 2 s to fail (TCP retries), well inside the 10 s.
- Headers are copied from `flow.request.headers.fields` in order (repeats kept) with `skip_host=True` and
  `skip_accept_encoding=True`, so the original `Host` and every header go out unchanged; the reply's headers
  are passed to `Response.make` as a list of byte pairs, keeping order and repeats.

## Architecture

```mermaid
flowchart LR
  CLI[cli.py haunt] --> R[runner.py]
  R -->|preflight| T[load_tombstone + routing.py]
  R -->|preflight| P1[proxy.py find_spec, mitmdump path, bind probe]
  R -->|preflight| V1[victim.py name + paths]
  R -->|serve/wait_ready/stop| S[(uvicorn server.py)]
  R -->|start_proxy| M[(mitmdump -s addon.py)]
  M -->|HAUNT-EVENT lines| R
  M -->|127.0.0.1:upstream| S
  R -->|Victim_Mode| VC[(Victim_Python call_dead_api.py)]
  VC -->|HTTP_PROXY| M
  R --> REC[record.py haunt.json]
```

Order: preflight of Req 1.7 (port range → Tombstone + `server.py` → mitmproxy → bind probe → Victim) with no
process, socket other than the probe, or file before all pass; then `free_port` → `serve` → `wait_ready` (30 s)
→ temp confdir → `start_proxy` → `wait_listening` (10 s) → Serve_Mode loop or Victim run → `finally`: stop
Victim, proxy, revenant (10 s each, Req 4.9) → delete confdir → write Haunt_Record in Victim_Mode only (Req 5.1).

## Components and Interfaces

Modules in `revenant/haunt/` (< ~150 LOC each). `HauntError(stage, message, code)` in `errors.py` is the one
failure type; `ReanimateError` from `wait_ready` is translated to `HauntError("revenant", ..., 1)`.

- **routing.py** (pure, no mitmproxy): `RoutingTable(slug: str, hosts: frozenset[str])` with
  `from_tombstone(t)` (hosts lowercased); `route(table, host) -> str | None`: lowercase, strip one `:<digits>`
  suffix only when the rest contains no `:`, equality test. Trailing dot and `[::1]` stay unrouted (Req 2.1).
  `parse_hosts(csv) -> frozenset[str]` for the addon option.
- **events.py** (pure): `HauntEvent` model; `PREFIX = "HAUNT-EVENT "`; `encode(e) -> str`,
  `parse(line) -> HauntEvent | None` (None for non-event lines and malformed JSON); `format_haunt_line(e)` →
  `HAUNT ichart.yahoo.com -> yahoo-finance-ichart  200  390 B` (two spaces between fields, Req 2.7).
- **addon.py**: the only module importing mitmproxy; loaded by `mitmdump -s` with the repo on `sys.path`
  (the runner sets `PYTHONPATH` to the repo root in the mitmdump child's env only). Class `Haunt` with
  `load`, `request`, `http_connect`, `response`, `error` as in Q2. Marks its own responses with
  `flow.metadata["haunt"]` so `response` knows which flows were routed. Event body length is
  `len(flow.response.raw_content or b"")`; the Target_Host in the event is the pre-rewrite host without port.
- **proxy.py**: `mitmproxy_available() -> bool`, `mitmdump_path() -> Path`, `probe_port(port) -> bool` (bind
  127.0.0.1, close; Req 1.4), `proxy_argv(...)`, `start_proxy(argv, env, on_event, on_line) -> ProxyHandle(proc,
  thread, events, tail)`, `wait_listening(proc, port, 10.0)` (TCP connect loop, fails if `proc` exits; Req 4.1,
  4.8). Stopping uses `check.stop`.
- **victim.py**: `valid_name(name) -> bool` (`[A-Za-z0-9._-]+`, not `.`/`..`; Req 1.5),
  `victim_python(victim_dir)` (`.venv/Scripts/python.exe` on Windows, `.venv/bin/python` elsewhere),
  `snapshot(evidence_dir) -> set[str]`, `new_alive_logs(before, evidence_dir) -> list[Path]`,
  `run_victim(python, script, cwd, env, timeout=120) -> VictimResult`, `victim_env(base, proxy_url)` (sets
  `HTTP_PROXY`/`http_proxy`, removes `NO_PROXY`/`no_proxy`, adds nothing else; Req 4.3), and pure
  `verdict(result, log_json, events, table, window) -> list[str]` returning the failed Req 4.4 conditions
  (empty = Alive_Verdict). Events carry a monotonic receive time so "between the Victim's start and its exit"
  is a time-window filter. The time is not a `HauntEvent` field (the addon cannot know it and the Haunt_Record
  must not store it): the runner's reader wraps each parsed event as `events.TimedEvent(event, received)`, and
  `verdict` takes a list of `TimedEvent`s.
- **record.py**: `HauntRecord`; `write_record(record, slug_dir, redactor)`: `model_dump_json(indent=2)` →
  Redactor → temp file in `crypt/<slug>/` → `os.replace` (Req 5.1–5.3).
- **runner.py**: `haunt(slug, port, victim, deps: HauntDeps) -> HauntOutcome(code, lines)`. `HauntDeps`:
  `repo_root`, `victims_dir`, `victim_script: Path | None` (override for a byte-for-byte copy in `tmp_path`,
  Req 5.5), `victim_evidence_dir: Path | None` (follows the script's folder when overridden), `redactor`,
  `print_line`. Confdir via `tempfile.TemporaryDirectory(prefix="revenant-haunt-", ignore_cleanup_errors=True)`
  (Windows may hold files briefly after TerminateProcess), then a removal check that retries `shutil.rmtree`
  for up to 5 s and reports a leftover path (Req 3.3). `KeyboardInterrupt` in Serve_Mode → exit 0 after
  cleanup, no Haunt_Record; in Victim_Mode → verdict fails with "interrupted", exit 1 (Req 4.2, 4.7). The runner never touches
  `os.environ`; child envs are copies (Req 3.4, 3.5).
- **cli.py** (in `revenant/cli.py`): `haunt(slug, port: int = 8080, victim: str | None = None)`. `--port` is a
  plain `int` checked by the runner so the message and exit code 2 match Req 1.1 (Typer's `min`/`max` would exit
  2 too, but with its own wording). Output passes through `Redactor.from_env()`.

## Data Models

```python
# Pydantic v2, ConfigDict(extra="forbid", frozen=True)
class HauntEvent:  host: str; slug: str          # slug or "unrouted"
                   status: int; bytes: int        # body length the client received
class VictimResult: exit_code: int | None; timed_out: bool; stdout: str; stderr: str
                    started: float; ended: float  # monotonic, for the 4.4 window
class HauntRecord: slug: str; victim: str          # Victim_Mode only
                   status: Literal["alive", "dead"]
                   victim_exit_code: int | None
                   victim_log: str | None          # repo-relative, forward slashes (Path.as_posix)
                   urls_called: list[str]
                   requests: list[HauntEvent]      # in answer order
                   started_at: str; ended_at: str  # ISO 8601 UTC with "Z"
```

The Haunt_Record never holds an absolute path: `victim_log` is relative to the repo root, and the whole text
goes through the Redactor, so the Home_Path cannot appear (Req 5.2).

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Properties are numbered 1–4 and referred to as H1–H4 elsewhere in this spec.

### Property 1: (H1) Routing is exact after case and port normalisation

For any host string (Routing_Table hosts in mixed case, with or without `:<port>`, with a trailing dot, bracketed
IPv6 literals, other names and arbitrary text) and any Routing_Table, `route` returns the slug if and only if the
host, lowercased and stripped of a `:<port>` suffix, equals a lowercased Routing_Table host; otherwise it returns
`None`.

**Validates: Requirements 2.1**

### Property 2: (H2) Path and query are forwarded byte for byte

For any request target `/table.csv?<query>`, where the query mixes raw characters (`^`, `.`, `-`, `,`),
percent-encodings with either hex case (`%5E`, `%5e`), empty values and repeated keys, a request to
`http://ichart.yahoo.com<target>` sent through the Haunt_Proxy arrives at the upstream with exactly the same target
bytes and with `Host: ichart.yahoo.com`. The upstream is a tiny 127.0.0.1 echo server (stdlib `http.server`) that
returns the raw request line and `Host` header, not the revenant, because the revenant decodes the query and cannot
show its raw bytes. Subprocess-backed: one mitmdump for the whole test, `max_examples=25`.

**Validates: Requirements 2.2**

### Property 3: (H3) A routed response equals the direct response plus one header

For any Daily_Request to the yahoo-finance-ichart revenant (any `s` from the Donor_Index or not, `a`–`f` in range,
out of range, empty or absent, `g` of `d`, `w` or empty) and any Routed_Host, the response through the Haunt_Proxy
has the same status, the same body bytes and the same headers as the same request sent directly to the revenant
on 127.0.0.1, except for exactly one added `X-Revenant-Haunt: yahoo-finance-ichart`; in particular it carries the
revenant's single `X-Revenant-Donor` header. Hop-by-hop headers that the HTTP/1 framing may change
(`Date`, `Connection`, `Transfer-Encoding`) are excluded from the comparison. Subprocess-backed, `max_examples=25`.

**Validates: Requirements 2.3**

### Property 4: (H4) The Alive_Verdict holds exactly when every condition holds

For any Victim outcome (exit code 0, non-zero or terminated; inside or outside 120 s), any set of new evidence
files (none, `*-dead.json` only, one or more `*-alive.json`), any Victim_Log JSON (`status` ALIVE or DEAD,
`library_unmodified` true, false or missing, `urls_called` with routed, unrouted or no URLs) and any event list
(200s and other statuses inside and outside the Victim's time window), `verdict` returns an empty list exactly
when all five conditions of Req 4.4 hold, and otherwise names each failed condition once.

**Validates: Requirements 4.4, 4.7**

## Error Handling

| Condition | Requirement | Exit |
|---|---|---|
| `--port` outside 1..65535 or not an integer | 1.1 | 2 |
| Tombstone missing or invalid, `crypt/<slug>/server.py` missing | 1.2 | 2 |
| `find_spec("mitmproxy")` is None or `mitmdump` not beside `sys.executable` | 1.3 | 2 |
| Proxy_Port bind probe fails | 1.4 | 2 |
| `--victim` name invalid, or Victim folder, script or Victim_Python missing | 1.5 | 2 |
| `wait_ready` fails (30 s or early exit), proxy not listening within 10 s, a child exits while needed (port race of 1.4 included) | 4.8 | 1 |
| Alive_Verdict fails (includes Victim timeout at 120 s and Ctrl+C in Victim_Mode) | 4.7 | 1 |
| Confdir still present after cleanup retries | 3.3 | 1 |
| Serve_Mode ended by Ctrl+C; Alive_Verdict holds | 4.2, 4.6 | 0 |

Failures print `error: <stage>: <message>` (redacted) to stderr; stages are `preflight`, `revenant`, `proxy`,
`victim`, `cleanup`. Exit 2 writes no Haunt_Record; every Victim_Mode run that started the Revenant_Server writes
one (5.1); Serve_Mode never writes one.
Proxy failures include the last mitmdump output lines, redacted.

## Testing Strategy

pytest + Hypothesis, one test per property, `@settings(max_examples=100)` for the pure properties H1 and H4;
the subprocess-backed H2 and H3 use `max_examples=25` with `deadline=None` (one mitmdump started per test module,
so 25 requests take seconds, not minutes). This is a deliberate exception to the 100-iteration default. Each
test is tagged `# Feature: haunt, Property <n> (H<n>): <title>`. Files in `tests/haunt/`:

- `test_routing.py` (H1), `test_events.py` (encode/parse round trip and `format_haunt_line` examples, including a
  non-event mitmdump line), `test_verdict.py` (H4 plus one example per failed condition), `test_record.py`
  (fields, forward-slash relative `victim_log`, a fake `KIRO_API_KEY`, an email and the Home_Path in every
  spelling are redacted; atomic replace leaves no temp file).
- `test_preflight.py`: one example per row with exit 2, asserting the Req 1.7 order and that no `Popen` was made,
  no file was written; `revenant exhume --help` works in a subprocess with mitmproxy blocked via a `sys.modules`
  shim (1.6); `victim_env` sets the proxy pair and drops `NO_PROXY` (3.5); `os.environ` is equal before and after a
  runner call (3.4).
- `test_proxy.py` (needs mitmproxy, else skipped): H2 against an echo server; unrouted host `nohost.invalid`
  → 502 + `X-Revenant-Haunt: unrouted` + no DNS (the name cannot resolve, so a lookup would surface as a different
  error); `CONNECT` → 502; upstream stopped → 502 naming the slug; a listening socket that never answers → 502
  within 10 s + slack (S4, S5); confdir holds the CA and is gone after stop (3.3).
- `test_e2e.py` (needs mitmproxy and `crypt/yahoo-finance-ichart/server.py`, else skipped): revenant via
  `check.serve` on `free_port`, mitmdump on another free port, `urllib.request` with
  `ProxyHandler({"http": proxy_url})` requesting
  `http://ichart.yahoo.com/table.csv?s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv`. No DNS is involved
  because the client sends absolute-form to the proxy. Asserts 200, 5 Data_Rows, `X-Revenant-Haunt` and
  `X-Revenant-Donor`. H3 lives here too.
- `test_victim.py` (needs mitmproxy, the revenant and `victims/ystockquote/.venv`, else skipped, Req 5.6): copy
  `victims/ystockquote/call_dead_api.py` byte for byte into `tmp_path`, run the runner in Victim_Mode with
  `HauntDeps(victim_script=tmp_path / "call_dead_api.py")`; the Victim_Log lands in `tmp_path/evidence/`; assert
  exit 0, the `ALIVE through Haunt` line, `haunt.json` written to a `tmp_path` copy of `crypt/<slug>/`, and a
  `scope.snapshot` of `victims/` equal before and after (Req 5.4, 5.5).
- Lifecycle examples with stub children (`sys.executable -c` scripts): a stub that ignores `terminate` is killed
  after the grace (4.9, short limits injected as in Reanimate's `Limits`); a Victim stub that sleeps past an
  injected timeout fails the verdict (4.3, 4.7); a simulated `KeyboardInterrupt` in Serve_Mode exits 0 and writes
  no `haunt.json` (4.2, 5.3); Serve_Mode still prints one Haunt_Line per answered request (2.7).

Every default-selection test talks only to 127.0.0.1 (Req 5.4). A live, manual check is the two-terminal demo of
the requirements introduction on Windows; it is not automated because it needs a real console Ctrl+C.

## Open Items

1. ~~Task 1 spike results S1–S5 (Q2 table).~~ Closed by Task 1: S1–S3 pass, S4 and S5 fail, so fallback F
   replaces mitmproxy's upstream forwarding (see "Spike results" under Q2). This also closes Requirements Open
   Items 1 (CA files go into the temp `confdir`, `~/.mitmproxy` untouched: S3) and 2 (the original `Host` header
   reaches the upstream: S1 on the primary path, and F sends the client's own `Host` header unchanged).
2. ~~Whether `atomic_write` from Exhume accepts a target outside `evidence/`.~~ Closed by Task 4.1:
   `revenant.exhume.store.atomic_write(path, data)` takes any `Path`, creates its temp file in `path.parent`
   (`tempfile.mkstemp`, prefix `.<name>.`, suffix `.tmp`), `os.replace`s it and unlinks the temp file on any
   failure. `record.write_record` reuses it with `crypt/<slug>/haunt.json`.
