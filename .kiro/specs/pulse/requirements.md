# Requirements Document

## Introduction

Pulse is stage 4 of Revenant. `revenant pulse <slug>` proves with Hypothesis property-based tests
that a running revenant honours the dead API's contract, and writes `crypt/<slug>/pulse.json` for
the graveyard UI's heart monitor. Pulse establishes the first half of the steering definition of
"alive" (Hypothesis pulse tests pass); Haunt establishes the second half (a victim run log records
ALIVE).

Pulse tests the revenant as a black box over HTTP. It never imports `crypt/<slug>/server.py`. Every
expected answer comes from an Oracle built from the Contract, the Donor_Index and donor files, the
Error_Page and the Wayback evidence under `evidence/<slug>/`, never from server code. Each property
ends as pass, fail, gap or not_run, and a gap is never counted as a pass.

The MVP target is `yahoo-finance-ichart`. On the committed revenant, PL1 to PL6 pass and PL7 and PL8
are gaps.

References of the form "Gen x.y" cite acceptance criteria of the generated spec
`.kiro/specs/revenant-yahoo-finance-ichart/requirements.md`. References of the form "F<n>" cite
Exhume Appendix A (`.kiro/specs/exhume/requirements.md`). References of the form "Reanimate x.y"
cite `.kiro/specs/reanimate/requirements.md`. "Autopsy glossary" cites the glossary of
`.kiro/specs/autopsy/requirements.md`.

## Glossary

