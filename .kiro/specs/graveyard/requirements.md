# Requirements Document

## Introduction

The graveyard is Revenant's public demo page and the first thing judges see. One FastAPI app
(`revenant/api/app.py`) serves three things from one origin: the built React page, a JSON
summary of the committed outputs for `yahoo-finance-ichart` (`/api/graveyard`), and the revenant
itself at the root path, so the dead Yahoo URL works with only scheme and host changed. The page
tells the five-stage story with real numbers, draws the pulse check as a heart monitor, shows the
gaps honestly, lets a visitor call the revenant, and shows the DEAD and ALIVE victim runs side by
side. The page presents committed files only; it computes nothing new. The whole thing ships as
one Docker container and must be finished on 2026-12-01.

## Glossary

- **Repository_Root**: the directory named by the `REVENANT_ROOT` environment variable when it is
  set, else the parent directory of the `revenant` package. The Graveyard_App resolves `web/dist/`
  and `crypt/yahoo-finance-ichart/` under Repository_Root.
- **Graveyard_App**: the FastAPI instance `app` defined in `revenant/api/app.py`.
- **Graveyard_Page**: the React + Vite + TypeScript + Tailwind single page built from `web/` into
  `web/dist/`, served by the Graveyard_App at `/`.
- **Graveyard_Document**: the Pydantic v2 model returned by build_graveyard and served as JSON at
  `/api/graveyard`.
- **build_graveyard**: the pure function `build_graveyard(root: Path) -> Graveyard_Document` that
  reads committed files under the directory `root` and nothing else.
- **Revenant_Server**: the FastAPI app `app` defined in `crypt/yahoo-finance-ichart/server.py`,
  written by Kiro CLI and never hand-edited.
- **UI_Route**: the path `/`, the path `/api/graveyard`, or any path that Requirement 1.4 serves
  from `web/dist/`.
- **Victim_Log**: one JSON run log in `victims/ystockquote/evidence/`. The **Alive_Log** is the file
  named by `victim_log` in `crypt/yahoo-finance-ichart/haunt.json`. The **Dead_Log** is the
  `*-dead.json` file whose filename sorts last.
- **Dead_URL**: `http://ichart.yahoo.com/table.csv?` followed by a Try_Query.
- **Live_URL**: the Graveyard_Page origin (scheme and host) followed by `/table.csv?` and the same
  Try_Query.
- **Try_Query**: `s=<symbol>&a=<start month - 1>&b=<start day>&c=<start year>&d=<end month - 1>&e=<end day>&f=<end year>&g=d&ignore=.csv`,
  with integers written without leading zeros and `^` in the symbol written as `%5E`.
- **Beat**: one entry `{property, status_code, ms}` of the `beats` list in
  `crypt/yahoo-finance-ichart/pulse.json`; `status_code` is an integer or null.
- **Pulse_Check**: the existing command `revenant pulse <slug> --url <url> --examples <n>`.
- **Container_Image**: the image built from the repository `Dockerfile`.
- **Graveyard_Tests**: new pytest tests under `tests/api/` that use FastAPI `TestClient` and no
  network.
- **Design_Reference**: `docs/design/graveyard-redesign.html` and its two screenshots
  `docs/design/graveyard-redesign-desktop.png` and `docs/design/graveyard-redesign-360.png`, the
  visual source of truth for layout, spacing, colours, type, icons and motion. Where the
  Design_Reference disagrees with a criterion, the criterion wins.

## Requirements

### Requirement 1: One app for page, data and revenant

**User Story:** As a judge, I want the demo page, its data and the resurrected API on one origin, so that the dead URL works with only the scheme and host changed.

#### Acceptance Criteria

