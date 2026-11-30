# Requirements Document

## Introduction

Haunt is stage 5 of Revenant. `revenant haunt <slug>` starts the slug's Revenant_Server and a local
plain-HTTP forward proxy (a mitmproxy addon), so that an unmodified old client that still calls a dead
hostname reaches the revenant instead. The client is redirected only through `HTTP_PROXY`; its code,
its installed library and the system's network settings stay untouched.

The MVP target is `yahoo-finance-ichart` with the `ystockquote` Victim. Success means that this demo
works on Windows:

```
Terminal 1:  revenant haunt yahoo-finance-ichart
Terminal 2:  $env:HTTP_PROXY = "http://127.0.0.1:8080"
             victims\ystockquote\.venv\Scripts\python victims\ystockquote\call_dead_api.py
```

and prints `[ALIVE] ystockquote.get_historical_prices('AAPL', '2016-01-04', '2016-01-08')` and
`rows:   5`, and writes `victims/ystockquote/evidence/<ts>-alive.json`. The single-terminal form
`revenant haunt yahoo-finance-ichart --victim ystockquote` runs the same demo and judges it.

Per steering, an endpoint counts as alive only when its Pulse tests pass and a Victim_Log records
ALIVE through Haunt. Haunt establishes only the second half.

References of the form "Gen x.y" cite acceptance criteria of the generated spec
`.kiro/specs/revenant-yahoo-finance-ichart/requirements.md`. References of the form "Re x.y" cite
`.kiro/specs/reanimate/requirements.md`.

## Glossary

- **Haunt_Runner**: the `revenant haunt <slug>` command in `revenant/haunt/`.
- **Haunt_Proxy**: the mitmproxy addon, run in mitmproxy's regular (forward-proxy) mode, that receives the Victim's requests.
- **Tombstone**: the manifest `tombstones/<slug>.toml`, loaded with Exhume's `load_tombstone`.
- **Routing_Table**: the mapping from each host listed in the Tombstone's `hosts` field to the slug.
- **Route_Function**: the pure function that takes the Routing_Table and a request's target host and returns the slug or no slug. The Route_Function imports nothing from mitmproxy.
- **Target_Host**: the hostname of a request's absolute-form target URL (`GET http://<host>[:<port>]/...`), without its port.
- **Routed_Host**: a Target_Host for which the Route_Function returns a slug.
- **Unrouted_Host**: a Target_Host for which the Route_Function returns no slug.
- **Revenant_Server**: the FastAPI app in `crypt/<slug>/server.py` (Re glossary), started with `serve` from `revenant/reanimate/check.py`.
- **Proxy_Port**: the TCP port on 127.0.0.1 where the Haunt_Proxy listens; 8080 unless the `--port` option sets another value.
- **Proxy_URL**: `http://127.0.0.1:<Proxy_Port>`.
- **Haunt_Line**: one console line per request the Haunt_Proxy answers, of the form `HAUNT <Target_Host> -> <slug or unrouted>  <status>  <n> B`, where `<n>` is the response body length in bytes, for example `HAUNT ichart.yahoo.com -> yahoo-finance-ichart  200  390 B`.
- **Serve_Mode**: a Haunt_Runner run without the `--victim` option.
- **Victim_Mode**: a Haunt_Runner run with the `--victim <name>` option.
- **Victim**: an untouched old client in `victims/<name>/`, run by its script `victims/<name>/call_dead_api.py`.
- **Victim_Python**: the Victim's own interpreter, `victims/<name>/.venv/Scripts/python.exe` on Windows and `victims/<name>/.venv/bin/python` elsewhere.
- **Victim_Log**: a run log `victims/<name>/evidence/<ts>-dead.json` or `<ts>-alive.json`, written only by the Victim's script. Its keys include `status`, `rows`, `library_unmodified`, `http_proxy` and `urls_called`.
- **Alive_Verdict**: the Victim_Mode outcome defined in Requirement 4.4.
- **Haunt_Record**: `crypt/<slug>/haunt.json`, written only in Victim_Mode.
- **Redactor**: the `Redactor` of `revenant/reanimate/redact.py` (Re 7.2), built with `Redactor.from_env()`.
- **Home_Path**, **Email_Like_String**: as defined in the Reanimate glossary.

