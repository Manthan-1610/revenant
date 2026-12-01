# Implementation Plan: Pulse

## Overview

Python 3.12 implementation of `revenant pulse <slug> [--url URL] [--examples N] [--seed S]`, following the
modules in `design.md` (`revenant/pulse/{patterns,query,oracle,errors,preflight,record,replay,target,strategies,
judges,engine,properties,runner}.py` and the `pulse` command in `revenant/cli.py`). Tasks 1 to 3 build the pure
parts with no server and no network: the Oracle, the preflight and the PL6 classification. Task 4 adds the Target
lifecycle. Task 5 adds the Hypothesis harness and PL1 to PL8. Task 6 wires the record, the runner and the CLI.
Task 7 proves each Property catches its defect with the Mutant_Servers. Task 8 runs the committed revenant end to
end, checks cross-process determinism and commits `crypt/yahoo-finance-ichart/pulse.json`.

Two small additions to the design's module list: `Observed` and `Failure` (design, Data Models, in-memory) live in
`query.py`, so `errors.py`, `replay.py`, `target.py` and `judges.py` share them; and the pure defect transforms of
the Mutant_Server table live in `tests/pulse/fixtures/defects.py`, so P5, P11 and the Mutant_Servers apply the same
transforms.

Reused, imported and never copied: `free_port`, `serve`, `wait_ready`, `stop`, `base_url`, `donor_header`
(`revenant.reanimate.check`), `ReanimateError`, `Redactor.from_env()`, `DonorIndex`, `DonorEntry`
(`revenant.reanimate`), `load_tombstone`, `TombstoneError`, `Index`, `IndexEntry`, `atomic_write`
(`revenant.exhume`), `load_contract`, `Contract`, `parse_body`, `yahoo_number` (`revenant.autopsy`).

Tests use pytest and Hypothesis in `tests/pulse/`. The default `-m 'not live'` suite talks only to 127.0.0.1 and
sends no Wayback request (Req 8.7). Every test that runs the Pulse_Runner on the real inputs copies `tombstones/`,
`crypt/<slug>/` and `evidence/<slug>/` (without `cdx/`) into `tmp_path` and passes `PulseDeps(root=tmp_path)`.
Each property test carries the comment `# Feature: pulse, Property <n> (P<n>): <title>`; P1 to P8, P10 and P12 use
`@settings(max_examples=100)`, P9 uses `max_examples=20, deadline=None` to stay within 3 s of the 60 s budget, P11 uses `max_examples=10, deadline=None` with `--examples 5` per run (design,
Testing Strategy). These tests use pytest's normal Hypothesis settings; only the runner under test uses
`PULSE_SETTINGS`.

**Execution rules (every task):**
- Before each commit run `.venv\Scripts\ruff check .` and `.venv\Scripts\python -m pytest` (default selection,
  `-m 'not live'` from `addopts`); both must pass.
- One commit per task with the message `pulse: task N - <title>`. Stage only the files the task touched, by name;
  never `git add -A` or `git add .`.
- Never edit `evidence/`, `victims/`, `crypt/*/server.py` or `.kiro/steering/`.
- Haunt's tasks run before Pulse's and also touch `revenant/cli.py` and `pyproject.toml`. Pulse's edits there stay
  small and additive: one `pulse` command beside `haunt`, one `pulse = ["hypothesis"]` extra; `hypothesis` stays in
  `dev`; no existing line changes.
- Tests never write the committed `crypt/yahoo-finance-ichart/pulse.json`; they use `tmp_path` roots. Only task
  8.4 writes it, by running the command by hand.
- If a test fails twice, stop and report instead of trying again.
- Test-time budget: Pulse's tests may add at most 120 s to the default `pytest` run (measure with
  `.venv\Scripts\python -m pytest tests/pulse --durations=10` and report the total); mutant and end-to-end tests
  run the Pulse_Runner with `--examples` at most 20 (so Hypothesis `max_examples` <= 20); and they share one server
  per test module (module-scoped fixture) where the design allows. The budget is 120 s because the mutant and
  end-to-end tests each do a full Pulse_Runner run (~5 s each), measured at 74 s after task 7.

## Tasks