1. THE Graveyard_App SHALL be importable as `revenant.api.app:app` and SHALL be created with `docs_url=None`, `redoc_url=None` and `openapi_url=None`, so that `/docs`, `/redoc` and `/openapi.json` are not UI_Routes and reach the Revenant_Server as in criterion 7.
2. WHEN a GET request for `/api/graveyard` is received, THE Graveyard_App SHALL respond with status 200, content type `application/json`, and a body equal to the JSON serialization of the Graveyard_Document that build_graveyard returns for Repository_Root, whichever directory the process was started from.
3. WHILE `web/dist/index.html` exists, WHEN a GET request for `/` is received, THE Graveyard_App SHALL respond with status 200, content type `text/html`, and a body byte-for-byte equal to `web/dist/index.html`.
4. WHILE `web/dist/` exists, WHEN a GET request for `/<p>` is received, THE Graveyard_App SHALL respond with status 200 and a body byte-for-byte equal to `web/dist/<p>` only if `<p>`, after decoding percent-escapes (such as `%2e%2e`), reading backslashes as `/` and resolving `..`, names a regular file inside `web/dist/`; any other such request is not a UI_Route and goes to the Revenant_Server as in criterion 7.
5. WHILE `web/dist/index.html` is absent, WHEN a GET request for `/` is received, THE Graveyard_App SHALL respond with status 200, content type `text/html`, and a body that contains the text `yahoo-finance-ichart` and a link whose target is `/api/graveyard`.
6. THE Graveyard_App SHALL load `crypt/yahoo-finance-ichart/server.py` from its file path into the Graveyard_App's own process as the Revenant_Server, and SHALL NOT write to that file.
7. WHEN a request for a path that is not a UI_Route is received, THE Graveyard_App SHALL return the same status code, `Content-Type`, `X-Revenant-Donor` header and body bytes that the Revenant_Server returns for the same method, path and query.
8. THE Graveyard_Tests SHALL verify criterion 7 by checking that all four items (status code, `Content-Type`, `X-Revenant-Donor`, body bytes) from the Graveyard_App equal those from the Revenant_Server's own app for three GET requests: the demo query `/table.csv?s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv`, the same query with `s=ZZZZ`, and the same query with `g=w`.
9. THE Graveyard_Tests SHALL verify every condition in criterion 5 with `web/dist/` absent.
10. THE Graveyard_Tests SHALL verify, with `web/dist/` present, that the bodies returned for GET `/../pyproject.toml` and GET `/%2e%2e/pyproject.toml`, each sent as a raw, unnormalized request path, differ from the bytes of `pyproject.toml`.
11. THE Graveyard_Tests SHALL verify that, with `REVENANT_ROOT` set to a temporary copy of the files named in Requirement 2.1 and of `crypt/yahoo-finance-ichart/`, in which the tombstone `name` has been changed, GET `/api/graveyard` returns the Graveyard_Document that build_graveyard builds from that copy, including the changed `name`.
12. WHEN a HEAD request for `/` or `/api/graveyard` is received, THE Graveyard_App SHALL respond with the same status code and `Content-Type` as a GET request for that path, and an empty body. HEAD requests for files under `web/dist/` SHALL keep being answered as in criterion 4, and every other HEAD request SHALL reach the Revenant_Server unchanged as in criterion 7 (for `/table.csv` that is whatever the Revenant_Server returns, 405 today); THE Graveyard_App SHALL NOT add HEAD handling to the Revenant_Server.
13. THE Graveyard_Tests SHALL verify criterion 12 for HEAD `/` with `web/dist/` present and with it absent, for HEAD `/api/graveyard`, and for HEAD on a file in `web/dist/`, and SHALL verify that HEAD `/table.csv?s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv` from the Graveyard_App has the same status code, `Content-Type`, `X-Revenant-Donor` and body as from the Revenant_Server's own app.

### Requirement 2: Graveyard_Document from committed files, with a privacy whitelist

**User Story:** As a judge, I want every number on the page to come from a committed file, so that the demo is honest; as the author, I want no local or personal data on a public page.

#### Acceptance Criteria

