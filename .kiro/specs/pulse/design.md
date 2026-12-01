# Design Document: Pulse

## Overview

`revenant pulse <slug> [--url URL] [--examples N] [--seed S]` runs the preflight of Req 1.2, builds the Oracle,
starts a Local_Target with Reanimate's `serve` (or uses the Remote_Target named by `--url`), sends the
Demo_Request once, runs PL1 to PL8 over black-box HTTP with httpx, and writes `crypt/<slug>/pulse.json`
atomically. Pulse never imports `crypt/<slug>/server.py`; every expected answer comes from the Contract, the
Tombstone, the Donor_Index and Donor_Files, the Error_Page and the Evidence_Index (Req 3.1). PL1–PL5, PL7 and
PL8 are Hypothesis properties run as a library; PL6 is a plain loop over the Replay_Captures. New optional
dependency: `pulse = ["hypothesis"]` (Req 1.7).

Reused, not reimplemented: `free_port`, `serve`, `wait_ready`, `stop`, `base_url`, `donor_header` from
`revenant.reanimate.check`; `ReanimateError`; `Redactor.from_env()`; `DonorIndex`, `DonorEntry` from
`revenant.reanimate.record`; `load_tombstone`, `TombstoneError`, `Index`, `IndexEntry` from `revenant.exhume.models`;
`atomic_write` from `revenant.exhume.store` (it writes a temp file beside any target path, so it works in
`crypt/<slug>/`; this also closes Haunt Open item 2); `load_contract`, `Contract` from `revenant.autopsy.contract`;
`parse_body`, `yahoo_number` from `revenant.autopsy.body` (tests only use `yahoo_number`).

Facts checked against the repository on 2026-11-29 (they drive the examples below):

| Fact | Value |
|---|---|
| Hypothesis installed | 6.170.17; httpx 0.28.1; Pydantic 2.14.4; FastAPI 0.165.0 |
| Contract | `endpoints[0].path = /table.csv`; `content_types = [text/csv]`; `months.indexing = 0-indexed`; `g` enum `d, m, v, w`; `errors[404].media_types = [text/html]`; `date_formats`: `%Y-%m-%d` (2007–2017), `%d-%b-%y` (2005–2007) |
| Newest_Daily_Header | `Date,Open,High,Low,Close,Volume,Adj Close` (2007–2016); Older: `...,Adj. Close*` (2005–2007) |
| Number_Hypothesis | `yahoo` alone fits every `d` + Newest_Daily_Header entry (2007–2016); `fixed2` fails 2015, 2016 |
| Zero Volume | `volume_zero_000` sums to 10,244, `volume_zero_other` to 0, so `000` is required |
| Donor_Index | `AAPL`, `MSFT`, `YHOO`, `^GSPC` (file `%5EGSPC.csv`) |
| PL6 on today's evidence | 7 Replay_Captures of 160, 1 `self`, exclusion counts exactly as Req 5.5 (re-derived with a throwaway script) |
| Replay shapes | 2 MSFT captures carry `a` (one start-only `a=02&b=13&c=2001`, one full range), 5 YHOO captures are `s`-only or `s`+`g=d`; so `one_indexed_months` changes 2 replays and fails PL6 (Req 8.2) |
| httpx 0.28.1 | `httpx.URL("http://h/table.csv?s=^GSPC&x=%5e").raw_path` keeps `^` and `%5e` unchanged, so "raw" and "percent-encoded" symbols reach the Target as written |

## Decisions

### D1: Hypothesis as a library, and how determinism is achieved (resolves Open item 1)

Every Hypothesis property is built at run time by `engine.run_property` and called directly, outside pytest:

```python
def run_property(prop_id: str, strategy: SearchStrategy[Query], body: Callable[[Query], None],
                 cfg: RunConfig) -> EngineOutcome:
    calls = 0
    def test(query: Query) -> None:
        nonlocal calls
        calls += 1
        body(query)                       # raises PropertyFailure on a failed example

    wrapped = seed(cfg.seed)(settings(PULSE_SETTINGS, max_examples=cfg.examples)(given(strategy)(test)))
    try:
        wrapped()
    except PropertyFailure as failure:    # raised again by Hypothesis' final replay of the shrunk example
        return EngineOutcome(failure=failure, calls=calls)
    except BaseExceptionGroup as group:   # FlakyFailure: the replay did not fail the same way
        return EngineOutcome(failure=first_property_failure(group, flaky=True), calls=calls)
    return EngineOutcome(failure=None, calls=calls)
```

```python
PULSE_SETTINGS = settings(
    settings.get_profile("default"),      # never inherit a loaded profile (Hypothesis auto-loads "ci" on CI)
    database=None, deadline=None, derandomize=False,
    phases=(Phase.generate, Phase.shrink),
    report_multiple_bugs=False,
    suppress_health_check=list(HealthCheck),
    verbosity=Verbosity.quiet,
)
```

What the Hypothesis docs promise: `@seed(s)` makes Hypothesis "produce the same test cases" for a fixed seed,
"assuming that there are no other sources of nondeterminism, such as timing, hash randomization, or external
state", and a seed overrides `derandomize` ([API reference, `hypothesis.seed`](https://hypothesis.readthedocs.io/en/latest/reference/api.html)).
`database=None` removes stored examples as a source. Reading the installed 6.170.17 source found four more
sources; the design removes or pins each:

| Source of nondeterminism | Where (6.170.17) | Design response |
|---|---|---|
| Failing run keeps generating for up to 10 s after the first bug | `engine.py` `should_generate_more`: stops at once only when `report_multiple_bugs` is False | `report_multiple_bugs=False` |
| Explain phase re-runs the failing example with extra variations | `core.py`, `Phase.explain` | `phases` holds only `generate` and `shrink` (`explicit`, `reuse`, `target` unused) |
| Health checks that fire on draw time | `engine.py` draw-time check | `suppress_health_check=list(HealthCheck)`; `deadline=None` |
| Local constant pool: each integer or string draw has a 5% chance to pick a constant collected by AST from every *local* module in `sys.modules` (tests excluded), cached under `.hypothesis/constants/` in the cwd | `internal/conjecture/providers.py` `_maybe_draw_constant`, `internal/constants_ast.py` | Pinned, not removed (no setting disables it): the same entry point imports the same modules, so the pool is equal across runs. Its cache is redirected to a temp dir (D2) |

Shrinking itself is deterministic given equal responses; its only time limit is 300 s total
(`MAX_SHRINKING_SECONDS`), which a 127.0.0.1 target never approaches. Pulse code never iterates a `set` or a
`dict` built from unordered data: donor symbols, `g` values and Evidence_Index keys are `sorted`, so
`PYTHONHASHSEED` cannot change a draw. Every property uses the same seed `S`; their strategies differ, so their
sequences differ.

Consequence, stated in the Pulse_Record docs: Req 7.2 holds for the same entry point (`revenant pulse`) and the
same Revenant source and Hypothesis version. Editing a local module can change the constant pool and so the
sequence; that is outside Req 7.2's "same Contract, Donor_Index and Evidence_Index" premise and is accepted.

**How the design verifies it (Property 11 and `test_determinism.py`):**
1. In-process: `runner.pulse()` twice in one pytest process against an in-memory Target (`httpx.MockTransport`
   over a reference responder), with a `PulseDeps.on_send` hook recording every `(property, path_query)`; the two
   lists, the Statuses and the records minus `started_at`, `ended_at`, `elapsed_ms` and Beat `ms` are equal.
   Run for a passing responder and for a `dropped_row` responder, so generation *and* shrinking are covered.
2. Cross-process, the case Open item 1 is about: two subprocesses `python -B -c "from revenant.cli import main;
   main()" pulse yahoo-finance-ichart --url http://127.0.0.1:<p> --seed 20261204 --examples 20`, cwd = a
   `tmp_path` copy of the inputs, against one Mutant_Server with defect `none` that appends every request target
   to the file named by `MUTANT_LOG`. The two logs are byte-equal, and so are both `pulse.json` files after
   deleting the time fields. Each subprocess also gets a fresh `.hypothesis` temp dir, so no constants cache is
   shared between them.
3. A third subprocess with a different seed must produce a different log (guards against a seed that is ignored).

### D2: Hypothesis writes nothing in the repository

Hypothesis 6.170 writes constant-cache files into `<cwd>/.hypothesis/constants/` even with `database=None` (the
repository already holds 115 such files from pytest runs; `.hypothesis/` is gitignored). Req 1.6 allows Pulse to
create only the Pulse_Record, so `engine.isolated_storage()` is a context manager around all property runs:
`tempfile.TemporaryDirectory(prefix="revenant-pulse-hyp-", ignore_cleanup_errors=True)`, then
`hypothesis.configuration.set_hypothesis_home_dir(tmp)`, and `set_hypothesis_home_dir(None)` on exit (which
restores the lazy default: `HYPOTHESIS_STORAGE_DIRECTORY` or `<cwd>/.hypothesis`). `set_hypothesis_home_dir`
is not in the documented API; `test_engine.py` pins it with an import test, and the fallback is setting
`HYPOTHESIS_STORAGE_DIRECTORY` before the first `storage_directory()` call (works for the CLI process, which
imports Hypothesis lazily).

### D3: Explicit examples run outside Hypothesis

The PL3 month-12 example (Req 4.4), the PL5 `s` absent / `s` empty examples (Req 4.6), one request per non-`d`
`g` value for PL7 (Req 6.1) and one all-lowercase request per Donor_Symbol for PL8 run *after* the Hypothesis run
of their Property, as plain calls of the same judge. Hypothesis' `@example` would run them first and, on a
failure, stop before generation, losing the shrunk counterexample that Req 4.7 prefers. `examples_run` = the
number of times Hypothesis called the test function (generation, shrinking and the final replay) plus the explicit
examples sent. When the strategy's space is exhausted, Hypothesis may call fewer than `--examples` times; the count
records what ran.

### D4: Counterexample capture

Each judge returns `Failure(request, expected, observed) | None`; the property body raises
`PropertyFailure(failure)` (an `AssertionError` subclass) for a non-None result. With `report_multiple_bugs=False`
Hypothesis shrinks the first failing example and re-runs the minimal one at the end; that replay raises the same
exception type, which `run_property` catches, so `failure` is the shrunk counterexample. The replay sends one more
request, recorded like any other. A `FlakyFailure` (the replay passed or failed differently, possible only with a
nondeterministic Target) is recorded as `fail` with `observed` prefixed `flaky: `. Any other exception (a Pulse
bug) propagates: the runner stops the Local_Target, prints `error: pulse: internal: <exc>` and exits 1 with no
Pulse_Record (the earlier one stays).

### D5: Requests and timeouts

`target.HttpTarget` owns one `httpx.Client(trust_env=False, follow_redirects=False, timeout=httpx.Timeout(10.0))`;
`trust_env=False` keeps a Haunt `HTTP_PROXY` in the operator's shell from routing Pulse through mitmproxy.
`get(path_query, prop_id)` streams the response and checks a 10 s wall-clock deadline between chunks, because
httpx's timeout is per operation, not per response (Req 2.6: "no response within 10 seconds"). It returns
`Observed(status, headers: list[tuple[str, str]], body: bytes)` or `None`, and appends a Beat while fewer than 300
exist (Req 7.4). The URL is `base + endpoint_path + "?" + query` built as a string, where `base` is `RemoteSpec.base()` (scheme,
host, port and path prefix) or `http://127.0.0.1:<port>` for a Local_Target; httpx 0.28 sends it unchanged.