- [x] 1. Write the pure Oracle (`patterns.py`, `query.py`, `oracle.py`)
  - [x] 1.1 Write `revenant/pulse/__init__.py`, `patterns.py` and `query.py`
    - `patterns.py` (no hypothesis): `YAHOO_NUMBER_RE` with a comment citing F23 and the Autopsy glossary (6 decimals, trailing zeros stripped, at least 2 kept); `VOLUME_RE` (F24); `NUMBER_PATTERNS = {"yahoo": YAHOO_NUMBER_RE}`; `media_type(content_type)` per the glossary Media_Type
    - `query.py`: `Query(pairs)` with `encode()` (values joined as stored, already in wire spelling) and `get(name)` (`urllib.parse.unquote`); `path_query(oracle, q)`; frozen dataclasses `Observed(status, headers, body)` and `Failure(request, expected, observed)`
    - Create `tests/pulse/__init__.py`
    - _Requirements: 3.4, 3.5, 4.5_
  - [x] 1.2 Write property test P3 in `tests/pulse/test_patterns.py`
    - **Property 3 (P3): The number patterns accept exactly the Yahoo spellings**: for any non-negative `Decimal` with at most 6 decimals `YAHOO_NUMBER_RE` matches `yahoo_number(v)`, and every matched string round-trips through `yahoo_number(Decimal(x))`; `VOLUME_RE` matches `str(n)` exactly when `n > 0`, matches `000`, and rejects every other leading-zero spelling
    - Examples, verbatim from Req 8.4: `60.860001`, `61.18`, `52.00`, `000`, `12345` match; `52.100`, `52.1`, `52`, `0`, `0123` do not
    - **Validates: Requirements 4.5, 8.4**
  - [x] 1.3 Write `oracle.py`
    - `build_oracle(contract, tombstone, donor_index, donor_bytes, error_page) -> Oracle`, raising `OracleProblems(list[str])` that names every missing or conflicting Contract field of Req 3.3; reads only the fields of Req 3.2 and no server code (Req 3.1)
    - `select_number_hypothesis` and `zero_volume_rule` exactly per Req 3.4, 3.5 (no name, two names, or a name other than `yahoo` → problem); `Donor` (lines and dates in file order, `oldest`, `newest`); `resolved_range`, `expected_rows`, `donor_for` (percent-decoded exact match), `is_lowercase_variant`, `demo_query` (first `donor_required` over `donor_cover`, else `s` only)
    - `g_values` and donor symbols are `sorted`; no iteration over an unordered `set` or `dict` (design D1)
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_
  - [x] 1.4 Write property test P1 in `tests/pulse/test_oracle.py`
    - **Property 1 (P1): Resolved_Range and expected rows match a naive reference**: for any fixture donor (random newest-first trading dates, Yahoo_Number values, `000` volumes), any Month_Offset (0 or 1) and any query whose `a`–`f` are each a valid value, empty or absent, `resolved_range` and `expected_rows` equal a naive reference byte for byte in file order; a start after the end gives no rows
    - **Validates: Requirements 3.6, 8.4**
  - [x] 1.5 Write property test P4 in `tests/pulse/test_oracle.py`
    - **Property 4 (P4): Oracle derivation reads only the listed Contract fields**: for any Contract variant (random `numbers[]` tables, Header_Variant year ties, `date_formats[]` with or without a tie at the greatest `last_year`, empty or present `content_types[]` and 404 media types), `build_oracle` returns the values of Req 3.3–3.5 or raises `OracleProblems` naming exactly the missing or conflicting fields; changing a field not listed in Req 3.2 leaves the Oracle equal
    - **Validates: Requirements 3.2, 3.3, 3.4, 3.5**
  - [x] 1.6 Write example tests in `tests/pulse/test_oracle.py`
    - Resolved_Range for full, start-only, end-only, `s_only` and `empty_range` requests under both Month_Offsets
    - On today's Contract: Newest_Daily_Header `Date,Open,High,Low,Close,Volume,Adj Close`, row-date format `%Y-%m-%d`, Number_Hypothesis `yahoo`, zero Volume `000`; each exit-2 case of Req 3.4 (no name, two names, `fixed2` selected) and Req 3.5 (`volume_zero_other` > 0, `volume_zero_000` = 0) raises `OracleProblems` naming the problem
    - `demo_query` gives `s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv`; `^GSPC` and `%5EGSPC` both find the `^GSPC` donor
    - _Requirements: 3.3, 3.4, 3.5, 3.6, 8.4_