## Requirements

### Requirement 1: Command and preflight

**User Story:** As the Revenant operator, I want one command that refuses to start when a prerequisite is missing, so that the demo never fails halfway with an unclear error.

#### Acceptance Criteria

1. THE Haunt_Runner SHALL accept the command `revenant haunt <slug>` with the options `--port <n>` (Proxy_Port, an integer from 1 to 65535, default 8080) and `--victim <name>`, and IF `--port` is not an integer from 1 to 65535, THEN THE Haunt_Runner SHALL print a message that names the `--port` option and the allowed range and exit with code 2 before starting any process.
2. IF `tombstones/<slug>.toml` does not exist (unknown slug) or fails validation by `load_tombstone`, or `crypt/<slug>/server.py` does not exist, THEN THE Haunt_Runner SHALL print the path of each missing or invalid file and exit with code 2.
3. IF mitmproxy is not installed (`importlib.util.find_spec("mitmproxy")` returns None) or the `mitmdump` executable is missing next to `sys.executable` (`mitmdump.exe` on Windows), THEN THE Haunt_Runner SHALL print a message that names the missing package or executable and the command `pip install -e ".[haunt]"`, and exit with code 2. This check SHALL import nothing from mitmproxy; the CLI process never imports mitmproxy (1.6).
4. WHEN the Haunt_Runner checks the Proxy_Port, THE Haunt_Runner SHALL bind a TCP socket to 127.0.0.1 on the Proxy_Port and close that socket before the Haunt_Proxy starts, and IF that bind fails, THEN THE Haunt_Runner SHALL print a message that names the Proxy_Port and the `--port` option and exit with code 2. A port taken by another program after the probe closes and before the Haunt_Proxy binds is an accepted race, handled as a Haunt_Proxy start failure under Requirement 4.8 (exit code 1).
5. WHERE the `--victim` option is given, IF its value is empty, contains any character other than ASCII letters, digits, `.`, `-` and `_`, equals `.` or `..`, or names a Victim whose folder `victims/<name>/`, script `call_dead_api.py` or Victim_Python does not exist, THEN THE Haunt_Runner SHALL print the offending name or each missing path and exit with code 2.
6. THE `pyproject.toml` SHALL declare the optional dependency group `haunt = ["mitmproxy>=12,<13"]` under `[project.optional-dependencies]`, and THE Revenant CLI process SHALL never import mitmproxy (only the separate `mitmdump` process loads it), so that `revenant exhume`, `revenant autopsy`, `revenant reanimate` and the FastAPI app run without mitmproxy installed.
7. WHEN the Haunt_Runner is invoked, THE Haunt_Runner SHALL run the preflight checks in this fixed order: the `--port` range (1.1), the Tombstone and `crypt/<slug>/server.py` (1.2), the mitmproxy check (1.3), the Proxy_Port bind probe (1.4), then the Victim (1.5, Victim_Mode only). THE Haunt_Runner SHALL report every finding of the first check that fails, exit with code 2 without running the later checks, and start no process, open no listening socket other than the probe of 1.4, and write no file before every check has passed.

### Requirement 2: Routing and forwarding

**User Story:** As an unmodified old client, I want my request to a dead hostname to reach the revenant unchanged, so that my hard-coded URL works again (Gen 1.1–1.3).

#### Acceptance Criteria

