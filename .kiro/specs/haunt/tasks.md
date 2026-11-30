# Implementation Plan: Haunt

## Overview

Python 3.12 implementation of `revenant haunt <slug>`, following the modules in `design.md`
(`revenant/haunt/{errors,routing,events,addon,proxy,victim,record,runner}.py` and the `haunt` command in
`revenant/cli.py`). Task 1 is a spike that proves mitmproxy 12 runs on Windows and settles the design's Q2 checks
S1–S5 before any product code is written. Tasks 2 to 5 build the pure helpers, the proxy, the Victim judge and
the runner. Task 6 proves the whole chain offline (H3 and a real Victim in `tmp_path`). Task 8.1 runs Victim_Mode
live; the two-terminal Serve_Mode demo is left to the operator.

Reused, imported and never copied: `free_port`, `serve`, `wait_ready`, `stop`, `base_url`
(`revenant.reanimate.check`), `Redactor.from_env()` (`revenant.reanimate.redact`), `snapshot`
(`revenant.reanimate.scope`, for the "victims/ unchanged" assertions), `load_tombstone`, `TombstoneError` and,
if it accepts a `crypt/` target, `atomic_write` (`revenant.exhume`).

Tests use pytest and Hypothesis in `tests/haunt/`. The default `-m 'not live'` suite talks only to 127.0.0.1 and
never writes under `victims/` (Req 5.4). Tests that need mitmproxy, the built `crypt/yahoo-finance-ichart/server.py`
or `victims/ystockquote/.venv` are skipped, not failed, when it is missing (Req 5.6). Each property test carries
the comment `# Feature: haunt, Property <n> (H<n>): <title>`; pure properties H1 and H4 use
`@settings(max_examples=100)`, subprocess-backed H2 and H3 use `max_examples=25, deadline=None` (design, Testing
Strategy).

**Execution rules (every task):**
- Before each commit run `.venv\Scripts\ruff check .` and `.venv\Scripts\python -m pytest` (default selection,
  live tests deselected); both must pass.
- One commit per task with the message `haunt: task N - <title>`. Stage only the files the task touched, by name
  (another session is editing `.kiro/specs/pulse/` concurrently); never `git add -A` or `git add .`.