- [x] 2. Write the errors, the record models and the preflight (`errors.py`, `record.py`, `preflight.py`)
  - [x] 2.1 Write `errors.py` and the models in `record.py`
    - `errors.py`: `PulseError(stage, message, code)` with stages `preflight`, `target`, `pulse`; `PropertyFailure(failure: Failure)` as an `AssertionError` subclass
    - `record.py` models only (writing comes in task 6): `Status`, `Counterexample` (each string cut to 1000 characters), `ReplaySummary`, `PropertyResult` (validator: `counterexample` set exactly when status is `fail`; `exclude_if` drops absent `counterexample` and `replay`), `Beat`, `PulseRecord` (validator: `overall`, `failed`, `gaps` agree with `properties`; exactly PL1..PL8 in order), all `ConfigDict(extra="forbid", frozen=True)`
    - _Requirements: 7.3, 7.4_
  - [x] 2.2 Write `preflight.py`
    - `preflight(slug, url, root) -> Inputs`: runs every check of Req 1.2, collects all failures and raises `PulseError("preflight", ..., 2)` with one line per failure naming its path or value; calls `build_oracle`, so Contract problems of Req 3.3–3.5 are listed with the others; starts no process, opens no socket, writes no file
    - SHA-256 of each Donor_File against its entry; `hypothesis` checked with `importlib.util.find_spec` (no import), message naming `pip install -e ".[pulse]"`; `server.py` required only without `--url`
    - `parse_url(text) -> RemoteSpec | None`: scheme `http`/`https`, a host, no query, no fragment (an empty `?` or `#` is also rejected); default port filled; `RemoteSpec(scheme, host, port, path)` where `path` is the URL path with trailing slashes removed (`""` for the root); `display()` gives `scheme://host:port` with no path (the Pulse_Record `target`); `base()` gives `display() + path`
    - _Requirements: 1.2, 1.3, 2.2, 3.3, 3.4, 3.5_
  - [x] 2.3 Write property test P9 in `tests/pulse/test_preflight.py`
    - **Property 9 (P9): Preflight lists every failed check and touches nothing**: for any subset of injected breakages of a `tmp_path` input tree (missing or invalid Tombstone or Contract, wrong `months.indexing`, missing Donor_Index, a missing Donor_File, a SHA-256 mismatch, missing Error_Page or Evidence_Index, a bad `--url`, a missing `server.py` without `--url`, `find_spec("hypothesis")` patched to None), `preflight` raises with code 2 and one line per breakage naming its path or value, and the tree is unchanged
    - Example: the missing-`hypothesis` line names `pip install -e ".[pulse]"`
    - `max_examples=20, deadline=None`; must take at most 3 s
    - **Validates: Requirements 1.2, 1.3**