1. THE Route_Function SHALL lowercase the Target_Host and each Routing_Table host, remove any `:<port>` suffix from the Target_Host, and return the slug only when the two strings are equal. For every other Target_Host it SHALL return no slug. The Route_Function applies no other normalisation, so a Target_Host with a trailing dot (for example `ichart.yahoo.com.`) or a bracketed IPv6 literal (for example `[::1]`) is an Unrouted_Host.
2. WHEN the Haunt_Proxy receives a plain-HTTP request whose Target_Host is a Routed_Host, THE Haunt_Proxy SHALL open its connection only to the Revenant_Server's port on 127.0.0.1. It SHALL forward the method, the path and the query string byte for byte (including percent-encoding such as `s=%5EGSPC` and raw characters such as `s=^DJI`), every request header with its original value, and the body. The `Host` header keeps the original dead hostname, for example `ichart.yahoo.com`, and the Haunt_Proxy adds no request header and removes none.
3. WHEN the Revenant_Server answers a forwarded request, THE Haunt_Proxy SHALL relay the status code, every response header with its original value, and every body byte to the client. It SHALL add exactly one header, `X-Revenant-Haunt: <slug>`, and remove none, so that the Revenant_Server's `X-Revenant-Donor` header reaches the client (Gen 6.1).
4. IF the Revenant_Server refuses the connection for a forwarded request or gives no complete response within 10 seconds, THEN THE Haunt_Proxy SHALL answer the client with status 502, `Content-Type: text/plain`, a one-line body that names the slug, and the header `X-Revenant-Haunt: <slug>`.
5. IF the Haunt_Proxy receives a plain-HTTP request whose Target_Host is an Unrouted_Host, THEN THE Haunt_Proxy SHALL answer the client itself with status 502, `Content-Type: text/plain`, a one-line body that names the Target_Host, and the header `X-Revenant-Haunt: unrouted`. It SHALL make no DNS lookup and open no connection for that request.
6. IF the Haunt_Proxy receives a `CONNECT` request, THEN THE Haunt_Proxy SHALL answer with status 502 and the header `X-Revenant-Haunt: unrouted`. It SHALL open no tunnel, make no DNS lookup and open no connection to the named host.
7. WHEN the Haunt_Proxy answers any request, THE Haunt_Runner SHALL print exactly one Haunt_Line for that request. The Haunt_Line carries the Target_Host as the client sent it but without its port, the status code the client received, and the length in bytes of the body the client received. It shows `unrouted` in place of the slug for an Unrouted_Host and for a `CONNECT` request, whose Target_Host is the host named in the `CONNECT` line.

### Requirement 3: Safety boundaries

**User Story:** As a contributor bound by necromancy ethics, I want Haunt to touch nothing beyond the client it was asked to redirect, so that the user's machine and the public internet are never affected.

#### Acceptance Criteria

1. THE Haunt_Proxy SHALL run only in mitmproxy's regular mode and SHALL listen only on 127.0.0.1 at the Proxy_Port. It SHALL use none of mitmproxy's local, transparent, reverse, upstream, SOCKS or WireGuard modes, so that no process the Haunt_Runner starts listens on any other address.
2. THE Haunt_Proxy SHALL handle plain HTTP only. It SHALL terminate no TLS connection and open no TLS connection to any host, so that no HTTPS request is intercepted and every `CONNECT` request is answered as Requirement 2.6 states.
3. WHEN the Haunt_Runner starts the Haunt_Proxy, THE Haunt_Runner SHALL point mitmproxy's configuration directory at a temporary directory that it created for that run. It SHALL delete that directory on every exit covered by Requirement 4.9, so that after the run no mitmproxy file exists under the Home_Path that did not exist before (including `~/.mitmproxy`), no temporary directory from the run remains, and no CA has been added to any trust store (inferred: mitmproxy creates its CA files in that directory at startup).
4. THE Haunt_Runner SHALL leave the system proxy settings, the Windows registry and the hosts file unchanged. Its own process environment SHALL hold the same variables with the same values at exit as at start, in both Serve_Mode and Victim_Mode.
5. THE Haunt_Runner SHALL set `HTTP_PROXY` and `http_proxy` only in the environment of a Victim child process that it starts in Victim_Mode (Requirement 4.3). In Serve_Mode it SHALL set them in no environment and only print the line of Requirement 4.2.
6. THE Haunt_Runner SHALL pick the Revenant_Server's port with `free_port`, start the server with `serve`, wait for it with `wait_ready` (30 seconds, Requirement 4.1) and stop it with `stop` (10 seconds, Requirement 4.9), all from `revenant/reanimate/check.py`. Haunt SHALL contain no second server launcher, so the Revenant_Server listens only on 127.0.0.1.

### Requirement 4: Serve_Mode and Victim_Mode lifecycle

**User Story:** As a hackathon entrant recording a 3-minute video, I want Haunt to start, report and stop cleanly in both demo forms, so that the resurrection is visible on screen and leaves nothing running.

#### Acceptance Criteria