## Architecture

```mermaid
flowchart LR
  CLI[cli.py pulse] -->|lazy import| R[runner.py]
  R --> PF[preflight.py]
  PF --> O[oracle.py + patterns.py]
  R --> T[target.py]
  T -->|free_port/serve/wait_ready/stop| S[(uvicorn crypt/slug/server.py)]
  T -->|--url| RT[(Remote_Target)]
  R --> E[engine.py Hypothesis harness]
  E --> P[properties.py PL1-PL5, PL7, PL8]
  P --> ST[strategies.py] & J[judges.py]
  R --> RP[replay.py PL6]
  R --> REC[record.py pulse.json]
```

Order (Req 1.2, 2.1–2.5): argument validation by Typer (1.8) → preflight, collecting every failure, no process,
socket or file (1.2, 1.3, 3.3–3.5) → Oracle → Target start (`wait_ready`, 30 s) or Remote URL → Demo_Request once
(2.3) → donor-header check for a Remote_Target (2.4) → PL1 … PL8 in order inside `isolated_storage()` →
`finally`: `stop` the Local_Target (2.7) → build, redact and atomically write the Pulse_Record (7.3) → print one
line per Property (1.4, 1.5). A Flatline skips the properties and still writes the record (2.5); Ctrl+C and exit 2
write nothing (1.3, 2.4, 2.8).

## Components and Interfaces

Modules in `revenant/pulse/` (< ~150 LOC each). `PulseError(stage, message, code)` in `errors.py` is the one
failure type. Only `strategies.py`, `engine.py` and `properties.py` import `hypothesis`; the runner imports
`properties` lazily after preflight, and `revenant/cli.py` imports the runner inside the command (Req 1.7).

- **patterns.py** (pure, no hypothesis):
  `YAHOO_NUMBER_RE = re.compile(r"^(?:0|[1-9][0-9]*)\.[0-9]{2}(?:[0-9]{0,3}[1-9])?$")` with a comment citing F23 and the
  Autopsy glossary (Yahoo_Number: 6 decimals, trailing zeros stripped, at least 2 kept);
  `VOLUME_RE = re.compile(r"^(?:000|[1-9][0-9]*)$")` (F24); `NUMBER_PATTERNS: dict[str, re.Pattern[str]] =
  {"yahoo": YAHOO_NUMBER_RE}`, so the Contract's hypothesis name selects the pattern (Req 3.4);
  `media_type(content_type: str | None) -> str` (glossary Media_Type).
- **errors.py**: `PulseError(stage, message, code)`; `PropertyFailure(failure: Failure)`.
- **preflight.py** (no hypothesis): `preflight(slug, url, root) -> Inputs` runs every check of Req 1.2 and raises
  `PulseError("preflight", "\n".join(problems), 2)` naming each path or value. `Inputs` holds the Tombstone,
  Contract, `DonorIndex`, donor bytes by symbol, Error_Page bytes, Evidence_Index (`Index`) and evidence root,
  `RemoteSpec | None`. Hashes are SHA-256 of the file bytes. `hypothesis` is checked with
  `importlib.util.find_spec("hypothesis")` and the message names `pip install -e ".[pulse]"`.
  `parse_url(text) -> RemoteSpec | None`: `urlsplit`; scheme `http`/`https`, a host, no query, no fragment;
  `RemoteSpec(scheme, host, port, path)` with the default port filled; `path` is the URL path with trailing
  slashes removed, `""` for the root (`https://demo.example.org/revenant/` gives `/revenant`); `display()` =
  `scheme://host:port` with no path (the Pulse_Record `target`, Req 7.3); `base()` = `display() + path`.
  A query or fragment, including an empty `?` or `#`, is still rejected.
  `build_oracle` runs inside preflight, so Contract problems (Req 3.3–3.5) are listed with the others.
- **oracle.py** (pure, no hypothesis, no server code):
  - `build_oracle(contract, tombstone, donor_index, donor_bytes, error_page) -> Oracle`, raising
    `OracleProblems(list[str])`. Fields: `endpoint_path`, `ok_media: frozenset[str]`, `error_media`,
    `header: str` (Newest_Daily_Header), `row_date_format`, `month_offset` (1 for `0-indexed`, 0 for `1-indexed`),
    `number_re`, `g_values: tuple[str, ...]` (sorted, `d` removed), `interval_headers: dict[str, str]` (newest
    variant per interval, same tie rule), `donors: dict[str, Donor]`, `error_page: bytes`, `demo: Query`.
  - `select_number_hypothesis(numbers, header) -> str` and `zero_volume_rule(numbers, header) -> bool` (pure,
    raise `OracleProblems`), exactly Req 3.4 and 3.5.
  - `Donor(entry: DonorEntry, header_value: str, lines: tuple[bytes, ...], dates: tuple[date, ...])`: lines are
    the Data_Rows of the Donor_File split on `b"\n"` (header and empty tail dropped), in file order (newest first);
    `oldest`, `newest`.
  - `resolved_range(donor, query, month_offset) -> tuple[date, date]` (glossary Resolved_Range).
  - `expected_rows(donor, rng) -> list[bytes]`: the lines with Row_Date in `[start, end]`, file order (Req 3.6).
  - `donor_for(oracle, s_decoded: str | None) -> Donor | None`: exact Donor_Symbol match after percent-decoding.
  - `is_lowercase_variant(oracle, s) -> bool`: `s != sym and s.lower() == sym.lower()` for some Donor_Symbol.
  - `demo_query(tombstone, oracle) -> Query`: Req glossary Demo_Request (first `donor_required`, `donor_cover`).