- [x] 3. Write the PL6 classification and replay judge (`replay.py`)
  - [x] 3.1 Write `replay_query`, `classify` and `judge_replay` in `revenant/pulse/replay.py`
    - `replay_query(original)`: the query of `original` with `&amp;` then `&amp` replaced by `&` (F15); no `html.unescape`
    - `classify(oracle, index, evidence_root) -> Classification(replay_keys, self_keys, reasons)`: the first matching reason in the order of Req 5.1 (`error`, `older_era`, `interval_<g>`, `other_header`, `no_donor`, `out_of_coverage`, `self`); bodies read from `evidence_root / entry.path` and split with Autopsy's `parse_body` (Comment_Lines excluded, F16); keys ascending; no Unfit_Capture filter
    - `judge_replay(archived_dates, observed) -> Failure | None` per Req 5.2, 5.3
    - _Requirements: 5.1, 5.2, 5.3, 5.6_
  - [x] 3.2 Write property test P6 in `tests/pulse/test_replay.py`
    - **Property 6 (P6): Replay classification takes the first matching reason**: for any generated Evidence_Index (entries of every kind, both header eras, any `g` with `&amp`/`&amp;` artifacts, donor and non-donor `s`, bodies inside and outside donor coverage, Self_Captures), each entry gets the first reason of Req 5.1 that holds, the Replay_Captures are the unclassified entries in ascending key order, and reason counts plus the replay count equal the entry count
    - **Validates: Requirements 5.1, 5.6**
  - [x] 3.3 Write property test P7 in `tests/pulse/test_replay.py`
    - **Property 7 (P7): Replay comparison follows the one rule**: for any archived newest-first date list and any served response, `judge_replay` passes exactly when the status is 200 and the served dates no later than the archived newest date equal the archived dates in order; otherwise it reports the first position-wise difference (`missing` when absent), the observed status, or `no response`
    - **Validates: Requirements 5.2, 5.3**
  - [x] 3.4 Write example tests on today's evidence in `tests/pulse/test_replay.py`
    - `classify` on the committed inputs gives 7 Replay_Captures of 160 entries (2 MSFT, 5 YHOO), `self_keys == ["real-chart.finance.yahoo.com/20161013060742-H2R2B6VQ45DEIGK26TOZIV65UVVW4KM3"]` and exactly the counts of Req 5.5 (10 `error`, 53 `older_era`, 17 `interval_m`, 16 `interval_v`, 14 `interval_w`, 42 `no_donor`, 0 `other_header`, 0 `out_of_coverage`)
    - No Replay_Capture has a served timestamp earlier than 2008 (F20)
    - The 4 lowercase-symbol captures of Req 6.5 are classified `no_donor`, not replayed
    - _Requirements: 5.1, 5.5, 8.4, 8.5_

- [x] 4. Write the Target lifecycle (`target.py`)
  - [x] 4.1 Write `revenant/pulse/target.py`
    - `HttpTarget(base, transport=None, on_send=None, max_beats=300)`: one `httpx.Client(trust_env=False, follow_redirects=False, timeout=httpx.Timeout(10.0))`; `get(path_query, prop_id) -> Observed | None` streams the body and enforces a 10 s wall-clock deadline between chunks (design D5); URL built as a string, `RemoteSpec.base()` + `endpoint_path` + `?` + query (path prefix kept), so `^`, `%5E` and `%5e` reach the Target as written; appends a Beat (status `None` for no response) while fewer than 300 exist; `send_demo(query)` sends without a Beat
    - `start_local(slug_dir, root, limits) -> LocalTarget` via `free_port`, `serve`, `wait_ready` (30 s); a `ReanimateError` becomes `Flatline(reason)`; `LocalTarget.stop()` calls `check.stop` (10 s, then kill); no second launcher
    - `check_donor(observed, oracle) -> str | None`: the "target serves different donor data" message with both values (`absent` for no header) for a Remote_Target Demo_Request (Req 2.4)
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 7.4_
  - [x] 4.2 Write property test P12 in `tests/pulse/test_target.py`
    - **Property 12 (P12): Request URLs reach the Target as generated**: for any base URL accepted by `parse_url` and any `Query` (raw `^`, `%5E`/`%5e`, empty values, absent parameters), the request `HttpTarget` sends through an `httpx.MockTransport` has the base's scheme, host and port, path `<base path> + endpoint_path` and raw query `Query.encode()`, and decoding each value gives the generated value; the base-URL generator includes URLs with and without a path prefix and trailing slash; every string `parse_url` rejects lacks an `http`/`https` scheme or a host, or carries a query or fragment
    - **Validates: Requirements 2.2, 4.1**
  - [x] 4.3 Write example tests in `tests/pulse/test_target.py`
    - A 127.0.0.1 socket that accepts and never answers gives `None` after an injected short deadline and a Beat with `status_code: null`; the 301st request adds no Beat; `send_demo` adds no Beat
    - `start_local` on a `tmp_path` copy of `tests/reanimate/fixtures/server_silent.py` with short `Limits` returns a Flatline and leaves no process; on the reanimate fixture server it answers, and the process has exited after `stop`
    - `check_donor`: matching header passes; a missing header prints `absent`; a different value prints both
    - _Requirements: 2.1, 2.4, 2.5, 2.6, 2.7, 7.4, 8.7_