- Never edit `victims/` (except the Victim_Log the Victim's own script writes in task 8), `evidence/`,
  `.kiro/steering/` or `crypt/*/server.py`.
- If a test fails twice, stop and report instead of trying again.

## Tasks

- [x] 1. Spike: mitmproxy 12 on Windows (STOP RULE)
  - [x] 1.1 Add the `haunt` extra and install mitmproxy
    - In `pyproject.toml` under `[project.optional-dependencies]`: `haunt = ["mitmproxy>=12,<13"]`
    - Run `.venv\Scripts\python -m pip install -e ".[haunt]"`; confirm `.venv\Scripts\mitmdump.exe --version` reports 12.x
    - **STOP RULE**: if the install or `mitmdump --version` fails, stop and report the exact error output. Do not switch to another proxy or an in-process `DumpMaster` without asking the user
    - _Requirements: 1.6_
  - [x] 1.2 Run the spike checks S1–S5 and record the outcome in the design
    - Write the spike as `tests/haunt/test_spike.py` (kept as a small test, skipped when mitmproxy is missing) with a minimal addon in `tests/haunt/spike_addon.py` and a stdlib `http.server` echo server on a free 127.0.0.1 port that returns the raw request line and `Host` header; no throwaway script is committed anywhere else
    - Start mitmdump with the design's exact command line (`--mode regular --listen-host 127.0.0.1 --listen-port <p> --set confdir=<tmp> --set connection_strategy=lazy --set flow_detail=0 --set termlog_verbosity=error -s <addon>`) and push one request with `urllib` + `ProxyHandler` to `http://ichart.yahoo.com/table.csv?s=^DJI&x=%5EGSPC`
    - S1: the echo server sees `Host: ichart.yahoo.com`, an origin-form target and the raw path/query bytes; S2: every flag is accepted; S3: CA files appear in the temp confdir and nothing new under `~/.mitmproxy`; S4: a `flow.response` set in `error(flow)` reaches the client when the upstream port is closed; S5: an upstream that accepts and never answers ends in `error(flow)` within 10 s
    - **STOP RULE**: if mitmdump does not start or accept a connection on 127.0.0.1, stop and report the exact error and the last mitmdump output lines
    - Record each S1–S5 result and the chosen path (primary, or fallback F if S4 or S5 fails) in `design.md` under Q2 ("Verified vs assumed") and close Open Item 1 (and Requirements Open Items 1–2 by note in the design); apply the table's fallbacks for S1–S3 if needed
    - _Requirements: 2.2, 2.4, 3.1, 3.3_

- [x] 2. Write the pure helpers `routing.py` and `events.py`
  - [x] 2.1 Write `revenant/haunt/__init__.py`, `errors.py`, `routing.py` and `events.py`
    - `errors.py`: `HauntError(stage, message, code)`, stages `preflight`, `revenant`, `proxy`, `victim`, `cleanup`
    - `routing.py` (no mitmproxy import): `RoutingTable(slug, hosts)` with `from_tombstone`, `route(table, host) -> str | None` (lowercase, strip one `:<digits>` suffix only when the rest has no `:`, equality), `parse_hosts(csv)`
    - `events.py`: `HauntEvent` (`ConfigDict(extra="forbid", frozen=True)`), `PREFIX = "HAUNT-EVENT "`, `encode`, `parse` (None for other lines and malformed JSON), `format_haunt_line` → `HAUNT <host> -> <slug|unrouted>  <status>  <n> B`
    - Create `tests/haunt/__init__.py`
    - _Requirements: 2.1, 2.7_
  - [x] 2.2 Write property test H1 in `tests/haunt/test_routing.py`
    - **Property 1 (H1): Routing is exact after case and port normalisation**: for any host (table hosts in mixed case, with or without `:<port>`, trailing dot, `[::1]`, other names, arbitrary text) `route` returns the slug iff the normalised host equals a lowercased table host
    - Examples: `ICHART.yahoo.com:80` routes; `ichart.yahoo.com.` and `[::1]` stay unrouted
    - **Validates: Requirements 2.1**
  - [x] 2.3 Write example tests in `tests/haunt/test_events.py`
    - `encode`/`parse` round trip; a non-event mitmdump line and malformed JSON parse to None; `format_haunt_line` gives `HAUNT ichart.yahoo.com -> yahoo-finance-ichart  200  390 B` and the `unrouted` form
    - _Requirements: 2.7_

- [x] 3. Write the Haunt_Proxy (`addon.py`, `proxy.py`)
  - [x] 3.1 Write `addon.py` and `proxy.py`
    - `addon.py`: the only module importing mitmproxy; class `Haunt` with `load` (options `haunt_slug`, `haunt_hosts`, `haunt_upstream_port`, `haunt_upstream_timeout` in seconds, default 10, so tests can inject a short timeout), `request` and `http_connect`, using fallback F from design Q2; routes on the client's `flow.request.host`; one `HAUNT-EVENT {json}` line per answered request, flushed
    - `request` is `async def`. For a Routed_Host it forwards with `http.client.HTTPConnection("127.0.0.1", upstream_port, timeout=<haunt_upstream_timeout>)` (`putrequest(method, raw path bytes, skip_host=True, skip_accept_encoding=True)`, then every original header in order including repeats, then the body) inside `await asyncio.to_thread(...)`, so a hung revenant never blocks mitmproxy's event loop. It sets `flow.response` from the reply, so mitmproxy opens no upstream connection. The `response`/`error` hooks are not used for routed flows; events are emitted from `request` and `http_connect`
    - Routed: forward the original method, raw path+query bytes, headers (`Host` stays the dead hostname) and body to `127.0.0.1:<upstream>`; relay status, headers and body, adding only `X-Revenant-Haunt: <slug>`. Unrouted and `CONNECT`: 502 `text/plain` one-liner with `X-Revenant-Haunt: unrouted`, no upstream connection. Upstream failure: any exception (connection refused, timeout, any other error), caught both inside the thread function and around the `await asyncio.to_thread(...)` call, becomes a 502 `text/plain` one-liner naming the slug with `X-Revenant-Haunt: <slug>`; the proxy never crashes or hangs on a routed request
    - `proxy.py`: `mitmproxy_available()` (`importlib.util.find_spec`, no import), `mitmdump_path()`, `probe_port(port)`, `proxy_argv(...)` (includes the `haunt_upstream_timeout` option), `start_proxy(argv, env, on_event, on_line) -> ProxyHandle` (reader thread, `utf-8`/`errors="replace"`, last 50 non-event lines kept, `stdin=DEVNULL`, `PYTHONPATH` = repo root in the child env only), `wait_listening(proc, port, 10.0)`
    - _Requirements: 1.3, 1.4, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 3.1, 3.2_
  - [ ]* 3.2 Write property test H2 in `tests/haunt/test_proxy.py`
    - **Property 2 (H2): Path and query are forwarded byte for byte**: for any target `/table.csv?<query>` mixing `^ . - ,`, `%5E`/`%5e`, empty values and repeated keys, the 127.0.0.1 echo server receives exactly the same target bytes and `Host: ichart.yahoo.com`; one mitmdump per module, `max_examples=25`
    - **Validates: Requirements 2.2**
  - [x] 3.3 Write example tests in `tests/haunt/test_proxy.py` (skipped without mitmproxy)
    - `nohost.invalid` → 502 + `X-Revenant-Haunt: unrouted`; `CONNECT` → 502, no tunnel; fallback F's two 502s, both with an injected `haunt_upstream_timeout` of at most 2 s: (a) upstream port closed → 502 naming the slug with `X-Revenant-Haunt: <slug>`; (b) a 127.0.0.1 socket that accepts and never answers → the same 502 within the injected timeout plus 2 s slack, and a second request sent while (b) is pending still gets its answer (event loop not blocked); each answered request yields exactly one event with host, slug/unrouted, status and body length; the confdir holds the CA while running and nothing new appears under `~/.mitmproxy`; `probe_port` fails on a bound port
    - Then delete the S4 and S5 tests from `tests/haunt/test_spike.py` (they test mitmproxy `error`-hook behaviour that fallback F no longer uses); keep S1–S3. Goal: Haunt adds less than 20 s to the default suite; reuse one mitmdump per test module where possible and report the measured Haunt test time (`pytest tests/haunt --durations=10`)
    - _Requirements: 1.4, 2.4, 2.5, 2.6, 2.7, 3.2, 3.3_

- [x] 4. Write the Victim judge (`victim.py`) and the Haunt_Record (`record.py`)
  - [x] 4.1 Write `victim.py` and `record.py`
    - `victim.py`: `valid_name`, `victim_python`, `snapshot`, `new_alive_logs`, `victim_env(base, proxy_url)` (sets `HTTP_PROXY`/`http_proxy`, removes `NO_PROXY`/`no_proxy`, adds nothing else), `run_victim(python, script, cwd, env, timeout=120) -> VictimResult` (captures output, terminates then kills on timeout, monotonic start/end), pure `verdict(result, log_json, events, table, window) -> list[str]` naming each failed Req 4.4 condition once
    - `record.py`: `HauntRecord` per the design's Data Models; `write_record(record, slug_dir, redactor)`: `model_dump_json(indent=2)` → Redactor → temp file in `crypt/<slug>/` → `os.replace` (or Exhume's `atomic_write` if it accepts that target; close design Open Item 2)
    - _Requirements: 1.5, 3.5, 4.3, 4.4, 5.1, 5.2, 5.3_
  - [ ]* 4.2 Write property test H4 in `tests/haunt/test_verdict.py`
    - **Property 4 (H4): The Alive_Verdict holds exactly when every condition holds**: for any Victim outcome, set of new evidence files, Victim_Log JSON and event list inside or outside the window, `verdict` is empty exactly when all five Req 4.4 conditions hold and otherwise names each failed condition once
    - **Validates: Requirements 4.4, 4.7**
  - [x] 4.3 Write example tests in `tests/haunt/test_verdict.py` and `tests/haunt/test_record.py`
    - One example per failed verdict condition; `valid_name` rejects empty, `.`, `..`, `a/b`, `a b`; `victim_env` sets the proxy pair and drops `NO_PROXY`/`no_proxy`; a sleeping stub Victim with an injected short timeout is terminated and fails the verdict
    - Record: all fields, forward-slash relative `victim_log`, a fake `KIRO_API_KEY`, an email and the Home_Path in every spelling are redacted; the replace leaves no temp file
    - _Requirements: 1.5, 3.5, 4.3, 4.4, 4.7, 5.1, 5.2, 5.3_