- **Pulse_Runner**: the `revenant pulse <slug>` command, implemented in `revenant/pulse/`.
- **Tombstone**: the manifest `tombstones/<slug>.toml`, loaded with Exhume's `load_tombstone`.
- **Contract**: `crypt/<slug>/contract.json`, loaded with Autopsy's `load_contract`.
- **Donor_Index**: `crypt/<slug>/donor/index.json`; one entry per Donor_Symbol (Reanimate 2.4).
- **Donor_Symbol**: a key of the Donor_Index `entries` object, for example `AAPL` or `^GSPC`.
- **Donor_File**: the file `crypt/<slug>/donor/<file>` named by a Donor_Index entry.
- **Donor_Dates**: the Row_Dates of a Donor_File, in file order.
- **Error_Page**: `crypt/<slug>/error-404.html` (Reanimate 1.3).
- **Evidence_Index**: `evidence/<slug>/index.json`, Exhume's index of stored captures.
- **Target**: the revenant under test: a Local_Target or a Remote_Target.
- **Local_Target**: a Revenant_Server that the Pulse_Runner starts from `crypt/<slug>/server.py` with `free_port`, `serve`, `wait_ready` and `stop` from `revenant/reanimate/check.py`.
- **Remote_Target**: a running revenant named by the `--url <base>` option, where `<base>` is a URL with scheme `http` or `https`, a host, an optional port, an optional path prefix, and no query or fragment.
- **Endpoint_URL**: `<scheme>://<host>:<port><path>` followed by the Contract value `endpoints[0].path` (`/table.csv`), where `<path>` is the Remote_Target's path with trailing slashes removed (`""` for a Local_Target and for a root URL); for example, `https://demo.example.org/revenant/` gives `https://demo.example.org:443/revenant/table.csv`.
- **Oracle**: the Pulse_Runner component that computes expected answers from the Contract, the Donor_Index, the Donor_Files, the Error_Page and the Evidence_Index.
- **Newest_Daily_Header**: the `header` of the Contract entry in `intervals[interval="d"].variants[]` with the greatest `last_year` (ties broken by the greatest `first_year`); today `Date,Open,High,Low,Close,Volume,Adj Close` (2007 to 2016).
- **Older_Daily_Header**: the `header` of any other entry in `intervals[interval="d"].variants[]`; today `Date,Open,High,Low,Close,Volume,Adj. Close*`.
- **Header_Line**, **Data_Row**, **Row_Date**, **Comment_Line**: as defined in the Generated spec glossary (`.kiro/specs/revenant-yahoo-finance-ichart/requirements.md`).
- **Yahoo_Number**: as defined in the Autopsy glossary and F23: a value formatted with 6 decimals, trailing zeros stripped, keeping at least 2 decimals. Pulse matches it with the Yahoo_Number_Pattern.
- **Yahoo_Number_Pattern**: the regular expression `^(?:0|[1-9][0-9]*)\.[0-9]{2}(?:[0-9]{0,3}[1-9])?$`, hard-coded in `revenant/pulse/`, so `60.860001`, `61.18` and `52.00` match and `52.100`, `52.1` and `52` do not.
- **Volume_Pattern**: the regular expression `^(?:000|[1-9][0-9]*)$` (F24).
- **Number_Hypothesis**: the single value of `numbers[].hypotheses[].name` selected under Requirement 3.4.
- **Month_Offset**: 1 when the Contract `months.indexing` is `0-indexed`, 0 when it is `1-indexed`.
- **Resolved_Range**: the inclusive date range `[start, end]` that the Oracle computes for a generated request: start is `date(c, a + Month_Offset, b)`, or the first Row_Date of the symbol's Donor_Dates in time order when any of `a`, `b`, `c` is absent or empty; end is `date(f, d + Month_Offset, e)`, or the latest Donor_Date when any of `d`, `e`, `f` is absent or empty (Gen 3.1, 5.1, 5.2; Reanimate 5.3).
- **Daily_Request**: a request to the Endpoint_URL whose `g` is `d`, empty or absent.
- **Donor_Header_Value**: `wayback:<host>/<served_timestamp>` from a Donor_Index entry (Reanimate 5.6).
- **Media_Type**: the part of a `Content-Type` value before the first `;`, trimmed and lower-cased, so `text/csv; charset=utf-8` has Media_Type `text/csv`.
- **Property**: one of PL1 to PL8 (Requirements 4, 5 and 6).
- **Status**: the outcome of one Property: `pass`, `fail`, `gap` or `not_run`.
- **Gap**: a Status meaning that the Target answers with the documented "not reanimated yet" behaviour, or that the evidence is too thin to judge; a Gap is never counted as a pass.
- **Replay_Capture**: an Evidence_Index entry that qualifies for PL6 under Requirement 5.1.
- **Self_Capture**: a capture whose `host` and `served_timestamp` equal those of a Donor_Index entry, so the donor was built from it.
- **Lowercase_Variant**: a symbol that differs from a Donor_Symbol only in letter case, for example `aapl` or `^gspc`.
- **Pulse_Record**: `crypt/<slug>/pulse.json`.
- **Beat**: one record `{property, status_code, ms}` for one request sent during the run.
- **Flatline**: the run outcome when the Target never answers (Requirement 2.5).
- **Redactor**: the `Redactor` class in `revenant/reanimate/redact.py`.
- **Demo_Request**: a Daily_Request for the Tombstone's first `donor_required` symbol over the Tombstone's `donor_cover` range (today `s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv`), or for that symbol with only `s` when the Tombstone has no `donor_cover`.
- **Mutant_Server**: a FastAPI test server under `tests/pulse/fixtures/` that serves the committed Donor_Files and Error_Page with one deliberate defect (Requirement 8.1).

## Requirements

### Requirement 1: Command, preflight and exit codes

**User Story:** As the Revenant operator, I want one command that refuses to start on a broken setup and reports a clear verdict, so that a pulse result always means what it says.

#### Acceptance Criteria