- [x] 5. Write the strategies, judges, Hypothesis engine and PL1 to PL8
  - [x] 5.1 Write `revenant/pulse/strategies.py`
    - Built from the Oracle only: `date_triple` (months 0–11 under the Month_Offset, optional 2-digit padding, real days only, each part `value`/`empty`/`absent`), `dates_near`, `daily_requests` (raw or `quote(sym, safe="")` symbols, weighted triple modes, `g` in `d`/empty/absent, `ignore=.csv` present or absent), `nonempty_requests` (range holding a donor date `d0`), `unknown_symbols` (excludes Donor_Symbols and Lowercase_Variants raw and decoded; sent percent-encoded), `case_variants`
    - _Requirements: 3.7, 4.1, 4.6, 6.1, 6.5_
  - [x] 5.2 Write property test P2 in `tests/pulse/test_strategies.py`
    - **Property 2 (P2): Generated requests are valid and stay in their class**: on the committed Oracle and on fixture Oracles, every present `a`, `d` plus the Month_Offset lies in 1..12 and every `b`, `e` is a real day of its month and year; every `nonempty_requests` range holds a Donor_Date; no `unknown_symbols` value, raw or decoded, is a Donor_Symbol or Lowercase_Variant; every `case_variants` value differs from its Donor_Symbol and equals it after `lower()`
    - **Validates: Requirements 3.7, 4.6, 6.1, 6.5**
  - [x] 5.3 Write `revenant/pulse/judges.py` and `tests/pulse/fixtures/defects.py`
    - `judges.py` (pure): `judge_shape` (both PL1 branches, single `X-Revenant-Donor`), `judge_order`, `judge_range`, `judge_month12` (subset rule of Req 4.4), `judge_numbers`, `judge_unknown`, `classify_interval`, `classify_case`, `aggregate`; `None` observed fails with `no response`; PL2–PL4 skip non-200s
    - `tests/pulse/__init__.py` already exists; create `tests/pulse/fixtures/__init__.py` and `defects.py`: a reference responder built from the Oracle (`reference(oracle, query) -> Observed`) and one pure transform per Mutant_Server defect of the design table (`oldest_first`, `one_indexed_months`, `fixed6_prices`, `unknown_200`, `dropped_row`, `wrong_header`)
    - _Requirements: 2.6, 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 6.2, 6.3, 6.4, 6.6, 6.7, 6.8_
  - [x] 5.4 Write property test P5 in `tests/pulse/test_judges.py`
    - **Property 5 (P5): Each judge catches its defect and only its defect**: for any fixture donor and any `daily_requests` example (or `unknown_symbols` for PL5), the reference response passes every judge; `Observed = None` fails every judge with `no response`; applying one defect from `defects.py` (when it changes the response) fails the judges Req 8.2 lists for it and passes the others
    - **Validates: Requirements 2.6, 4.1, 4.2, 4.3, 4.5, 4.6, 8.2**
  - [x] 5.5 Write property test P8 in `tests/pulse/test_judges.py`
    - **Property 8 (P8): Gap aggregation**: for any non-empty sequence of `gap`, `ok200` and per-response failures, `aggregate` returns `gap` exactly when all are `gap`, `pass` exactly when all are `ok200`, and otherwise a failure naming the first per-response failure or, for a mix, the first request of each class
    - **Validates: Requirements 6.2, 6.3, 6.4, 6.6, 6.7, 6.8**
  - [x] 5.6 Write `engine.py`, `properties.py` and `run_pl6` in `replay.py`
    - `engine.py`: `PULSE_SETTINGS` (default profile, `database=None`, `deadline=None`, `phases=(generate, shrink)`, `report_multiple_bugs=False`, all health checks suppressed, quiet), `run_property` with `@seed`, counting calls and catching `PropertyFailure` and `FlakyFailure` (`observed` prefixed `flaky: `), `isolated_storage()` via `set_hypothesis_home_dir` on a `revenant-pulse-hyp-` temp dir (design D1, D2, D4)
    - `properties.py`: `SPECS` for PL1–PL8 with the ids, titles and cites of the design's Property table; explicit examples after each Hypothesis run (month 12 for PL3, `s` absent and `s` empty for PL5, one per non-`d` `g` for PL7, one all-lowercase per symbol for PL8; design D3); `examples_run` = calls plus explicit examples; PL7 and PL8 call `aggregate`
    - `replay.py`: `run_pl6(ctx, classification)`: `gap` with no request below 5 replays; else each replay once in key order, `--examples` ignored; `ReplaySummary` text `replayed N of T`
    - _Requirements: 4.4, 4.6, 4.7, 5.2, 5.3, 5.4, 5.5, 6.1, 7.1_
  - [x] 5.7 Write tests in `tests/pulse/test_engine.py` and `tests/pulse/test_properties.py`
    - Engine: `from hypothesis.configuration import set_hypothesis_home_dir` works; a run writes nothing under `<cwd>/.hypothesis` (cwd set to `tmp_path`); a body failing on `integers()` above 1000 yields the shrunk value 1001
    - Properties against `HttpTarget` over `httpx.MockTransport` with the `defects.reference` responder: every PL ends `pass` (PL7, PL8 `gap` when the responder gives 404 + `X-Revenant-Note` and 404); the month-12 example passes under both the capping and the rollover reading; a 4-replay fixture index gives PL6 `gap` and sends no replay request
    - _Requirements: 4.4, 4.7, 5.4, 6.2, 6.6, 7.1, 8.7_