1. THE build_graveyard SHALL read only these files under `root`, and no other file or network resource: `tombstones/yahoo-finance-ichart.toml`, `evidence/yahoo-finance-ichart/index.json`, `crypt/yahoo-finance-ichart/contract.json`, `crypt/yahoo-finance-ichart/reanimate.json`, `crypt/yahoo-finance-ichart/pulse.json`, `crypt/yahoo-finance-ichart/haunt.json`, `crypt/yahoo-finance-ichart/donor/index.json`, the Alive_Log, and the Dead_Log.
2. THE build_graveyard SHALL copy `name`, `died`, `hosts`, `donor_symbols` and `donor_cover` from the tombstone into the Graveyard_Document with values and list order unchanged.
3. THE build_graveyard SHALL set the Exhume figures from all entries of the evidence index: total entries (160), distinct hosts (3), counts by `kind` (150 data, 10 error), count per host (ichart.yahoo.com 54, ichart.finance.yahoo.com 53, real-chart.finance.yahoo.com 53), and the oldest and newest `served_timestamp` as `YYYY-MM-DD` taken from its first 8 digits (2004-06-09 and 2017-03-19).
4. THE build_graveyard SHALL set the Autopsy figures from `contract.json`: the number of parameters with `documented` true (9), and a quirk list that holds, in this order, each label whose condition is true and no other label: "months are 0-indexed" if `months.indexing` is `"0-indexed"`; "rows newest first" if `row_order.descending.count` is above 0 and `row_order.ascending.count` is 0; "trailing server comment line" if `comments.total` is above 0; "header-only body is valid" if `header_only.count` is above 0.
5. THE build_graveyard SHALL set the Reanimate figures from `reanimate.json`: `kiro_version` unchanged ("kiro-cli 3.6.2"), build seconds as the whole seconds from `started_at` to `ended_at` rounded down (34), the count of checks with result `pass` (3), the total count of checks (3), and the check names sorted alphabetically (demo, unknown_symbol, weekly).
6. THE build_graveyard SHALL copy from `pulse.json` the `overall` verdict, the `gaps` list, the `id`, `title` and `status` of each property in file order (PL1 to PL8), the PL6 `replay.text`, and the Beats in file order, all keys and values unchanged: the first 300 Beats, or every Beat if the file holds fewer than 300.
7. THE build_graveyard SHALL copy `status` from `haunt.json`, and `first_date` and `last_date` of each symbol in `donor/index.json`, with values unchanged.
8. THE build_graveyard SHALL copy from each of the Alive_Log and the Dead_Log only `status`, `call`, `library`, `library_unmodified`, `rows`, `sample`, the text of `error` up to its first line break, and `ran_at_utc`, and SHALL set a field to null when that log lacks it.
9. THE build_graveyard SHALL exclude from the Graveyard_Document every field not named in criteria 2 to 8, including file paths, `traceback`, `platform`, `python`, `http_proxy`, `library_sha256`, `urls_called`, `victim_log` and `replay_keys`.
10. IF a file named in criterion 1 is missing or cannot be parsed, or `haunt.json` has no `victim_log`, or no file matching `*-dead.json` exists in `victims/ystockquote/evidence/`, THEN THE build_graveyard SHALL raise an error whose message names the missing or unparseable file by its path relative to `root`, and SHALL return no Graveyard_Document.
11. THE Graveyard_Tests SHALL verify that the Graveyard_Document holds the expected values stated in criteria 2 to 7 when built from the committed files.
12. THE Graveyard_Tests SHALL verify that no key or string value, at any nesting depth of the `/api/graveyard` response, contains `Users` or `:\`, or contains `traceback` in any letter case.

### Requirement 3: The story sections

**User Story:** As a judge, I want the page to introduce Revenant and tell the resurrection story from tombstone to proof, so that I understand what Revenant did, and how Kiro built it, within one scroll.

#### Acceptance Criteria

1. WHEN the Graveyard_Page loads, THE Graveyard_Page SHALL request `/api/graveyard` exactly once and render these sections in this order: sticky nav; hero (wordmark kicker, headline, sub-copy, calls to action, status card, host chips and tombstone scene); stats strip; ritual (the five stages); pulse (heart monitor, property list and honest-gaps callout); Try it; proof; Kiro section; footer.
2. IF the `/api/graveyard` request fails with a network error or returns a status other than 200, THEN THE Graveyard_Page SHALL show the sticky nav, the hero kicker and headline, and, in place of every other section, a message containing the HTTP status code or the network error message.
3. THE Graveyard_Page SHALL show in the sticky nav the wordmark "REVENANT" with a small tombstone mark, anchor links "Ritual", "Pulse", "Try it", "Proof" and "Kiro" to their sections, and a link "GitHub ↗" to `https://github.com/Manthan-1610/revenant`; WHILE the viewport is narrower than 768 px, THE sticky nav SHALL show only the wordmark and the GitHub link.
4. THE Graveyard_Page SHALL show on the hero tombstone "R.I.P.", the tombstone `name`, "<exhume oldest> — <tombstone died>" and the fixed epitaph "Here lies table.csv. It returned rows, newest first.", and SHALL show beside it one host chip per tombstone host in tombstone order with the host struck through, plus a chip "archived <exhume oldest> → <exhume newest>".
5. WHILE the Graveyard_Document Haunt `status` is `alive` and the Alive_Log `status` is `ALIVE`, THE Graveyard_Page SHALL show in the hero status card (a card with a 12 px corner radius, not a pill) a pulsing green dot, the text "ALIVE again", the sentence "The unmodified <Alive_Log library> client got <Alive_Log rows> rows back from <first tombstone host>.", where the word "unmodified " appears only when the Alive_Log `library_unmodified` is true, and a link "Try it ↓" whose target is the Try it section.
6. IF the Graveyard_Document Haunt `status` is not `alive` or the Alive_Log `status` is not `ALIVE`, THEN THE Graveyard_Page SHALL show in the hero status card the Haunt `status` text in amber, with no dot and no "ALIVE again" text.
7. THE Graveyard_Page SHALL show the stages Exhume, Autopsy, Reanimate, Pulse and Haunt as a timeline in that order. Each stage SHALL show these Graveyard_Document figures: Exhume, total captures and distinct hosts; Autopsy, the documented parameter count and each quirk text; Reanimate, the Kiro version, build seconds, and checks passed as "<passed> of <total>"; Pulse, the ids of properties with status `pass`, with each run of two or more consecutively numbered ids shown as a range such as "PL1–PL6", followed by the PL6 replay text; Haunt, Dead_Log `status` → Alive_Log `status`, followed by "library unmodified" only when the Alive_Log `library_unmodified` is true. Each stage card SHALL show, above its figures, this fixed verb phrase: Exhume "dug up archived responses from the Wayback Machine"; Autopsy "inferred the contract and its quirks"; Reanimate "Kiro CLI rebuilt the server, headless"; Pulse "property-based tests against an independent oracle"; Haunt "the old client, pointed back at the dead hostname". Each stage card SHALL show the Design_Reference's inline SVG icon for its stage (shovel, scalpel, bolt, heartbeat, ghost).
8. WHILE the viewport is at least 1024 px wide, THE Graveyard_Page SHALL draw the Design_Reference's gradient connector line between consecutive stage cards.
9. THE Graveyard_Page SHALL draw the heart monitor as one continuous SVG trace on a flat baseline with, for each Beat in Beat order, a narrow sharp spike: upward in green for `status_code` 200, downward in amber for any other integer `status_code`, and no spike (baseline only) for a null `status_code`. The amber spikes SHALL be part of the same line or of a second path aligned to it.
10. THE Graveyard_Page SHALL space Beats at a fixed horizontal step of at least 10 px, so that the heart monitor SVG is as wide as the number of Beats times the step, and SHALL scroll the heart monitor box horizontally inside itself whenever the SVG is wider than that box.
11. THE Graveyard_Page SHALL draw a faint ECG-paper grid behind the heart monitor trace and a soft glow on the green stroke only.
12. THE Graveyard_Page SHALL show in the heart monitor header, in green monospace text, with the count and codes of non-200 Beats (cother and codes) in amber, a readout "<n> requests · <c200> × 200 · <cother> × <codes> · <pulse summary> pass", where n is the number of Beats, c200 the number of Beats with `status_code` 200, cother the number of Beats with any other integer `status_code`, codes those distinct codes in ascending order joined by ", ", and pulse summary the passing-ids text of the Pulse stage from criterion 7 (such as "PL1–PL6"); the "<cother> × <codes> · " part SHALL be left out when cother is 0. With the committed data the readout is "300 requests · 243 × 200 · 57 × 404 · PL1–PL6 pass".
13. THE Graveyard_Page SHALL list in the pulse section every property in the Graveyard_Document, in document order, each with its id, its title, and a badge whose text is the property's `status` value (letter case may change only through CSS).
14. THE Graveyard_Page SHALL show, in an "Honest gaps" callout inside the pulse section, each id in the Graveyard_Document `gaps` list with a fixed caption: PL7 "weekly and monthly intervals (g=w, g=m) not resurrected", PL8 "lowercase symbols return 404; the dead API accepted them", and the property title for any other gap id.
15. THE Graveyard_Page SHALL show the Dead_Log and the Alive_Log next to each other on viewports at least 768 px wide, and stacked with the Dead_Log first on narrower viewports. Each log SHALL show its fields under these labels: Status (`status`), Call (`call`), Library (`library`), Library unmodified (`library_unmodified`), Rows returned (`rows`), Error (`error`), Ran at (UTC) (`ran_at_utc`); true and false SHALL be shown as "yes" and "no", and a null field as "—". The proof cards SHALL follow the Design_Reference layout: a DEAD card, a bolt connector labelled "REVENANT", and an ALIVE card with a green glow; WHILE the viewport is narrower than 768 px they SHALL stack and only the bolt icon SHALL rotate, never its label.
16. THE Graveyard_Page SHALL show the Dead_Log `status` text in amber and the Alive_Log `status` text in green, and SHALL allow the `call` text to break only directly after each comma and directly after each "." that comes before the first "(" (a `<wbr>` at each such point, for example after "ystockquote."), never inside a word.
17. THE Graveyard_Page SHALL show the Alive_Log `sample` as a table with one row per date in `sample` order and one column per price field (Open, High, Low, Close, Volume, Adj Close), showing each value exactly as it appears in the Graveyard_Document.
18. THE Graveyard_Page SHALL show, before the footer, a Kiro section headed "How Kiro raised the dead" with four cards: "Spec-driven stages" with "Stages specified in `.kiro/specs`: exhume, autopsy, reanimate, haunt, pulse, graveyard."; "Steering" with "Steering docs in `.kiro/steering`."; "Agent hooks" with "Hooks in `.kiro/hooks` re-run a stage's tests when its code is saved and re-hash the evidence when it changes."; and "Headless rebuild" with "The Reanimate stage built headless by <Reanimate kiro_version> in <build seconds> s.", plus a link to `https://github.com/Manthan-1610/revenant/tree/main/.kiro/specs`. THE Kiro section SHALL use text only, with no Kiro logo or other trademarked artwork.
19. THE Graveyard_Page SHALL show a footer with "REVENANT · Built with Kiro for Kiroween 2026", a link "Kiro specs" to `https://github.com/Manthan-1610/revenant/tree/main/.kiro/specs`, and a link "Source on GitHub" to `https://github.com/Manthan-1610/revenant`.
20. THE Graveyard_Page SHALL show in the hero the kicker "Kiroween 2026 · Resurrection", one `h1` "A dead API, back from the grave." with "back from the grave." in green, the sub-copy "Revenant dug up <exhume captures> Wayback Machine captures of Yahoo Finance's CSV API, killed in <first 4 characters of tombstone died>, rebuilt it with Kiro, and proved it with property-based tests. A 2013 client works again, unmodified." where ", unmodified" is shown only when the Alive_Log `library_unmodified` is true (the sentence then ends "works again."), and two links: "Call the resurrected API →" to the Try it section and "How Kiro built it" to the Kiro section.
21. THE Graveyard_Page SHALL show a stats strip with four figures: "<exhume captures>" with "archived responses exhumed from <exhume hosts> hosts"; "<documented parameters> + <quirk count> quirks" with "parameters recovered by autopsy"; "<build seconds> s" with "headless rebuild by <kiro_version>"; and "<N> / <T>" with "archived responses replayed exactly", where N and T come from the PL6 replay text of the form "replayed N of T".
22. IF the PL6 replay text does not match "replayed N of T", THEN THE stats strip SHALL show the replay text unchanged in place of "<N> / <T>".
23. THE Graveyard_Page SHALL show each of the ritual, pulse, Try it, proof and Kiro sections with a kicker, an `h2` heading and, except the Kiro section, a lead line, using this fixed copy: ritual "The ritual" / "Five stages, from grave to pulse" / "Every number below comes from a file committed in the repository."; pulse "Vital signs" / "The pulse check" / "<n> requests from Hypothesis, judged against an oracle built from the archive. Green spikes are 200s; orange ones are the honest <codes>s." (n = number of Beats; codes = the distinct non-200 integer codes in ascending order joined by ", "; the sentence after "200s" is left out, ending "200s.", when there are none); Try it "Séance" / "Call the resurrected API" / "The old URL shape, unchanged. Only the scheme and host differ from the dead one."; proof "Proof of life" / "Same client. Before and after." / "<Alive_Log library> from 2013, byte-for-byte unmodified, run once against the dead hostname and once through Revenant." (", byte-for-byte unmodified" only when `library_unmodified` is true); Kiro "Built with Kiro" / "How Kiro raised the dead" (the heading in criterion 18), with no lead line. The proof cards SHALL be titled "Before Revenant" and "After Revenant".
24. THE Graveyard_Page SHALL show one `h1` only, `h2` for section headings and `h3` for card titles; SHALL mark every decorative SVG `aria-hidden="true"`; and SHALL give every icon-only control an `aria-label`.