- [x] 5. Wire the runner (`runner.py`) and the `haunt` CLI command
  - [x] 5.1 Write `runner.py` and the CLI command
    - `haunt(slug, port, victim, deps: HauntDeps) -> HauntOutcome`; `HauntDeps` with `repo_root`, `victims_dir`, `victim_script`/`victim_evidence_dir` overrides, `redactor`, `print_line`, injectable limits
    - Preflight in the Req 1.7 order: port range → Tombstone + `server.py` → mitmproxy (`find_spec` + `mitmdump_path`, `pip install -e ".[haunt]"` hint) → bind probe → Victim; report every finding of the first failing check, exit 2, no process, file or socket other than the probe
    - Lifecycle: `free_port` → `serve` → `wait_ready` (30 s) → temp confdir (`revenant-haunt-`) → `start_proxy` → `wait_listening` (10 s); Serve_Mode prints `$env:HTTP_PROXY = "<Proxy_URL>"` and waits for Ctrl+C (exit 0); Victim_Mode snapshots evidence, runs the Victim with `victim_env`, prints its redacted output, then `victim <name> ALIVE through Haunt (<slug>)` (exit 0) or the exit code and each failed condition (exit 1)
    - `finally`: stop Victim, proxy, revenant with `check.stop` (10 s then kill); remove the confdir with retries for up to 5 s (leftover → `cleanup` error, exit 1); in Victim_Mode only, write the Haunt_Record (status `alive` or `dead`) whenever the Revenant_Server started; Serve_Mode never writes one; child failures print `error: <stage>: <message>` with the last mitmdump lines, exit 1; `os.environ` never touched
    - `revenant/cli.py`: `haunt(slug, port: int = 8080, victim: str | None = None)` beside `reanimate`; mitmproxy is not imported anywhere in the CLI process
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 3.3, 3.4, 3.5, 3.6, 4.1, 4.2, 4.3, 4.5, 4.6, 4.7, 4.8, 4.9, 5.1, 5.2, 5.3_
  - [x] 5.2 Write tests in `tests/haunt/test_preflight.py` and `tests/haunt/test_lifecycle.py`
    - Preflight: one example per exit-2 row of the design's Error Handling table, including `find_spec("mitmproxy")` returning None and `mitmdump` missing next to `sys.executable` (each exits 2 with the `pip install -e ".[haunt]"` hint, and mitmproxy is never imported in the CLI process), asserting the Req 1.7 order (an earlier failure hides later checks), no `Popen` made and no file written; `revenant exhume --help` works in a subprocess with mitmproxy blocked by a `sys.modules` shim; `os.environ` equal before and after a runner call
    - Lifecycle with stub children (`sys.executable -c` scripts, short injected limits): a revenant stub that never answers → `revenant` failure, exit 1, no child left; a proxy stub that exits early → `proxy` failure, exit 1; a stub that ignores terminate is killed after the grace; a simulated `KeyboardInterrupt` in Serve_Mode exits 0 and writes no `haunt.json`, in Victim_Mode exits 1 with "interrupted" and writes a `dead` record; Serve_Mode prints one Haunt_Line per answered request; the confdir is gone after every exit
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 3.3, 3.4, 4.2, 4.7, 4.8, 4.9, 5.1_