- [x] 6. Wire the record writer, the runner and the `pulse` CLI command
  - [x] 6.1 Write `write_record` in `record.py`, `runner.py`, the CLI command and the extra
    - `record.py`: `overall_of`, `exit_code_of` (pure); `write_record(path, record, redactor)`: `model_dump_json(indent=2)` → Redactor → `PulseRecord.model_validate_json` → `atomic_write`
    - `runner.py`: `pulse(slug, url, examples, seed, deps: PulseDeps) -> PulseOutcome(code, lines)` in the design's order: preflight → Oracle → Local_Target or Remote URL → Demo_Request once → donor check (Remote only, exit 2, no file) → PL1..PL8 inside `isolated_storage()` → `finally` stop the Local_Target → write the record (also for a Flatline, all `not_run`) → one redacted line per Property plus each counterexample; `KeyboardInterrupt` → stop, exit 1, no record; an unexpected exception → `error: pulse: internal: <exc>`, exit 1, no record; seed from `deps.draw_seed` when absent
    - `revenant/cli.py`: one `pulse(slug, url=None, examples: Annotated[int, typer.Option(min=1)] = 100, seed: Annotated[int | None, typer.Option(min=0)] = None)` command beside `haunt`, importing `revenant.pulse.runner` inside the body
    - `pyproject.toml`: add `pulse = ["hypothesis"]` after the `haunt` extra; `dev` keeps `hypothesis`
    - _Requirements: 1.1, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 2.3, 2.4, 2.5, 2.7, 2.8, 7.1, 7.3, 7.5_
  - [x] 6.2 Write property test P10 in `tests/pulse/test_record.py`
    - **Property 10 (P10): The Pulse_Record is consistent, bounded and secret-free**: for any Status assignment, flatline flag, counterexample strings of any length and Beat list of any length, the written record parses back to the same model, `overall`, `failed`, `gaps` and the exit code follow Req 1.4, 1.5, 7.3, `counterexample` appears exactly for `fail` with each string at most 1000 characters, at most the first 300 Beats are kept in order; for any embedded `KIRO_API_KEY` value, Email_Like_String or Home_Path spelling, the bytes on disk contain none of them
    - Example: `git check-ignore crypt/yahoo-finance-ichart/pulse.json` exits 1 (Req 7.6); a failed write leaves an earlier record byte-identical
    - **Validates: Requirements 1.4, 1.5, 7.3, 7.4, 7.5, 7.6**
  - [x] 6.3 Write property test P11 in `tests/pulse/test_determinism.py`
    - **Property 11 (P11): A fixed seed gives the same run**: for any seed and any responder from {reference, `dropped_row`, `fixed6_prices`} in `defects.py` behind `httpx.MockTransport`, two in-process `runner.pulse()` runs on a `tmp_path` root with the same `--seed` and `--examples 5` send the same `(property, path_query)` sequence (recorded through `PulseDeps.on_send`), give every Property the same Status and write records that differ only in `started_at`, `ended_at`, `elapsed_ms` and Beat `ms`; `max_examples=10, deadline=None`
    - **Validates: Requirements 7.1, 7.2**
  - [x] 6.4 Write exit-code and scope tests in `tests/pulse/test_runner.py`
    - One test per exit-2 row of the design's Error Handling table (Typer errors for a missing slug, `--examples 0`, `--seed -1`, an unknown option; each preflight row), each writing no file and starting no process
    - Remote donor mismatch (a `tmp_path` Donor_Index with a changed `served_timestamp`) exits 2 and writes nothing; a refused `--url` port gives a Flatline, exit 1 and a record with every Property `not_run`; a silent Local_Target (short `Limits`) gives a Flatline and leaves no process; a simulated `KeyboardInterrupt` exits 1 and leaves the earlier record unchanged; the Demo_Request is sent exactly once; a `tmp_path` repo snapshot shows only `pulse.json` changed; console lines are redacted
    - `revenant exhume --help` works in a subprocess with `hypothesis` blocked by a `sys.modules` shim (Req 1.7)
    - _Requirements: 1.2, 1.3, 1.6, 1.7, 1.8, 2.3, 2.4, 2.5, 2.7, 2.8, 8.6_