### Requirement 4: Try it

**User Story:** As a judge, I want to call the resurrected API from the page, so that I see raw CSV come back from the old URL shape.

#### Acceptance Criteria

1. THE Graveyard_Page SHALL offer a symbol select holding the tombstone `donor_symbols` in tombstone order, with the first symbol selected by default.
2. THE Graveyard_Page SHALL set the earliest selectable value of both the start and end date inputs to the selected symbol's `first_date` and the latest selectable value to its `last_date`, and SHALL default the start date to the first `donor_cover` date and the end date to the second `donor_cover` date, each clamped into the first symbol's coverage.
3. WHEN the selected symbol changes, THE Graveyard_Page SHALL replace any start or end date earlier than the new symbol's `first_date` with that `first_date`, replace any date later than its `last_date` with that `last_date`, and leave dates inside that range unchanged.
4. WHEN the symbol, start date or end date changes, THE Graveyard_Page SHALL rebuild the Try_Query from the current inputs and show the Dead_URL and the Live_URL, both built from that Try_Query, visible together in the Try it section.
5. WHEN the visitor presses Send, THE Graveyard_Page SHALL send a GET request to the Live_URL and show the HTTP status code and the response body text exactly as received, for 2xx and non-2xx responses alike. THE Graveyard_Page SHALL show the body as plain text, never rendered as HTML (the 404 body is `error-404.html`), inside a box with its own maximum height and its own scroll.
6. IF the Send request ends without an HTTP response (network error), THEN THE Graveyard_Page SHALL show the error message in place of the response body, show no status code, and replace any result from an earlier Send.
7. THE Graveyard_Page SHALL show the line `curl "<Live_URL>"` for the current Live_URL, with a button that copies exactly that line to the clipboard.
8. WHEN the Graveyard_Page loads and no input has been changed, THE Graveyard_Page SHALL show the Try_Query `s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv`.