1. THE Pulse_Runner SHALL accept `revenant pulse <slug> [--url URL] [--examples N] [--seed S]`, where `--examples` is an integer of at least 1 with default 100 and `--seed` is a non-negative integer.
2. WHEN the Pulse_Runner is invoked, THE Pulse_Runner SHALL run every preflight check before it starts a process or sends a request, and the preflight checks SHALL be: the Tombstone exists and loads; the Contract exists and validates; `months.indexing` is `0-indexed` or `1-indexed`; the Number_Hypothesis and the zero-Volume rule resolve under Requirement 3.4 and 3.5; the Donor_Index exists, every Donor_File exists and its SHA-256 equals the entry's `sha256`; the Error_Page exists; the Evidence_Index exists; `--url`, when given, has scheme `http` or `https`, a host, and no query or fragment (a path prefix is allowed); `crypt/<slug>/server.py` exists when `--url` is absent; and the `hypothesis` package is importable.
3. IF any preflight check fails, THEN THE Pulse_Runner SHALL print every failed check, not only the first, each with the path or value it concerns, leave any earlier Pulse_Record unchanged, write no file, and exit with code 2; for a missing `hypothesis` package the message SHALL name the install command `pip install -e ".[pulse]"`.
4. WHEN the run ends with every Property at Status `pass` or `gap`, THE Pulse_Runner SHALL print one line per Property, in order PL1 to PL8, with its id, title and Status, and exit with code 0.
5. IF any Property ends with Status `fail`, or the run ends in a Flatline, THEN THE Pulse_Runner SHALL print one line per Property, in order PL1 to PL8, with its id, title and Status, print the counterexample of each failed Property (Requirement 7.3), and exit with code 1.
6. THE Pulse_Runner SHALL create or modify only the Pulse_Record in the repository, and SHALL pass every console line through the Redactor before printing it.
7. THE `revenant pulse` command in `revenant/cli.py` SHALL import `hypothesis` only when the command runs, so that every other `revenant` command works without the `pulse` extra, and `pyproject.toml` SHALL declare the optional dependency `pulse = ["hypothesis"]` while keeping `hypothesis` in `dev`.
8. IF `--examples` is not an integer of at least 1, `--seed` is not a non-negative integer, `<slug>` is missing, or an unknown option is given, THEN THE Pulse_Runner SHALL print an error naming the invalid argument, start no process, send no request, write no file, and exit with code 2.

### Requirement 2: Target and server lifecycle

**User Story:** As the Revenant operator, I want Pulse to test either a revenant it starts itself or one already deployed, so that the same proof works on my machine and on the demo deployment.

#### Acceptance Criteria

1. WHEN `--url` is absent, THE Pulse_Runner SHALL start a Local_Target with `free_port` and `serve` from `revenant/reanimate/check.py`, wait for it with `wait_ready` for at most 30 seconds, and contain no second server launcher.
2. WHEN `--url` is given, THE Pulse_Runner SHALL send every request to the Endpoint_URL built from that base URL, keeping the base URL's path prefix before `endpoints[0].path`, and start no server process.
3. WHEN the Target first answers and before any Property runs, THE Pulse_Runner SHALL send the Demo_Request exactly once.
4. IF the Target is a Remote_Target and the Demo_Request response has no `X-Revenant-Donor` header, or its value differs from the Donor_Header_Value of the Demo_Request symbol's Donor_Index entry, THEN THE Pulse_Runner SHALL print "target serves different donor data" with both values (an absent header printed as absent), write no file, run no Property, and exit with code 2.
5. IF the Local_Target does not answer within 30 seconds or exits before answering, or the Remote_Target sends no response to the Demo_Request within 10 seconds (a refused connection or an unresolvable host counts as no response), THEN THE Pulse_Runner SHALL record the run as a Flatline: every Property gets Status `not_run`, the Pulse_Record is written with overall `flatline`, and the Pulse_Runner exits with code 1.
6. WHEN a request sent during a Property receives no response within 10 seconds, THE Pulse_Runner SHALL treat that example as a failed example of that Property with the observed value `no response`.
7. WHEN the Pulse_Runner exits after starting a Local_Target, for any reason including a failed Property, an unhandled exception and Ctrl+C, THE Pulse_Runner SHALL stop the Local_Target with `stop` from `revenant/reanimate/check.py`, which force-terminates the process when it has not exited within 10 seconds.
8. IF the operator presses Ctrl+C, THEN THE Pulse_Runner SHALL stop the Local_Target when one was started, leave any earlier Pulse_Record unchanged, and exit with code 1.

### Requirement 3: Contract-derived oracle

**User Story:** As a judge of the resurrection, I want every expected answer derived from the archived evidence, so that the revenant cannot pass by agreeing with itself.

#### Acceptance Criteria