- [x] 6. Prove the chain offline: end-to-end test (H3) and Victim test
  - [x] 6.1 Write the end-to-end test and property test H3 in `tests/haunt/test_e2e.py`
    - Skip when mitmproxy or `crypt/yahoo-finance-ichart/server.py` is missing; start the revenant with `check.serve` on `free_port` and mitmdump on another free port, both on 127.0.0.1
    - E2E: `urllib.request` with `ProxyHandler({"http": proxy_url})` requests `http://ichart.yahoo.com/table.csv?s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv` (absolute-form to the proxy, no DNS); assert 200, the Header_Line, 5 Data_Rows, `X-Revenant-Haunt: yahoo-finance-ichart` and one `X-Revenant-Donor`
    - **Property 3 (H3): A routed response equals the direct response plus one header**: for any Daily_Request (`s` in the Donor_Index or not, `a`–`f` in range, out of range, empty or absent, `g` of `d`, `w` or empty) and any Routed_Host, status, body bytes and headers through the proxy equal the direct response except exactly one added `X-Revenant-Haunt` (excluding `Date`, `Connection`, `Transfer-Encoding`); `max_examples=25, deadline=None`
    - **Validates: Requirements 2.2, 2.3**
  - [x] 6.2 Write the offline Victim test in `tests/haunt/test_victim.py`
    - Skip when mitmproxy, the built `server.py` or `victims/ystockquote/.venv` is missing (Req 5.6)
    - Copy `victims/ystockquote/call_dead_api.py` byte for byte into `tmp_path`, run the runner in Victim_Mode with `HauntDeps(victim_script=tmp_path / "call_dead_api.py")`, the Victim_Python of `victims/ystockquote/.venv`, free ports and a `tmp_path` copy of `crypt/yahoo-finance-ichart/` for the Haunt_Record
    - Assert exit 0, the `victim ystockquote ALIVE through Haunt (yahoo-finance-ichart)` line, a new `*-alive.json` under `tmp_path/evidence/`, `haunt.json` with status `alive` in the `tmp_path` copy, and a `scope.snapshot` of `victims/` equal before and after
    - _Requirements: 4.3, 4.4, 4.5, 4.6, 5.1, 5.4, 5.5, 5.6_