### Requirement 5: Look and behaviour

**User Story:** As a judge watching on a laptop or a phone, I want a striking page that stays readable and calm, so that the demo works on any screen.

#### Acceptance Criteria

1. THE Graveyard_Page SHALL use background #07060c, surfaces #0d0a16 and #13101d, text #ece9f5, muted text #a49fb6, and faint text #8e88a6, each with a contrast ratio of at least 4.5:1 against every one of those backgrounds, and exactly three accent colours: ghost purple #a78bfa, only for the kicker text, icons, the nav mark's outline, links and focus rings; ectoplasm green #4ade80, only for ALIVE text, status dots, pass badges, the heart monitor trace for Beats with `status_code` 200, the monitor readout, primary buttons, the `h1` highlight, the tombstone crack, the nav mark's cross (and the favicon's), the Live_URL label, and the Try it status line for a 2xx response; and pumpkin #f59e0b, only for gap badges, the downward spikes and readout counts for Beats with any other integer `status_code`, the DEAD tag and Dead_Log `status` text, the Dead_URL label and strike line, the Try it status line for a non-2xx response, the non-alive status-card status (Requirement 3.6) and the honest-gaps callout. Translucent tints of these three accents MAY be used for decorative backgrounds, borders, gradients, glows and the faint ECG-paper grid. Neutral decorative colours taken from the Design_Reference are not accents and MAY be used: star white, the moon's lavender-grey gradient, the tombstone's stone greys and engraving colour, and the honest-gaps callout's cream text #e8dcc4.
2. WHILE the viewport is any width from 360 px to 1920 px, THE Graveyard_Page SHALL fit without horizontal page scroll. URLs, the curl line, CSV bodies and the heart monitor SHALL wrap or scroll inside their own boxes, and where a `call` segment between commas is wider than its box, that box SHALL scroll horizontally inside itself rather than the page.
3. WHILE the visitor has no reduced-motion preference, THE Graveyard_Page SHALL run the fog drift, pulse the status dots, draw the heart monitor trace with a single left-to-right sweep that runs once, lift cards on hover, and scroll smoothly to in-page anchors.
4. WHILE the visitor prefers reduced motion, THE Graveyard_Page SHALL run none of the motion in criterion 3: the fog and dots are static, cards do not move on hover, anchor jumps are instant, and the heart monitor trace is drawn complete and static.
5. THE Graveyard_Page SHALL send network requests only to its own origin, with no third-party scripts, fonts, images or analytics.
6. THE Graveyard_Page SHALL render the wordmark, headings and tombstone in Cinzel (700, 900), body text in Inter (400 to 700, plus 500 italic for the epitaph) and code in JetBrains Mono (400, 600), bundled from exact-pinned `@fontsource` packages that import only the latin subset of each weight used, with no Google Fonts link.
7. THE Graveyard_Page SHALL ship a `web/dist/index.html` containing `<title>Revenant: the Yahoo Finance API, resurrected</title>`, a `<meta name="description">` tag, `og:title` and `og:description` meta tags, and a favicon link to an SVG file bundled in `web/dist/` and served from the same origin; the favicon SHALL be the nav mark as SVG: a purple tombstone outline with a green cross.
8. THE Graveyard_Page SHALL set body text to 16 px on viewports at least 768 px wide and 15 px below, `h2` headings in Cinzel at `clamp(26px, 3.2vw, 36px)`, and 72 px between sections on viewports at least 768 px wide and 48 px below.
9. THE Graveyard_Page SHALL show a visible purple focus ring on every focusable element when it receives keyboard focus.
10. THE Graveyard_Page SHALL keep each anchor target visible below the sticky nav when the visitor jumps to it.