1. THE Oracle SHALL read only the Contract, the Tombstone, the Donor_Index, the Donor_Files, the Error_Page and the Evidence_Index with the capture files it names, and SHALL read no file of the Target's source code.
2. THE Oracle SHALL read from the Contract exactly these fields: `endpoints[].path`; `content_types[].name`; `months.indexing`; `intervals[].interval` and `intervals[].variants[].header`, `.first_year` and `.last_year`; `parameters[name="g"].type.values[].value`; `numbers[].header`, `.interval`, `.total`, `.volume_zero_000`, `.volume_zero_other` and `.hypotheses[].name` and `.supported`; `errors[].status` and `errors[].media_types[].name`; and `date_formats[].format` and `.last_year`.
3. THE Oracle SHALL accept as the expected 200 Media_Type any name in `content_types[]` (today `text/csv`), accept as the expected error Media_Type any name in `errors[status="404"].media_types[]` (today `text/html`), use the Newest_Daily_Header as the expected Header_Line, and use as the Row_Date format the `format` of the `date_formats[]` entry with the greatest `last_year` (today `%Y-%m-%d`). IF `content_types[]` is empty, `errors[]` has no entry with status 404 or that entry has no media type, `intervals[interval="d"].variants[]` is empty, `date_formats[]` is empty, or two `date_formats[]` entries with different `format` values share the greatest `last_year`, THEN THE Pulse_Runner SHALL name the missing or conflicting Contract field and exit with code 2.
4. THE Oracle SHALL select the Number_Hypothesis as the single `hypotheses[].name` whose `supported` equals `total` in every `numbers[]` entry whose `interval` is `d` and whose `header` is the Newest_Daily_Header (today `yahoo`, which alone fits all 2007 to 2016 entries; `fixed2` fails 2015 and 2016), and IF no name or more than one name qualifies, or the selected name is not `yahoo` (the only name with a hard-coded pattern, the Yahoo_Number_Pattern), THEN THE Pulse_Runner SHALL name the hypothesis problem and exit with code 2.
5. THE Oracle SHALL require every zero Volume to be written as `000` (Volume_Pattern) when, across the `numbers[]` entries of criterion 4, the sum of `volume_zero_000` is greater than 0 and the sum of `volume_zero_other` is 0, and IF that condition does not hold, THEN THE Pulse_Runner SHALL report the zero-Volume format as undetermined and exit with code 2.
6. THE Oracle SHALL compute the expected Data_Rows of a Daily_Request for a Donor_Symbol, where `s` is compared with the Donor_Symbol after percent-decoding, as the Donor_File lines whose Row_Date lies inside the Resolved_Range, byte for byte and in Donor_File order.
7. WHEN the Oracle builds a request, THE Oracle SHALL generate only `a` and `d` values that denote months 0 to 11 under the Month_Offset (the value plus the Month_Offset lies in 1 to 12), and only `b` and `e` days that exist in the generated month and year, and SHALL assert nothing about how the Target clamps an out-of-range day (Reanimate 5.2 marks that clamping as inferred).

### Requirement 4: Core properties PL1 to PL5

**User Story:** As an unmodified old client, I want proof that the revenant answers my daily price requests the way the dead API did, so that I can trust it with my code.

#### Acceptance Criteria