- [x] 7. Checkpoint: lint and the full default suite
  - Run `.venv\Scripts\ruff check .` and `.venv\Scripts\python -m pytest`; all non-live tests pass and none is skipped for a reason other than a missing mitmproxy, built server or Victim venv. The repo has no README, so no docs change. Ensure all tests pass, ask the user if questions arise.

- [x] 8. Manual live demo (needs a real Windows console)
  - [x] 8.1 Run Victim_Mode for real and commit its outputs
    - Run `.venv\Scripts\revenant haunt yahoo-finance-ichart --victim ystockquote` from the repo root; confirm exit 0, `[ALIVE] ystockquote.get_historical_prices('AAPL', '2016-01-04', '2016-01-08')`, `rows:   5`, the `ALIVE through Haunt` line and one Haunt_Line per request
    - Paste the full console output into the task report (and the reply)
    - Commit the new `victims/ystockquote/evidence/<ts>-alive.json` exactly as the Victim wrote it (never edit it) and `crypt/yahoo-finance-ichart/haunt.json`; stage only those two files
    - If the run fails, report the exit code and the failed conditions; retry at most once, then STOP and report
    - Last step: print, for the operator, the exact two-terminal demo commands, the Ctrl+C note and the suggested process check from the operator note below; the agent's work on this plan ends here
    - _Requirements: 4.3, 4.4, 4.5, 4.6, 5.1, 5.3_

  Operator demo (done by hand by the operator while screen-recording; not an agent task):

  ```
  Terminal 1:  revenant haunt yahoo-finance-ichart
  Terminal 2:  $env:HTTP_PROXY = "http://127.0.0.1:8080"
               victims\ystockquote\.venv\Scripts\python victims\ystockquote\call_dead_api.py
  ```

  Ctrl+C in Terminal 1 ends Serve_Mode; Serve_Mode writes no `haunt.json`. Afterwards, check for leftover processes
  with `Get-Process python, mitmdump -ErrorAction SilentlyContinue`.

## Notes

- Tasks run in order; each ends with ruff, the default pytest suite and one `haunt: task N - <title>` commit of only the files it touched.
- Task 1 is a spike with a stop rule: an install or startup failure stops the plan for the user; another proxy is never substituted without asking. Its result (primary path or fallback F) is recorded in `design.md` before task 3.
- H1, H3 and the e2e test are required; H2 and H4 are marked optional (`*`). H2's examples-level coverage stays in the required e2e test (raw `s` forwarded) and H4's in the required verdict examples of 4.3.
- Subprocess-backed tests skip, never fail, when mitmproxy, the built server or the Victim venv is missing (Req 5.6).
- Task 8.1 is live; it is the only task that commits a Victim_Log, and only the one the Victim wrote. The two-terminal Serve_Mode demo under task 8 is done by the operator, not the agent.
- Never edit `victims/` (beyond the Victim's own log), `evidence/`, `.kiro/steering/` or `crypt/*/server.py`.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2"] },
    { "id": 2, "tasks": ["2.1"] },
    { "id": 3, "tasks": ["2.2", "2.3", "3.1", "4.1"] },
    { "id": 4, "tasks": ["3.2", "4.2", "5.1"] },
    { "id": 5, "tasks": ["3.3", "4.3", "5.2"] },
    { "id": 6, "tasks": ["6.1", "6.2"] },
    { "id": 7, "tasks": ["8.1"] }
  ]
}
```