### Requirement 6: Container and acceptance

**User Story:** As the author, I want one container that runs anywhere and a pulse check against the deployed app, so that the public demo is the same revenant that passed its tests.

#### Acceptance Criteria

1. THE Container_Image SHALL be built in two stages: a `node:22` stage that runs `npm ci` and `npm run build` in `web/`, and a `python:3.12-slim` stage whose start command is `uvicorn revenant.api.app:app --host 0.0.0.0 --port ${PORT:-8000}`, with `${PORT:-8000}` expanded at container start.
2. THE Container_Image SHALL contain no files beyond the `python:3.12-slim` base image, the installed Python dependencies, `web/dist/` from the node stage, and these project files: `revenant/`, `pyproject.toml`, `constraints.txt`, `tombstones/`, `evidence/yahoo-finance-ichart/index.json`, exactly the files `server.py`, `donor/`, `error-404.html`, `contract.json`, `pulse.json`, `reanimate.json` and `haunt.json` from `crypt/yahoo-finance-ichart/`, and `victims/*/evidence/*.json`. A `.dockerignore` SHALL enforce this by excluding `.venv/`, `victims/*/.venv/`, `web/node_modules/`, `.git/` and capture bodies (every file under `evidence/<slug>/<host>/`).
3. THE Container_Image SHALL set the `REVENANT_ROOT` environment variable to the directory into which it copies the project files.
4. WHEN the Container_Image is started, THE Graveyard_App SHALL, within 30 seconds and on the port given by `PORT` (8000 if `PORT` is unset), answer GET `/api/graveyard` with status 200, and answer GET `/table.csv?s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv` with status 200 and a Content-Type whose media type is `text/csv` (a charset parameter is allowed).
5. WHEN the Pulse_Check `revenant pulse yahoo-finance-ichart --url http://127.0.0.1:<port> --examples 20` runs from a repository checkout outside the Container_Image, against the Graveyard_App served by uvicorn on a free local port, with the working directory set to a temporary copy of `tombstones/`, `evidence/` (including capture bodies, which PL6 replays) and `crypt/`, THE Pulse_Check SHALL exit 0, and the `crypt/yahoo-finance-ichart/pulse.json` it writes in that temporary directory SHALL record PL1 to PL6 as pass and PL7 and PL8 as gap.
6. WHEN the run in criterion 5 ends, whatever its exit code, THE Pulse_Check SHALL have left the committed `crypt/yahoo-finance-ichart/pulse.json` in the repository checkout byte-identical to its content before the run.

## Out of scope / constraints

These are constraints on the work, not requirements.

- Never edit `crypt/*/server.py`, `evidence/`, `victims/` or `.kiro/steering/`.
- Do not change the behaviour of `revenant/pulse`, `revenant/haunt` or `revenant/reanimate`; the
  Graveyard_App may import them only.
- `web/` pins exact dependency versions (no `^` or `~`) and commits `package-lock.json`.
  `web/node_modules/` and `web/dist/` stay gitignored.
- No frontend unit tests. The frontend check is `npm run build` (tsc + vite).
- Graveyard_Tests (pytest, TestClient, no network) add at most 15 s to the default pytest run.
  The Requirement 6.5 Pulse_Check run is a manual acceptance step, outside the default run; it
  needs the full `evidence/` (capture bodies) because PL6 replays archived captures.
- Only the Revenant_Server sets `X-Revenant-Donor`; UI_Routes do not add it.
- Host-agnostic deploy: no provider config files (no `fly.toml`, `render.yaml`, `vercel.json` or
  similar).
- Cut rule: if the React + Vite build is not working by 12:00 PT on 2026-12-01, replace `web/` with
  one static HTML page plus inline JS that reads `/api/graveyard`. All requirements stay unchanged.