1. PL1 Shape: FOR ALL generated Daily_Requests for a Donor_Symbol (sent raw or percent-encoded, for example `^GSPC` or `%5EGSPC`) whose Resolved_Range holds at least one Donor_Date, THE Target SHALL respond with status 200, a Media_Type listed in `content_types[]`, the Newest_Daily_Header as the first line, exactly 7 comma-separated fields in every Data_Row, and exactly one `X-Revenant-Donor` header equal to the symbol's Donor_Header_Value; and FOR ALL generated Daily_Requests for a Donor_Symbol whose Resolved_Range holds no Donor_Date (a start after the end, or a span with no trading day), THE Target SHALL respond with status 404, the expected error Media_Type, a body equal to the Error_Page bytes, and exactly one `X-Revenant-Donor` header equal to the symbol's Donor_Header_Value (Gen 4.1, 4.2, 6.1, 7.1; Reanimate 5.1, 5.4, 5.6).
2. PL2 Order: FOR ALL generated Daily_Requests for a Donor_Symbol answered with status 200, THE Target SHALL return Data_Rows whose Row_Dates are strictly decreasing (Gen 4.7).
3. PL3 Range and completeness: FOR ALL generated Daily_Requests for a Donor_Symbol answered with status 200, including requests with an absent or empty `a`, `b`, `c`, `d`, `e` or `f`, THE Target SHALL return Data_Rows whose Row_Dates all lie inside the Resolved_Range and whose Row_Dates include every Donor_Date inside the Resolved_Range (Gen 2.1–2.6, 3.1, 5.1, 5.2; Reanimate 5.3).
4. PL3 Month 12 example: WHEN the Pulse_Runner sends the explicit example `s=AAPL&a=11&b=1&c=2015&d=12&e=8&f=2015&g=d&ignore=.csv` (end month 12, accepted by the dead API per F21, reading undecided per Gen 3.2), THE Target SHALL respond with status 200 and a set of served Row_Dates S such that the AAPL Donor_Dates in `[2015-12-01, 2015-12-08]` are a subset of S and S is a subset of the AAPL Donor_Dates in `[2015-12-01, 2016-01-08]`, so that both the capping reading and the rollover reading pass.
5. PL4 Numbers and rows: FOR ALL generated Daily_Requests for a Donor_Symbol answered with status 200, THE Target SHALL return Data_Rows whose Open, High, Low, Close and Adj Close values match the Yahoo_Number_Pattern, whose Volume matches the Volume_Pattern, and each of which equals the symbol's Donor_File line with the same Row_Date byte for byte; a served Data_Row whose Row_Date has no line in the symbol's Donor_File fails PL4 (Gen 4.2; F23, F24; Reanimate 5.1).
6. PL5 Unknown symbol: FOR ALL generated symbols of 1 to 16 characters, sent percent-encoded, that are not a Donor_Symbol, not a Lowercase_Variant and not a percent-encoded spelling of either, plus the explicit examples `s` absent and `s` empty, WHEN the Pulse_Runner sends a request with that `s`, `g=d` and a generated range, THE Target SHALL respond with status 404, the expected error Media_Type, a body equal to the Error_Page bytes, and exactly one `X-Revenant-Donor` header with value `none` (Gen 6.1, 7.1; Reanimate 5.4, 5.6).
7. WHEN each of PL1 to PL5 has run `--examples` generated examples plus its explicit examples (criteria 4 and 6), THE Pulse_Runner SHALL give that Property Status `pass` if no example failed and Status `fail` otherwise, counting an example with no response (Requirement 2.6) or a failed explicit example as a failed example, and SHALL record the shrunk counterexample that Hypothesis reports, or the failed explicit example when no generated example failed.

### Requirement 5: Archive replay PL6

**User Story:** As a judge of the resurrection, I want the revenant replayed against requests that real clients sent to the dead API, so that the proof rests on recorded history, not only on generated inputs.

#### Acceptance Criteria