1. WHEN the preflight of Requirement 1 passes, THE Haunt_Runner SHALL start the Revenant_Server, wait for it with `wait_ready` (at most 30 seconds), then start the Haunt_Proxy on the Proxy_Port, and SHALL start the Victim or print the Serve_Mode readiness line only after `wait_ready` has succeeded and the Haunt_Proxy accepts a TCP connection on 127.0.0.1 at the Proxy_Port within 10 seconds of its start (inferred: 10 seconds).
2. WHILE the Haunt_Runner is in Serve_Mode, WHEN both processes answer as defined in 4.1, THE Haunt_Runner SHALL print the Proxy_URL as the line `$env:HTTP_PROXY = "<Proxy_URL>"`, print one Haunt_Line per answered request (2.7), and run until the operator presses Ctrl+C. When the operator presses Ctrl+C, it SHALL stop both processes and exit with code 0, writing no Haunt_Record.
3. WHILE the Haunt_Runner is in Victim_Mode, WHEN both processes answer as defined in 4.1, THE Haunt_Runner SHALL record the set of file names in `victims/<name>/evidence/` and then run `victims/<name>/call_dead_api.py` with the Victim_Python. The working directory SHALL be the repository root, and the environment SHALL equal the Haunt_Runner's own with `HTTP_PROXY` and `http_proxy` set to the Proxy_URL and `NO_PROXY` and `no_proxy` removed. The Haunt_Runner SHALL capture the Victim's stdout and stderr, force-terminate the Victim process if it is still running 120 seconds after it started (inferred: 120 seconds), and then stop the Revenant_Server and the Haunt_Proxy.
4. WHILE the Haunt_Runner is in Victim_Mode, WHEN the Victim process exits or is terminated under 4.3, THE Haunt_Runner SHALL report the Alive_Verdict only if all of these hold:
   - the Victim exited on its own within 120 seconds with code 0;
   - `victims/<name>/evidence/` contains a file matching `*-alive.json` whose name was not in the set recorded under 4.3 (a "new" Victim_Log; the Victim's 1-second file-name resolution is accepted);
   - that new Victim_Log has `status` equal to `ALIVE` and `library_unmodified` equal to `true`;
   - its `urls_called` holds at least one URL whose Target_Host is a Routed_Host;
   - the Haunt_Proxy relayed at least one status-200 response from the Revenant_Server between the Victim's start and its exit.
5. WHEN the Victim process has exited or been terminated in Victim_Mode, THE Haunt_Runner SHALL print, after the exit and whether or not the Alive_Verdict holds, the Victim's complete captured stdout and stderr, each line passed through the Redactor (Requirement 5.2), so that lines such as `[ALIVE] ...` and `rows:   5` appear on screen.
6. WHEN the Alive_Verdict holds, THE Haunt_Runner SHALL print, after the Victim output of 4.5, the line `victim <name> ALIVE through Haunt (<slug>)` and exit with code 0. It SHALL print no line that says the slug or any endpoint is alive, leaving that claim to the Pulse check.
7. IF the Alive_Verdict does not hold in Victim_Mode, including when the Victim was terminated under 4.3 or the operator pressed Ctrl+C, THEN THE Haunt_Runner SHALL print, after the Victim output of 4.5, the Victim's exit code (or that it was terminated) and each Alive_Verdict condition of 4.4 that failed, and exit with code 1.
8. IF `wait_ready` does not succeed within 30 seconds, the Haunt_Proxy does not accept a TCP connection within the 10 seconds of 4.1, or the Revenant_Server or Haunt_Proxy process exits while the Haunt_Runner still needs it, THEN THE Haunt_Runner SHALL print which process failed, stop every process it started, and exit with code 1.
9. WHEN the Haunt_Runner exits for any reason after starting a process, including Ctrl+C and an unhandled exception, THE Haunt_Runner SHALL stop the Victim, the Haunt_Proxy and the Revenant_Server. It SHALL force-terminate any of them that has not exited within 10 seconds of the stop request, so that no process started by the Haunt_Runner is still running after the Haunt_Runner exits.

### Requirement 5: Haunt_Record, redaction and write scope

**User Story:** As the Revenant operator, I want each haunt recorded without secrets, so that the committed record proves the resurrection and leaks nothing personal.

#### Acceptance Criteria

1. WHEN a Victim_Mode run that started the Revenant_Server ends, THE Haunt_Runner SHALL write the Haunt_Record, replacing any earlier one, with: the slug, the Victim name, the status (`alive` when the Alive_Verdict holds, `dead` otherwise), the Victim exit code (null when the Victim never started), the path of the new Victim_Log (as defined in Requirement 4.4) relative to the repository root with forward slashes (null when none appeared), that Victim_Log's `urls_called` (empty when none appeared), one entry per request the Haunt_Proxy answered, in the order it answered them, with its Target_Host, its slug or `unrouted`, its HTTP status code and its response body length in bytes, and the run's start and end times in ISO 8601 UTC.
2. THE Haunt_Runner SHALL pass the Haunt_Record text and every console line, including each relayed line of Victim output, through the Redactor before writing or printing it, so that neither the Haunt_Record nor the console output contains the `KIRO_API_KEY` value, an Email_Like_String or the Home_Path in any of its spellings.
3. In Serve_Mode, THE Haunt_Runner SHALL create or modify no file in the repository. In Victim_Mode, THE Haunt_Runner SHALL create or modify files in the repository only at the Haunt_Record path, writing it as a temporary file in `crypt/<slug>/` that then replaces the Haunt_Record so that no partial Haunt_Record is ever visible. It SHALL write nothing under `victims/`, `evidence/`, `tombstones/` or `.kiro/`, so that the Victim's own script stays the only writer of Victim_Logs.
4. THE Haunt test suite, run with the default `-m 'not live'` selection, SHALL pass with no network connection other than to 127.0.0.1 and SHALL create, modify or delete no file under `victims/`.
5. WHEN a test in the default selection runs a real Victim, THE test SHALL run a byte-for-byte copy of `victims/<name>/call_dead_api.py` placed in a temporary directory with that Victim's Victim_Python, so that the resulting Victim_Log is written under that temporary directory and not under `victims/<name>/evidence/`.
6. IF the Victim_Python of the Victim a test needs does not exist, THEN THE Haunt test suite SHALL report that test as skipped, not failed.

## Deferred

- HTTPS interception of non-pinned clients on the user's own device with explicit consent (product non-goal for the MVP). Pinned clients stay out of scope.
- A Routing_Table built from every Tombstone and every built revenant in one proxy.
- Reading the `urls_called` of Victim_Logs as client-request evidence for Exhume.
- Victims that ignore `HTTP_PROXY`.

## Resolved decisions

- mitmproxy regular mode on 127.0.0.1, as an optional `haunt` extra, so the deploy container stays small (1.6, 3.1).
- Unrouted hosts and `CONNECT` answer 502 from the proxy and are never forwarded (2.5, 2.6).
- The proxy adds `X-Revenant-Haunt` and changes nothing else in a routed response (2.3).
- `HTTP_PROXY` is set only in a child the Haunt_Runner starts; Serve_Mode prints the line for the operator to set (3.5, 4.2).
- Victim_Mode demands a new `*-alive.json` with `library_unmodified` true and a routed URL in `urls_called`, plus a 200 seen by the proxy, so a Victim that bypassed the proxy cannot pass (4.4).
- `NO_PROXY` and `no_proxy` are removed from the Victim's environment so a stray bypass entry cannot skip the proxy (4.3, inferred).
- Serve_Mode writes no Haunt_Record; only Victim_Mode records a judged run (4.2, 5.1).
- Preflight checks mitmproxy with `find_spec` and the `mitmdump` path; the CLI process never imports mitmproxy (1.3, 1.6).
- Offline tests run a byte-for-byte copy of the Victim script in a temporary directory, so they never write under `victims/` (5.4–5.6).

## Open items

1. Confirm that mitmproxy 12 writes its CA files into the configured `confdir` at startup even in regular mode with no TLS traffic, and that pointing `confdir` at a temporary directory keeps `~/.mitmproxy` untouched (3.3).
2. Confirm that mitmproxy's `request.host` change for forwarding keeps the original `Host` header, or restore it explicitly (2.2). The Revenant_Server answers any Host header, so the demo works either way.