- [x] 7. Write the Mutant_Servers and the mutant isolation tests
  - [x] 7.1 Write `tests/pulse/fixtures/mutant.py`
    - One ASGI app wrapping the committed revenant: `load_revenant()` imports `crypt/yahoo-finance-ichart/server.py` with `importlib` under `sys.dont_write_bytecode = True`; `MUTANT_DEFECT` picks one transform from `defects.py` (plus `none`); `MUTANT_LOG`, when set, appends each raw request target to that file
    - The middleware buffers the inner response, transforms the body (or the request for `one_indexed_months`), recomputes `Content-Length` and copies every other header in order, including the single `X-Revenant-Donor`
    - _Requirements: 8.1_
  - [x] 7.2 Write `tests/pulse/test_mutants.py`
    - Skipped when `crypt/yahoo-finance-ichart/server.py` is absent; one module-scoped mutant per defect started with `sys.executable -B -m uvicorn tests.pulse.fixtures.mutant:app --host 127.0.0.1 --port <free_port>` and stopped with `check.stop`; each defect's mutant is one module-scoped server fixture shared by every test in the module that uses that defect, never restarted per test
    - These tests count toward the 120 s test-time budget (Execution rules)
    - Runner with `--url http://127.0.0.1:<port>`, `--examples 20`, `SEED = 20261204` and a `tmp_path` root; assert the Req 8.2 table: `oldest_first` fails PL2 and PL6; `one_indexed_months` fails PL3 and PL6 (PL1 unconstrained); `fixed6_prices` fails only PL4; `unknown_200` only PL5; `dropped_row` only PL3; `wrong_header` only PL1; every other Property ends `pass` (PL1–PL6) or `gap` (PL7, PL8); each failing run exits 1 with a counterexample in the record
    - _Requirements: 8.1, 8.2, 8.6, 8.7_