1. THE Oracle SHALL classify every Evidence_Index entry with the first matching reason, in this order: `error` (kind is not `data`), `older_era` (the stored body's first line is an Older_Daily_Header), `interval_<g>` (a non-empty `g` other than `d`, decoded after replacing `&amp;` and `&amp` with `&` in `original` per F15), `other_header` (first line is not the Newest_Daily_Header), `no_donor` (`s` after percent-decoding is not a Donor_Symbol), `out_of_coverage` (the body has no Data_Row, or the body's oldest Row_Date is earlier than the Donor_Index entry's `first_date`, or its newest Row_Date is later than `last_date`), `self` (a Self_Capture); every remaining entry is a Replay_Capture, whatever subset of `a` to `f` its query carries (`s` only, start only, or a full range).
2. WHEN PL6 runs, THE Pulse_Runner SHALL send each Replay_Capture exactly once, whatever the `--examples` value, in ascending Evidence_Index key order, using the capture's original query (after the F15 decoding) to the Endpoint_URL, and SHALL pass that capture only if the response has status 200 and the Row_Dates of the served Data_Rows that are no later than the archived body's newest Row_Date equal the Row_Dates of the archived body's Data_Rows (Comment_Lines excluded, F16) exactly and in the same order (Gen 1.1–1.3, 3.1, 4.7, 5.2).
3. WHEN at least 5 Replay_Captures exist, THE Pulse_Runner SHALL give PL6 Status `pass` if every Replay_Capture passes and Status `fail` otherwise, reporting as the counterexample the first failing capture in the order of criterion 2: its Evidence_Index key, its request path and query, and either the first position-wise differing or missing Row_Date (archived value as `expected`, served value or `missing` as `observed`) or, for a response other than status 200, the observed status or `no response`.
4. IF fewer than 5 Replay_Captures exist, THEN THE Pulse_Runner SHALL give PL6 Status `gap` and send no replay request.
5. THE Pulse_Record SHALL record for PL6 the text "replayed N of T", where N is the Replay_Capture count and T the Evidence_Index entry count, the Evidence_Index keys of the Replay_Captures and of the Self_Captures, and the count of each exclusion reason of criterion 1; on today's evidence N is 7 and T is 160 (2 MSFT captures on `ichart.yahoo.com` and `ichart.finance.yahoo.com`, 5 YHOO captures on `real-chart.finance.yahoo.com`), with 1 `self` (`real-chart.finance.yahoo.com/20161013060742-H2R2B6VQ45DEIGK26TOZIV65UVVW4KM3`), 10 `error`, 53 `older_era`, 17 `interval_m`, 16 `interval_v`, 14 `interval_w`, 42 `no_donor`, 0 `other_header` and 0 `out_of_coverage`.
6. THE Oracle SHALL apply no separate Unfit_Capture filter (Autopsy glossary): the `older_era` reason removes every Unfit_Capture from 2005 to 2007 and `interval_m` removes the F21 capture.

### Requirement 6: Gap properties PL7 and PL8

**User Story:** As the Revenant operator, I want known missing behaviour reported as gaps, so that the heart monitor stays honest about what is not resurrected yet.

#### Acceptance Criteria

1. PL7 Intervals: WHEN PL7 runs, THE Pulse_Runner SHALL send requests to the Endpoint_URL for Donor_Symbols with generated ranges whose Resolved_Range holds at least one Donor_Date, at least one request for each `g` value from `parameters[name="g"].type.values[]` other than `d` (today `m`, `v`, `w`), and otherwise the same parameters as a Daily_Request (Gen 2.7, 4.3, 4.5, 4.6).
2. WHEN every PL7 response has status 404 and a non-empty `X-Revenant-Note` header (Reanimate 5.5), THE Pulse_Runner SHALL give PL7 Status `gap`.
3. WHEN a PL7 response has status 200, THE Pulse_Runner SHALL check that response for a Media_Type listed in `content_types[]`, a first line equal to the `header` of the entry of `intervals[interval=<g>].variants[]` with the greatest `last_year` (ties broken by the greatest `first_year`), strictly decreasing Row_Dates and Row_Dates inside the Resolved_Range, and SHALL give PL7 Status `pass` only when every PL7 response is a 200 that meets these checks.
4. IF a PL7 response is a 404 without a non-empty `X-Revenant-Note`, has a status other than 200 or 404, or is a 200 that fails a check of criterion 3, or the PL7 responses mix 200 and 404, THEN THE Pulse_Runner SHALL give PL7 Status `fail`.
5. PL8 Symbol case: WHEN PL8 runs, THE Pulse_Runner SHALL send Daily_Requests whose `s` is a Lowercase_Variant of a Donor_Symbol and whose Resolved_Range holds at least one Donor_Date of that Donor_Symbol, because the dead API served lowercase symbols: `ichart.finance.yahoo.com/20140618033111-NOHBGF5ZPXD3SQZP7IA7QI7EONODJRUP` (`s=cmg`), `ichart.finance.yahoo.com/20140618051713-PX4BRHNWZFLAJXOH23WGJLFNUYKYLVKZ` (`s=jbl`), `ichart.finance.yahoo.com/20140618071101-SHJVELVZRTACOY7YXECXAM5EPJW34ETP` (`s=rig`) and `ichart.yahoo.com/20140618024935-XNODMTAWTI5O5I55KXH53ILD6365KBIF` (`s=avp`) (Gen 2.11).
6. WHEN every PL8 response has status 404, THE Pulse_Runner SHALL give PL8 Status `gap`.
7. WHEN every PL8 response has status 200 and a body byte-for-byte equal to the response to the same request with the Donor_Symbol's original case, THE Pulse_Runner SHALL give PL8 Status `pass`.
8. IF a PL8 response has a status other than 200 or 404, a 200 body that differs from the original-case response, or the PL8 responses mix 200 and 404, THEN THE Pulse_Runner SHALL give PL8 Status `fail`.

### Requirement 7: Pulse_Record and reproducibility

**User Story:** As the graveyard UI, I want a stable, secret-free record of each run, so that the heart monitor can show the result and anyone can replay it.

#### Acceptance Criteria

1. THE Pulse_Runner SHALL run Hypothesis as a library, outside pytest, with `database=None`, `deadline=None` and `max_examples` equal to `--examples`, and SHALL use the `--seed` value as the Hypothesis seed, or a non-negative integer seed drawn at random when `--seed` is absent, and record that seed in the Pulse_Record.
2. WHEN the Pulse_Runner runs twice with the same `--seed`, the same `--examples`, the same Contract, Donor_Index and Evidence_Index, against Targets that give the same responses, THE Pulse_Runner SHALL send the same sequence of request paths and queries, record the same Status for every Property, and write Pulse_Records that differ only in `started_at`, `ended_at`, every `elapsed_ms` and every Beat's elapsed time.
3. WHEN a run finishes with every Property at a Status, including a Flatline, THE Pulse_Runner SHALL write the Pulse_Record atomically, so that until the new record is complete any earlier Pulse_Record stays byte-for-byte unchanged and no reader ever sees a partially written record. The record SHALL have the top-level keys `slug`, `target` (`local`, or the Remote_Target's scheme, host and port with no path), `seed`, `examples`, `started_at` and `ended_at` (ISO 8601 UTC), `overall` (`alive` when every Property is `pass` or `gap`, `failing` when any Property is `fail`, `flatline` for a Flatline), `failed` and `gaps` (lists of Property ids), `properties` and `beats`. It SHALL have one `properties` entry per Property with `id`, `title`, `cites` (the Gen, F and Reanimate citations listed in that Property's criteria in Requirements 4 to 6), `status`, `examples_run` (0 for Status `not_run`), `elapsed_ms` (whole milliseconds) and, only for Status `fail`, `counterexample` with `request` (path and query), `expected` and `observed`, each of these 3 strings cut to its first 1000 characters.
4. THE Pulse_Record SHALL hold at most 300 Beats, one for each of the first 300 requests sent during Properties, in send order, excluding the Demo_Request. Each Beat SHALL hold the Property id, the response status code (null for no response) and the elapsed time from send to complete response in whole milliseconds (the time until the 10-second timeout of Requirement 2.6 for no response).
5. THE Pulse_Runner SHALL pass every string written to the Pulse_Record through the Redactor, so that no Home_Path spelling, `KIRO_API_KEY` value or Email_Like_String (Reanimate glossary) appears in it.
6. THE Pulse_Record path SHALL be matched by no rule in the repository's `.gitignore` files, so that the committed record reaches the deployed UI.

### Requirement 8: Pulse test suite

**User Story:** As a contributor, I want tests that prove each property can catch the bug it targets, so that a green pulse is evidence and not a formality.

#### Acceptance Criteria

1. THE Pulse test suite SHALL provide Mutant_Servers under `tests/pulse/fixtures/`. Each one SHALL serve the committed `yahoo-finance-ichart` Donor_Files and Error_Page with one defect, and SHALL otherwise answer every request with the same status, headers and body as the committed revenant. The defects are: `oldest_first` (rows oldest first), `one_indexed_months` (`a` and `d` read as 1-indexed months), `fixed6_prices` (prices written with exactly 6 decimals), `unknown_200` (status 200 with a header-only CSV for a symbol that is neither a Donor_Symbol nor a Lowercase_Variant), `dropped_row` (one fixed AAPL Data_Row, the same row in every response, is left out of every response whose Resolved_Range contains its Row_Date) and `wrong_header` (Header_Line `Date,Open,High,Low,Close,Volume,Adj. Close*`).
2. WHEN the Pulse_Runner runs against each Mutant_Server with the same fixed `--seed` value written in the test and `--examples` 20, THE Pulse test suite SHALL assert these Status outcomes: `oldest_first` fails PL2 and PL6 and fails none of PL1, PL3, PL4, PL5, PL7, PL8; `one_indexed_months` fails PL3 and PL6 and fails none of PL2, PL4, PL5, PL7, PL8 (PL1 unconstrained, since a shifted month can move a range out of the donor's coverage); `fixed6_prices` fails only PL4; `unknown_200` fails only PL5; `dropped_row` fails only PL3; `wrong_header` fails only PL1. Every Property that a Mutant_Server is asserted not to fail SHALL end with the Status that criterion 3 asserts for it against the committed revenant (`pass` for PL1 to PL6, `gap` for PL7 and PL8).
3. WHEN the Pulse_Runner runs against the committed `crypt/yahoo-finance-ichart/server.py` as a Local_Target with a fixed seed, THE Pulse test suite SHALL assert Status `pass` for PL1 to PL6, Status `gap` for PL7 and PL8, overall `alive` and exit code 0.
4. THE Pulse test suite SHALL include Oracle unit tests that need no server and no network. They SHALL cover: the Resolved_Range for full, start-only, end-only, `s_only` (only `s` present) and `empty_range` (start after end) requests under both Month_Offsets; the Yahoo_Number_Pattern and Volume_Pattern on `60.860001`, `61.18`, `52.00`, `000`, `12345` (match) and `52.100`, `52.1`, `52`, `0`, `0123` (no match); the Number_Hypothesis selection on today's Contract and its exit-2 cases; and the PL6 classification counts of Requirement 5.5 on today's evidence.
5. THE Pulse test suite SHALL include a unit test asserting that no Replay_Capture on today's evidence has a served timestamp earlier than 2008, since F20 records that pre-2008 servers ignored the requested range.
6. THE Pulse test suite SHALL include tests for the exit codes of Requirement 1 (preflight exit 2 cases, a failing Mutant_Server giving 1, a Flatline from a Target that never answers giving 1 with a Pulse_Record whose every Property has Status `not_run`) and for the Remote_Target donor mismatch of Requirement 2.4.
7. THE Pulse test suite SHALL pass in the default `-m 'not live'` run with no network connection other than to 127.0.0.1 and no Wayback request, and every test that contacts a deployed Remote_Target SHALL carry `@pytest.mark.live`.

## Deferred

- Numbers and completeness checks for aggregated intervals `g=w`, `g=m` and dividends `g=v` (PL7 checks only shape, order and range of a 200).
- Assertions about day clamping (`b=31` in a 30-day month) and about end month 12 beyond the PL3 example.
- Host-header variation per dead hostname (Gen 1.1–1.3 are covered by PL6 replays from all 3 hosts and by Haunt).
- Replaying archived 404 captures as error evidence.

## Resolved decisions

- PL6 compares every qualifying capture with one rule (served dates up to the archived newest date equal the archived dates), excludes Self_Captures, and needs at least 5 Replay_Captures; fewer gives a Gap (5.2–5.4). Dates only, because Adj Close values change with later dividends and splits.
- The Yahoo_Number_Pattern is hard-coded and chosen by the Contract hypothesis name `yahoo` (3.4).
- No Unfit_Capture filter; the citation is the Autopsy glossary, not F20 (5.6, 8.5).
- Generators use months 0 to 11 and real days; end month 12 is one explicit example that passes under either reading (3.7, 4.4).
- PL8 is a Gap while the revenant answers 404 to lowercase symbols; PL5 excludes Lowercase_Variants (4.6, 6.5–6.8).
- PL5 always sends `g=d`; an empty range for a known symbol expects that symbol's Donor_Header_Value (4.1, 4.6).
- Content types compare by Media_Type only (glossary).
- Flatline exits 1 and still writes the Pulse_Record; exit 2 is reserved for preflight and the Remote_Target donor mismatch (1.3, 2.4, 2.5).
- `structure.md` says `crypt/<slug>/` holds "pulse tests"; Pulse code lives in `revenant/pulse/` and `tests/pulse/`, and `crypt/<slug>/` gets only `pulse.json`. The design proposes the one-line steering change; this spec does not edit steering.
- Haunt's tasks also touch `revenant/cli.py` and `pyproject.toml`; Pulse's edits there stay additive (1.7).
- Mutant outcomes list PL6 as an expected co-failure for `oldest_first` and `one_indexed_months`, because both defects change every replayed response; `dropped_row` drops an AAPL row, and AAPL has no Replay_Capture, so PL6 still passes (8.2).

## Open items

1. Confirm that Hypothesis's `@seed` with `database=None` yields the same request sequence across runs when called as a library (7.2); the design must verify this before relying on it.