- **query.py** (pure): `Query(pairs: tuple[tuple[str, str], ...])`; `Query.encode() -> str` joins `name=value`
  with `&` exactly as stored (values are already in their wire spelling), `Query.get(name) -> str | None` decodes
  with `urllib.parse.unquote`; `path_query(oracle, q) -> str` = `endpoint_path + "?" + q.encode()`.
- **strategies.py** (hypothesis): built from the Oracle only.
  - `date_triple(d, offset, mode)`: `a = str(d.month - offset)` (optionally zero-padded to 2 digits, as in the
    archived `a=02`), `b = str(d.day)`, `c = str(d.year)`; `mode` in `value | empty | absent` per parameter, so
    `b` and `e` always exist in their month (Req 3.7).
  - `dates_near(donor)`: `one_of(sampled_from(donor.dates), dates(donor.oldest - 400 d, donor.newest + 400 d))`.
  - `daily_requests(oracle)`: symbol from `sampled_from(sorted(donors))`, spelled raw or `quote(sym, safe="")`;
    start and end triples independently `full` (weight 6), one parameter `empty` (1), one `absent` (1), all three
    `absent` (1); `g` in `d`, empty, absent; `ignore=.csv` present or absent. Starts after ends, weekend-only spans
    and spans outside the donor arise naturally and exercise the PL1 404 branch.
  - `nonempty_requests(oracle, g_values)`: picks a donor date `d0`, start `d0 - k`, end `d0 + j` (`k, j` in
    0..60 days), so the Resolved_Range always holds `d0` (PL7, PL8).
  - `unknown_symbols(oracle)`: `text(characters(codec="utf-8"), min_size=1, max_size=16).filter(not_known)` where
    `not_known(x)` rejects `x` and `unquote(x)` that equal a Donor_Symbol or a Lowercase_Variant (Req 4.6);
    sent as `quote(x, safe="")`.
  - `case_variants(oracle)`: per letter of a Donor_Symbol a `booleans()` mask, `filter(lambda v: v != sym)`.
- **judges.py** (pure): one function per Property returning `Failure | None`, given the Oracle, the `Query`, the
  `Donor` and `Observed | None` (`None` → `Failure(observed="no response")`, Req 2.6):
  `judge_shape` (PL1, both branches), `judge_order` (PL2), `judge_range` (PL3), `judge_month12` (Req 4.4),
  `judge_numbers` (PL4), `judge_unknown` (PL5), `classify_interval(...) -> Literal["gap", "ok200"] | Failure`
  (PL7), `classify_case(...) -> Literal["gap", "ok200"] | Failure` (PL8), and
  `aggregate(classes) -> Literal["pass", "gap"] | Failure` (Req 6.2–6.4, 6.6–6.8: all `gap` → gap, all `ok200` →
  pass, a mix → `Failure` naming the first request of each class). PL2–PL4 skip (return None) on a non-200.
  `Failure.request` = path and query; `expected` and `observed` are short human strings, cut to 1000 characters
  in the record.
- **engine.py** (hypothesis): `PULSE_SETTINGS`, `run_property` and `isolated_storage` (D1, D2, D4).
- **properties.py** (hypothesis): `SPECS: tuple[PropertySpec, ...]`, one per PL1–PL8 with `id`, `title`, `cites`
  (Req 7.3) and a `run(ctx) -> PropertyResult`. `ctx` holds Oracle, Target, `RunConfig(seed, examples)`, clock.
  PL7 and PL8 collect each example's class in a list, raise `PropertyFailure` only for a per-response failure, and
  call `aggregate` after the Hypothesis run and the explicit examples.
- **replay.py** (pure classification; sending through the Target):
  - `replay_query(original) -> str`: `urlsplit(original).query` with `&amp;` then `&amp` replaced by `&` (F15).
    Exhume's `parse_query` is not reused because it runs `html.unescape`, which also rewrites other entities.
  - `classify(oracle, index: Index, evidence_root: Path) -> Classification(replay_keys, self_keys,
    reasons: dict[str, int])`, sorted keys, first matching reason in the order of Req 5.1. Archived bodies are
    read from `evidence_root / entry.path` and split with Autopsy's `parse_body` (Comment_Lines excluded, F16).
  - `judge_replay(archived_dates, observed) -> Failure | None` (Req 5.2, 5.3: served dates `<=` the archived newest
    must equal the archived dates position by position; the first difference or `missing` is reported).
  - `run_pl6(ctx, classification) -> PropertyResult`: `gap` with no request when fewer than 5 replays (5.4);
    otherwise sends every replay once in key order, `--examples` ignored (5.2). Text `replayed N of T` (5.5).
- **target.py**: `HttpTarget` (D5); `start_local(slug_dir, root, limits) -> LocalTarget(proc, port)` calls
  `free_port`, `serve`, `wait_ready` and converts `ReanimateError` to `Flatline(reason)`; `LocalTarget.stop()`
  calls `check.stop` (10 s, then kill). No second launcher exists (Req 2.1). `serve` already passes `-B`, so the
  Local_Target writes no `__pycache__/` into `crypt/<slug>/`.
- **record.py**: models below; `write_record(path, record, redactor)`: `model_dump_json(indent=2)` → Redactor →
  `PulseRecord.model_validate_json` (proves redaction kept valid JSON) → `atomic_write` (Req 7.3, 7.5).
  `overall_of(statuses, flatline)` and `exit_code_of(...)` are pure.