- [ ] 8. Run the committed revenant end to end and commit its Pulse_Record
  - [ ] 8.1 Write `tests/pulse/test_committed.py`
    - Skipped when `crypt/yahoo-finance-ichart/server.py` is absent; Local_Target from a `tmp_path` copy of the inputs, `SEED = 20261204`, `--examples 20`; the Pulse run happens once in a module-scoped fixture (one Local_Target / server for the module, started and stopped by the runner) and every assertion reads its outcome; assert PL1–PL6 `pass`, PL7 and PL8 `gap`, overall `alive`, exit 0, PL6 `replay.text == "replayed 7 of 160"`, and no `__pycache__/` added to the copy
    - _Requirements: 2.1, 2.7, 5.5, 8.3_
  - [ ] 8.2 Add the cross-process determinism test to `tests/pulse/test_determinism.py`
    - One `none` mutant with `MUTANT_LOG`; two subprocesses `python -B -c "from revenant.cli import main; main()" pulse yahoo-finance-ichart --url http://127.0.0.1:<p> --seed 20261204 --examples 20`, each with cwd = its own `tmp_path` copy of the inputs and a fresh `.hypothesis` temp dir, and the log truncated between runs
    - Assert the two logs are byte-equal and both `pulse.json` files are equal after deleting `started_at`, `ended_at`, `elapsed_ms` and Beat `ms`; a third run with another seed gives a different log (design D1)
    - _Requirements: 7.1, 7.2_
  - [ ] 8.3 Write the live test in `tests/pulse/test_live.py`
    - `@pytest.mark.live`, skipped when `REVENANT_URL` is unset: the runner with `--url $REVENANT_URL` on a `tmp_path` root ends `alive` with exit 0
    - _Requirements: 2.2, 8.7_
  - [ ] 8.4 Run Pulse by hand and commit the Pulse_Record
    - Run `.venv\Scripts\revenant pulse yahoo-finance-ichart` from the repo root; confirm exit 0, one line per Property (PL1–PL6 `pass`, PL7 and PL8 `gap`) and `crypt/yahoo-finance-ichart/pulse.json` with overall `alive`; paste the console output into the task report
    - `git status --porcelain` shows no other new or changed file from the run (Req 1.6); `git grep -i -c "<home dir name>" -- crypt/yahoo-finance-ichart/pulse.json` returns nothing
    - Commit `crypt/yahoo-finance-ichart/pulse.json` with the task's test files, staged by name
    - If the run is not `alive`, report the exit code and every counterexample, do not commit the record and do not edit `server.py`; retry at most once, then STOP and report
    - _Requirements: 1.4, 1.6, 7.3, 7.5, 7.6, 8.3_

- [ ] 9. Final checkpoint: lint and the full default suite
  - Run `.venv\Scripts\ruff check .` and `.venv\Scripts\python -m pytest`; all non-live tests pass and none is skipped for a reason other than a missing built `server.py`.
  - Run `.venv\Scripts\python -m pytest tests/pulse --durations=10` and report the total time and the 10 slowest tests; if the total exceeds 120 s, STOP and report instead of committing or tuning further.
  - Confirm `git status` shows no uncommitted change under `crypt/`, `evidence/`, `victims/` or `.kiro/steering/`. Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks run in order; each ends with ruff, the default pytest suite and one `pulse: task N - <title>` commit of only the files it touched, staged by name.
- Property tests P1 to P12 are required sub-tasks placed next to their components (tasks 1 to 6); none are marked optional, as in the Reanimate plan.
- Pulse never imports `crypt/<slug>/server.py`; only the test fixture `mutant.py` does, under `sys.dont_write_bytecode`.
- Only task 8.4 writes the committed `crypt/yahoo-finance-ichart/pulse.json`; every test uses a `tmp_path` root.
- The design's steering change proposal (`structure.md` line 18: "pulse tests" → "pulse.json") is not a task; steering is edited separately.
- Design Open item 2: if a Hypothesis upgrade removes `set_hypothesis_home_dir`, task 5.6 falls back to setting `HYPOTHESIS_STORAGE_DIRECTORY` before the first Hypothesis storage access, and the 5.7 import test reports it.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2", "1.3", "2.1"] },
    { "id": 2, "tasks": ["1.4", "2.2", "3.1", "4.1", "5.1", "5.3"] },
    { "id": 3, "tasks": ["1.5", "2.3", "3.2", "4.2", "5.2", "5.4"] },
    { "id": 4, "tasks": ["1.6", "3.3", "4.3", "5.5", "5.6"] },
    { "id": 5, "tasks": ["3.4", "5.7"] },
    { "id": 6, "tasks": ["6.1"] },
    { "id": 7, "tasks": ["6.2", "6.3", "6.4", "7.1"] },
    { "id": 8, "tasks": ["7.2"] },
    { "id": 9, "tasks": ["8.1", "8.2", "8.3"] },
    { "id": 10, "tasks": ["8.4"] }
  ]
}
```