- **runner.py**: `pulse(slug, url, examples, seed, deps: PulseDeps) -> PulseOutcome(code, lines)`. `PulseDeps`:
  `root: Path` (default cwd; tests pass a `tmp_path` copy so the committed `pulse.json` is never touched),
  `transport: httpx.BaseTransport | None` (tests), `limits: Limits` (Reanimate's dataclass, short in tests),
  `redactor`, `clock`, `on_send: Callable[[str, str], None] | None` (determinism tests), `draw_seed`
  (`secrets.randbelow(2**32)` by default, Req 7.1). Ctrl+C: `KeyboardInterrupt` → `stop` → exit 1, no record (2.8).
- **cli.py** (in `revenant/cli.py`, additive beside Haunt's `haunt`): `pulse(slug: str, url: str | None = None,
  examples: Annotated[int, typer.Option(min=1)] = 100, seed: Annotated[int | None, typer.Option(min=0)] = None)`.
  The body imports `revenant.pulse.runner` and redacts every line (Req 1.6). Typer's own errors (missing slug,
  `--examples 0`, `--seed -1`, an unknown option) exit 2 and name the argument (Req 1.8).
- **pyproject.toml** (additive, after Haunt's `haunt` extra): `pulse = ["hypothesis"]`; `dev` keeps `hypothesis`.

### Property table (titles and citations go into the record verbatim)

| Id | Title | Engine | Cites |
|---|---|---|---|
| PL1 | Shape | Hypothesis, `daily_requests` | Gen 4.1, 4.2, 6.1, 7.1; Reanimate 5.1, 5.4, 5.6 |
| PL2 | Order | Hypothesis, `daily_requests` | Gen 4.7 |
| PL3 | Range and completeness | Hypothesis, `daily_requests` + month-12 example | Gen 2.1–2.6, 3.1, 3.2, 5.1, 5.2; F21; Reanimate 5.3 |
| PL4 | Numbers and rows | Hypothesis, `daily_requests` | Gen 4.2; F23, F24; Reanimate 5.1 |
| PL5 | Unknown symbol | Hypothesis, `unknown_symbols` + `s` absent, `s` empty | Gen 6.1, 7.1; Reanimate 5.4, 5.6 |
| PL6 | Archive replay | loop over Replay_Captures | Gen 1.1–1.3, 3.1, 4.7, 5.2; F15, F16 |
| PL7 | Intervals | Hypothesis, `nonempty_requests` with `g` in `m, v, w` + one per `g` | Gen 2.7, 4.3, 4.5, 4.6; Reanimate 5.5 |
| PL8 | Symbol case | Hypothesis, `case_variants` + one all-lowercase per symbol | Gen 2.11 |

## Mutant_Servers (Req 8.1, 8.2)

`tests/pulse/fixtures/mutant.py` is one ASGI app wrapping the committed revenant, so "otherwise identical" holds
by construction: `load_revenant()` imports `crypt/yahoo-finance-ichart/server.py` with `importlib` under
`sys.dont_write_bytecode = True` (the server reads its donor files and Error_Page relative to its own `__file__`).
Importing server code is allowed in tests; the Pulse_Runner itself never does. `MUTANT_DEFECT` (env) picks one
transform; `MUTANT_LOG` (env, optional) appends each raw request target to a file.

| Defect | Transform (applied only where it changes something) |
|---|---|
| `none` | pass-through (determinism and Remote_Target tests only; not a Mutant_Server of Req 8.1) |
| `oldest_first` | 200 `text/csv`: reverse the Data_Rows |
| `one_indexed_months` | request: rewrite present, `int()`-able `a` and `d` to `int(v) - 1` before the inner app (a 1-indexed reading); the inner app rolls `-1` to December of the year before |
| `fixed6_prices` | 200: Open, High, Low, Close, Adj Close rewritten as `f"{Decimal(v):.6f}"` (`61.18` → `61.180000`) |
| `unknown_200` | request whose decoded `s` is absent, empty, or neither a Donor_Symbol nor a Lowercase_Variant: answer 200 `text/csv` with the Header_Line only, same `X-Revenant-Donor: none` |
| `dropped_row` | 200 for AAPL: drop the line starting `2015-12-01,`. Every accepted answer to the PL3 month-12 example (Req 4.4) contains this date, so PL3 catches it under any seed |
| `wrong_header` | 200: replace the first line with `Date,Open,High,Low,Close,Volume,Adj. Close*` |

The middleware buffers the inner response, transforms the body, and recomputes `Content-Length`; every other
header (including the single `X-Revenant-Donor`) is copied in order. Tests start one mutant per defect with
`check.serve`-style `sys.executable -B -m uvicorn tests.pulse.fixtures.mutant:app --host 127.0.0.1 --port
<free_port>` (module-scoped fixture, cwd = repo root, env with `MUTANT_DEFECT`) and run the runner with
`--url http://127.0.0.1:<port>`, `--examples 20` and the fixed `SEED = 20261204` written in the test. A mutant
is a Remote_Target, so the Demo_Request donor check runs too (it passes: transforms keep the header).

Why each mutant fails only its Properties (checked against the judges and today's evidence):
`oldest_first` breaks PL2 and the replay order of PL6, but not set-based PL3 or per-row PL4; `one_indexed_months`
moves ranges by a month, so PL3 and the 2 MSFT replays with `a` fail, while 404 paths (PL5, PL7, PL8) are
untouched; `fixed6_prices` fails the Yahoo_Number_Pattern and byte equality (PL4) only, since PL6 compares dates;
`unknown_200` touches only non-donor symbols, and PL8 sends Lowercase_Variants, which still get 404;
`dropped_row` drops an AAPL row and AAPL has no Replay_Capture; `wrong_header` changes only the first line, which
PL1 alone checks (PL6 checks dates; PL7 responses are 404s).

## Data Models

```python
# record.py: Pydantic v2, every model ConfigDict(extra="forbid", frozen=True)
Status = Literal["pass", "fail", "gap", "not_run"]
class Counterexample: request: str; expected: str; observed: str          # each <= 1000 chars (validator)
class ReplaySummary:  text: str                                            # "replayed 7 of 160"
                      replay_keys: list[str]; self_keys: list[str]         # Evidence_Index keys, ascending
                      reasons: dict[str, int]                              # error, older_era, interval_<g>, ...
class PropertyResult: id: str; title: str; cites: list[str]; status: Status
                      examples_run: int                                     # 0 for not_run
                      elapsed_ms: int
                      counterexample: Counterexample | None = Field(None, exclude_if=lambda v: v is None)
                      replay: ReplaySummary | None = Field(None, exclude_if=lambda v: v is None)   # PL6 only
                      # model_validator: counterexample is set exactly when status == "fail"
class Beat:           property: str; status_code: int | None; ms: int
class PulseRecord:    slug: str; target: str                              # "local" or "http://127.0.0.1:8000"
                      seed: int; examples: int
                      started_at: str; ended_at: str                       # ISO 8601 UTC with "Z"
                      overall: Literal["alive", "failing", "flatline"]
                      failed: list[str]; gaps: list[str]                   # Property ids, PL order
                      properties: list[PropertyResult]                     # exactly PL1..PL8, in order
                      beats: list[Beat]                                    # <= 300, send order, no Demo_Request
                      # model_validator: overall, failed and gaps agree with properties

# in-memory only (frozen dataclasses)
class Observed:  status: int; headers: list[tuple[str, str]]; body: bytes   # media_type() via patterns.media_type
class Failure:   request: str; expected: str; observed: str
class EngineOutcome: failure: Failure | None; calls: int
class RunConfig: seed: int; examples: int
```

`exclude_if` (Pydantic ≥ 2.11) drops `counterexample` and `replay` from the JSON when absent, so "only for Status
`fail`" (Req 7.3) holds literally. `replay` is an extra key on the PL6 entry, the record's home for the Req 5.5
detail. Run-to-run differing fields are exactly `started_at`, `ended_at`, every `elapsed_ms` and every Beat `ms`
(Req 7.2).

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

PL1–PL8 are the properties Pulse checks on a revenant. The properties below are about Pulse itself: they prove
the tester is right, so that a green pulse is evidence (Req 8). They are numbered 1–12 and called P1–P12 elsewhere
in this spec. Reflection merged the 4.1–4.6 judge criteria into one mutation property (P5), 6.2–6.4 and 6.6–6.8
into one aggregation property (P8), 3.2–3.5 into one derivation property (P4), and 1.4, 1.5, 7.3–7.5 into one
record property (P10).

### Property 1: Resolved_Range and expected rows match a naive reference

For any fixture donor (random newest-first trading dates, Yahoo_Number values, `000` volumes), any Month_Offset
(0 or 1) and any query whose `a`–`f` are each a valid value, empty or absent, `resolved_range` equals the glossary
definition computed by a naive reference (earliest/latest donor date when any part is missing) and
`expected_rows` equals the donor lines whose Row_Date lies in that range, byte for byte, in file order; a start
after the end gives no rows.

**Validates: Requirements 3.6, 8.4**

### Property 2: Generated requests are valid and stay in their class

For any example drawn from `daily_requests`, `nonempty_requests`, `unknown_symbols` or `case_variants` on the
committed Oracle and on fixture Oracles, every present `a` and `d` plus the Month_Offset lies in 1..12 and every
present `b`, `e` is a real day of its month and year; every `nonempty_requests` example has a Resolved_Range
holding at least one Donor_Date; no `unknown_symbols` value, raw or percent-decoded, equals a Donor_Symbol or a
Lowercase_Variant; and every `case_variants` value differs from its Donor_Symbol and equals it after `lower()`.

**Validates: Requirements 3.7, 4.6, 6.1, 6.5**

### Property 3: The number patterns accept exactly the Yahoo spellings

For any non-negative `Decimal` with at most 6 decimal places, `YAHOO_NUMBER_RE` matches `yahoo_number(v)` and,
for any string `x` that `YAHOO_NUMBER_RE` matches, `yahoo_number(Decimal(x)) == x` (round trip); for any
non-negative integer `n`, `VOLUME_RE` matches `str(n)` exactly when `n > 0` and matches `000`, and rejects any
spelling with a leading zero other than `000`.

**Validates: Requirements 4.5, 8.4**

### Property 4: Oracle derivation reads only the listed Contract fields

For any Contract variant (random `numbers[]` support tables, Header_Variant year ranges with ties, `date_formats[]`
with or without a tie at the greatest `last_year`, empty or present `content_types[]` and 404 media types),
`build_oracle` either returns the Newest_Daily_Header, row-date format, media types, Number_Hypothesis and zero-Volume
rule that Req 3.3–3.5 define, or raises `OracleProblems` naming exactly the missing or conflicting fields; and
changing any Contract field not listed in Req 3.2 leaves the Oracle equal.

**Validates: Requirements 3.2, 3.3, 3.4, 3.5**

### Property 5: Each judge catches its defect and only its defect

For any fixture donor and any request from `daily_requests` (or `unknown_symbols` for PL5), the reference response
built from the Oracle passes every judge; `Observed = None` fails every judge with `no response`; and applying one
defect transform from the Mutant_Server table to the reference response (when the transform changes it) fails the
judges of the Properties that Req 8.2 lists for that defect and passes the judges it lists as not failing.

**Validates: Requirements 2.6, 4.1, 4.2, 4.3, 4.5, 4.6, 8.2**

### Property 6: Replay classification takes the first matching reason

For any generated Evidence_Index (entries of every kind, both header eras, any `g` with `&amp`/`&amp;`
artifacts, donor and non-donor `s`, bodies inside and outside donor coverage, Self_Captures), `classify` assigns
each entry the first reason of Req 5.1 that holds, the Replay_Captures are exactly the unclassified entries in
ascending key order, and the reason counts plus the replay count equal the entry count.

**Validates: Requirements 5.1, 5.6**

### Property 7: Replay comparison follows the one rule

For any archived newest-first date list and any served response (status, served date list), `judge_replay` passes
exactly when the status is 200 and the served dates no later than the archived newest date equal the archived
dates in order; otherwise it reports the first position-wise difference (archived value `expected`, served value or
`missing` `observed`), or the observed status, or `no response`.

**Validates: Requirements 5.2, 5.3**

### Property 8: Gap aggregation

For any non-empty sequence of PL7 or PL8 response classes (`gap`, `ok200`, or a per-response failure),
`aggregate` returns `gap` exactly when every class is `gap`, `pass` exactly when every class is `ok200`, and a
failure otherwise, naming the first per-response failure or, for a mix, the first request of each class.

**Validates: Requirements 6.2, 6.3, 6.4, 6.6, 6.7, 6.8**

### Property 9: Preflight lists every failed check and touches nothing

For any subset of injected breakages of a `tmp_path` input tree (missing or invalid Tombstone, missing or invalid
Contract, wrong `months.indexing`, missing Donor_Index, a missing Donor_File, a SHA-256 mismatch, missing
Error_Page, missing Evidence_Index, a bad `--url`, a missing `server.py` without `--url`, `hypothesis` reported
absent), `preflight` raises with code 2 and one message line per injected breakage naming its path or value,
and no process, socket or file is created.

**Validates: Requirements 1.2, 1.3**

### Property 10: The Pulse_Record is consistent, bounded and secret-free

For any Status assignment of PL1–PL8, flatline flag, counterexample strings of any length and Beat list of any
length, the written record parses back to the same model, `overall`, `failed`, `gaps` and the exit code follow Req
1.4, 1.5 and 7.3, `counterexample` is present exactly for `fail` with each string at most 1000 characters, at most
the first 300 Beats are kept in send order; and for any embedded `KIRO_API_KEY` value, Email_Like_String or
Home_Path spelling, the bytes on disk contain none of them.

**Validates: Requirements 1.4, 1.5, 7.3, 7.4, 7.5**

### Property 11: A fixed seed gives the same run

For any seed and any responder from {reference, `dropped_row`, `fixed6_prices`} behind `httpx.MockTransport`,
two in-process runs with the same `--seed` and `--examples` send the same `(property, path_query)` sequence, give
every Property the same Status and write records that differ only in `started_at`, `ended_at`, `elapsed_ms` and
Beat `ms`.

**Validates: Requirements 7.1, 7.2**

### Property 12: Request URLs reach the Target as generated

For any base URL accepted by `parse_url` and any generated `Query` (raw `^`, percent-encoded `%5E`/`%5e`, empty
values, absent parameters), the URL `HttpTarget` sends has the base's scheme, host and port, path
`<base path> + endpoint_path` (the base path with trailing slashes removed), and a raw query equal to `Query.encode()`, and percent-decoding each value gives back the
generated value; for any string `parse_url` rejects, the scheme is not `http`/`https`, the host is missing, or a
query or fragment is present. The base-URL generator includes URLs with and without a path prefix and with and
without a trailing slash.

**Validates: Requirements 2.2, 4.1**

## Error Handling

| Condition | Requirement | Exit | Record |
|---|---|---|---|
| Missing slug, `--examples` < 1 or not an int, `--seed` < 0 or not an int, unknown option (Typer) | 1.8 | 2 | none written |
| Any preflight failure, all listed: Tombstone, Contract, `months.indexing`, Number_Hypothesis, zero-Volume rule, Donor_Index or Donor_File or hash, Error_Page, Evidence_Index, `--url`, `server.py`, `hypothesis` missing (`pip install -e ".[pulse]"`) | 1.2, 1.3, 3.3–3.5 | 2 | none written |
| Remote_Target Demo_Request lacks `X-Revenant-Donor` or it differs: `target serves different donor data` with both values (`absent` for none) | 2.4 | 2 | none written |
| Local `wait_ready` raises `ReanimateError` (30 s silent or early exit), or Remote Demo_Request gets no response in 10 s (refused, unresolvable, timeout) | 2.5 | 1 | written, `flatline`, all `not_run` |
| Any Property `fail` | 1.5 | 1 | written, `failing` |
| Ctrl+C at any point | 2.8 | 1 | none written; Local_Target stopped |
| Unexpected exception inside Pulse (`error: pulse: internal: …`) | 2.7 | 1 | none written; Local_Target stopped |
| Every Property `pass` or `gap` | 1.4 | 0 | written, `alive` |

`ReanimateError` from `wait_ready` exits 1 in Reanimate; Pulse catches it in `target.start_local` and turns it
into a Flatline (still exit 1, but with a record), so exit 2 stays reserved for preflight and the donor mismatch.
Failures print `error: <stage>: <message>` to stderr through the Redactor; stages are `preflight`, `target`,
`pulse`. The Local_Target is stopped in a `finally` in every row after it started (Req 2.7).

## Testing Strategy

pytest + Hypothesis. Pure properties P1–P8, P10 and P12 use `@settings(max_examples=100)`; P9 uses
`max_examples=20, deadline=None` so it stays within 3 s of the 60 s test budget; P11 runs whole Pulse
runs per example, so it uses `max_examples=10` with `--examples 5` per run and `deadline=None` (a deliberate
exception to the 100-iteration default). One test per property, tagged
`# Feature: pulse, Property <n> (P<n>): <title>`. These tests use pytest's normal Hypothesis settings, not
`PULSE_SETTINGS`; only the runner under test uses the library harness. Files in `tests/pulse/`:

- `test_oracle.py`: P1, P4; Req 8.4 examples: Resolved_Range for full, start-only, end-only, `s_only` and
  `empty_range` under both Month_Offsets; Number_Hypothesis `yahoo` on today's Contract and each exit-2 case.
- `test_patterns.py`: P3; the Req 8.4 match/no-match lists verbatim.
- `test_strategies.py`: P2. `test_judges.py`: P5, P8, the month-12 example accepting both readings (Req 4.4).
- `test_replay.py`: P6, P7; today's evidence gives `replayed 7 of 160`, the `self` key and every Req 5.5 count;
  no Replay_Capture served before 2008 (Req 8.5); a 4-replay fixture gives `gap` and no request (5.4).
- `test_preflight.py`: P9; the `pip install -e ".[pulse]"` hint with `find_spec` patched; `revenant exhume --help`
  in a subprocess with `hypothesis` blocked by a `sys.modules` shim still works (1.7).
- `test_record.py`: P10; `git check-ignore crypt/yahoo-finance-ichart/pulse.json` exits 1 (7.6).
- `test_target.py`: P12; a 127.0.0.1 server that never answers gives `None` after an injected short timeout and a
  Beat with `status_code: null` (2.6, 7.4).
- `test_engine.py`: `set_hypothesis_home_dir` importable; a run writes nothing under `<cwd>/.hypothesis`; a
  failing body yields the shrunk failure (e.g. `integers()` failing above 1000 reports 1001).
- `test_determinism.py`: P11 in-process; the cross-process check of D1 (two CLI subprocesses with one seed → equal
  `MUTANT_LOG`s and equal records minus time fields; a different seed → a different log).
- `test_runner.py` (exit codes, Req 8.6): each preflight row exits 2 and writes nothing; Remote donor mismatch
  (a `tmp_path` Donor_Index with a changed `served_timestamp`) exits 2; refused `--url` port → Flatline, exit 1,
  every Property `not_run`; a silent local server (copy of `tests/reanimate/fixtures/server_silent.py`, short
  `Limits`) → Flatline and the process stopped; simulated `KeyboardInterrupt` → exit 1, earlier record unchanged;
  Demo_Request sent exactly once (2.3); a repo-copy snapshot shows only `pulse.json` changed (1.6).
- `test_mutants.py` (Req 8.1, 8.2): one module-scoped mutant per defect, `--examples 20`, `SEED = 20261204`;
  asserts the Req 8.2 table. Skipped when `crypt/yahoo-finance-ichart/server.py` is absent.
- `test_committed.py` (Req 8.3): Local_Target from a `tmp_path` copy of the inputs; PL1–PL6 `pass`, PL7–PL8 `gap`,
  overall `alive`, exit 0.

Every test runs offline in the default `-m 'not live'` selection; servers bind only 127.0.0.1 (Req 8.7). Runs
against the real inputs copy `tombstones/`, `crypt/<slug>/` and `evidence/<slug>/` (without `cdx/`) into
`tmp_path` and pass `PulseDeps(root=tmp_path)`, so the committed `pulse.json` changes only when the operator runs
`revenant pulse` by hand. One live test, `@pytest.mark.live`, runs against the deployed Remote_Target URL from the
`REVENANT_URL` environment variable.

## Steering change proposal

`.kiro/steering/structure.md`, line 18, currently reads:

```
crypt/<slug>/             one revenant per folder (server, contract.json, pulse tests)
```

Proposed replacement:

```
crypt/<slug>/             one revenant per folder (server, contract.json, donor/, pulse.json)
```

Reason: Pulse code lives in `revenant/pulse/` and its tests in `tests/pulse/`; `crypt/<slug>/` gets only the
Pulse_Record, and Reanimate already put `donor/` there. Claude approves the change; this spec does not edit
steering, so the edit is made separately.

## Conflicts with the repository

1. **Hypothesis writes into the repository (Req 1.6).** Hypothesis 6.170 caches local constants in
   `<cwd>/.hypothesis/constants/` even with `database=None`; 115 such files exist now. Resolved by D2.
2. **Determinism depends on the local module set (Req 7.2).** Hypothesis' local-constant pool comes from the
   local modules in `sys.modules`, so an in-process pytest run and a `revenant pulse` run can draw different
   sequences for the same seed. Resolved for Req 7.2's case (same command twice) and verified cross-process in D1;
   comparing a pytest run with a CLI run is not promised.
3. **Tests vs. the committed record (Req 1.6, 8.3).** Running Pulse against the committed revenant would overwrite
   `crypt/yahoo-finance-ichart/pulse.json`; `PulseDeps.root` lets tests use a copy.
4. **Req 7.3 key list vs. Req 5.5 detail.** Req 7.3 names the per-Property keys, and Req 5.5 needs the PL6 replay
   detail in the record; the design adds one `replay` key to the PL6 entry only.
5. **`crypt/yahoo-finance-ichart/__pycache__/server.cpython-312.pyc` exists** (gitignored): something imported
   `server.py` without `-B`. The Mutant_Servers set `sys.dont_write_bytecode` so tests add nothing there.

No conflict with Haunt: Haunt adds `haunt` to `revenant/cli.py` and the `haunt` extra to `pyproject.toml`; Pulse
adds one `pulse` command and one `pulse` extra beside them and changes no existing line.

## Open Items

1. ~~Requirements Open item 1 (`@seed` with `database=None` as a library).~~ Resolved by D1: the seed fixes the
   test cases once `report_multiple_bugs=False`, `phases=(generate, shrink)`, all health checks suppressed and the
   storage dir isolated; the constant pool is pinned by running the same entry point. Verified by P11 and the
   cross-process test.
2. `hypothesis.configuration.set_hypothesis_home_dir` is undocumented; if a Hypothesis upgrade removes it, D2
   falls back to `HYPOTHESIS_STORAGE_DIRECTORY` set before the first Hypothesis storage access.
