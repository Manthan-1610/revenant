# Implementation Plan: Graveyard

## Overview

Python 3.12 backend plus a React + Vite + TypeScript + Tailwind v4 page, following `design.md`. Task 1 writes the
pure `build_graveyard` and its whitelisted models (`revenant/api/graveyard.py`). Task 2 writes the one FastAPI app
(`revenant/api/app.py`) that serves `/api/graveyard`, `/`, files from `web/dist/`, and falls through to the
unmodified revenant. Tasks 3 to 5 build the page in `web/`. Task 6 ships the two-stage Docker image. Task 7 runs
the design's acceptance procedure and the final checks. Everything is finished on 2026-12-01.

**CUT RULE:** If the React + Vite build (`npm run build`) is not working by 12:00 PT on 2026-12-01, replace
`web/` with one static HTML page plus inline JS that reads `/api/graveyard`. Requirements 1–6 stay the same.

**Execution rules (every task):**
- Each task ends with one commit `graveyard: task N - <title>`. Stage files by name; never `git add -A` or
  `git add .`. If a task changes no file (task 7 when everything passes), make no commit and say so in the report.
- Before each commit run `.venv\Scripts\ruff check .`, then `.venv\Scripts\ruff format --check <files>` on only
  the Python files this task created or changed, listed by name (never `.`: 7 existing Pulse and Haunt test
  files already fail it; do not reformat them), and `.venv\Scripts\python -m pytest` (default selection,
  `-m 'not live'`); all must pass.
- Never edit `crypt/*/server.py`, `evidence/`, `victims/` or `.kiro/steering/`. Do not change the behaviour of
  `revenant/pulse`, `revenant/haunt` or `revenant/reanimate`; import them only.
- `web/` dependencies are pinned exact (`npm install --save-exact`, no `^` or `~`); `web/package-lock.json` is
  committed; `web/node_modules/` and `web/dist/` stay gitignored (already in `.gitignore`).
- New pytest tests live in `tests/api/` (with `tests/api/__init__.py`), use FastAPI `TestClient`, touch no
  network, and add at most 15 s to the default pytest run.
- Each property test carries the comment `# Feature: graveyard, Property N: <text>`. Properties 1 and 2 use
  `@settings(max_examples=100)`; Property 3 uses `max_examples=50, deadline=None`.
- No frontend unit tests: the frontend check is `npm run build` (tsc + vite), run in `web/`.
- If a test fails twice, stop and report instead of trying again.

## Tasks

- [x] 1. Write `build_graveyard` and the Graveyard_Document models
  - [x] 1.1 Write `revenant/api/graveyard.py`
    - Models per design Data Models (`Graveyard`, its seven parts, `VictimLogView`), all
      `ConfigDict(extra="forbid", frozen=True)`; no field for paths, `traceback`, `platform`, `python`,
      `http_proxy`, `library_sha256`, `urls_called`, `victim_log` or `replay_keys`
    - `GraveyardError(path_rel, reason)` whose message names the root-relative path; `_load(root, rel, parser)`
      turning `OSError`, decode errors, `KeyError` and `ValidationError` into it; raise it for a missing
      `victim_log` or no `victims/ystockquote/evidence/*-dead.json`
    - `victim_log_view(raw)`: the eight whitelisted keys, absent ones None, `error` cut at its first line break
    - `build_graveyard(root)`: reads only the nine Req 2.1 files; tombstone via `tomllib`; Exhume counts and
      `served_timestamp[:8]` dates; Autopsy documented count and quirks in the fixed order; Reanimate
      `int((ended_at - started_at).total_seconds())` and sorted check names; Pulse fields in file order with
      `beats[:300]`; Haunt `status`; donor `first_date`/`last_date`; Alive_Log from `haunt["victim_log"]`, Dead_Log
      the last sorted `*-dead.json`
    - Leave `revenant/api/__init__.py` empty unless an export is needed
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10_
  - [x] 1.2 Write property test for Property 2 in `tests/api/test_graveyard.py`
    - Create `tests/api/__init__.py`
    - **Property 2: Victim log whitelist**: for any victim-log dict with arbitrary extra keys and a multi-line
      `error`, `victim_log_view` gives exactly the eight whitelisted keys (absent ones None) and its `error` holds
      no `\n` or `\r`
    - **Validates: Requirements 2.8, 2.9**
  - [x] 1.3 Write example tests in `tests/api/test_graveyard.py`
    - Values from the committed files (Req 2.11): tombstone fields and order; 160 captures, 3 hosts,
      150 data / 10 error, per host 54 / 53 / 53, oldest 2004-06-09, newest 2017-03-19; 9 documented parameters
      and the four quirks in order; `kiro-cli 3.6.2`, 34 s, 3 of 3, checks `demo, unknown_symbol, weekly`;
      PL1–PL8 ids in order, `overall`, `gaps`, PL6 replay text, at most 300 Beats in file order; Haunt status;
      donor dates
    - Errors (Req 2.10): in a `tmp_path` copy of the Req 2.1 files, delete or corrupt each one in turn and assert
      `GraveyardError` whose message contains that file's root-relative path; also no `victim_log` and no
      `*-dead.json`
    - Privacy scan helper (Req 2.12) on `build_graveyard(root).model_dump(mode="json")`: no key or string value at
      any depth contains `Users` or `:\`, or `traceback` in any letter case; task 2.4 reuses the helper on the
      `/api/graveyard` response
    - _Requirements: 2.10, 2.11, 2.12_

- [x] 2. Write the Graveyard_App (`revenant/api/app.py`)
  - [x] 2.1 Write `revenant/api/app.py`
    - `resolve_root()`: `REVENANT_ROOT` else `Path(revenant.__file__).parent.parent`
    - `load_revenant(root)`: read `crypt/yahoo-finance-ichart/server.py` bytes, `compile(..., str(path), "exec")`,
      `exec` into a fresh `types.ModuleType("revenant_crypt_yahoo_finance_ichart")` with `__file__` set to the real
      path; return `module.app`; no import machinery, no file writes
    - `dist_file(dist, path)`: `unquote`, `\` → `/`, strip leading `/`, resolve; return the path only if inside
      `dist.resolve()` and a regular file, else None
    - `DistOrRevenant`: for `http` GET/HEAD, serve `FileResponse` only when `dist_file` hits on both
      `scope["path"]` and `scope["raw_path"].decode("latin-1")`; everything else (misses, other methods,
      `lifespan`) goes to the revenant untouched
    - `create_app(root)`: build the document once (a `GraveyardError` fails startup);
      `FastAPI(docs_url=None, redoc_url=None, openapi_url=None)`; GET `/api/graveyard` returns
      `doc.model_dump(mode="json")`; GET `/` returns `web/dist/index.html` bytes as `text/html`, else
      `FALLBACK_HTML` containing `yahoo-finance-ichart` and `<a href="/api/graveyard">`; mount `DistOrRevenant`
      at `/` last; `app = create_app(resolve_root())`
    - UI_Routes add no `X-Revenant-Donor` header
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7_
  - [x] 2.2 Write property test for Property 1 in `tests/api/test_app.py`
    - **Property 1: dist_file containment**: for any path built from `..`, `%2e%2e`, `%252e`, `\`, `/`, absolute
      paths, drive letters and real file names, `dist_file(dist, path)` returns None or a regular file inside
      `dist.resolve()` (fixture `dist` in `tmp_path` with a sibling secret file)
    - **Validates: Requirements 1.4, 1.10**
  - [x] 2.3 Write property test for Property 3 in `tests/api/test_app.py`
    - **Property 3: Fall-through equality**: for any `/table.csv` query (symbol from `donor_symbols` or junk;
      months, days, years; `g` in d/w/m/empty), a `TestClient` on the Graveyard_App and one on `load_revenant(root)`
      return equal status, `Content-Type`, `X-Revenant-Donor` and body bytes; both clients module-scoped
    - **Validates: Requirements 1.7, 1.8**
  - [x] 2.4 Write example tests in `tests/api/test_app.py`
    - Req 1.8: the demo query, the same with `s=ZZZZ`, and with `g=w`: all four items equal between the
      Graveyard_App and the Revenant_Server's own app
    - Req 1.10: with a `web/dist/` fixture present, drive `DistOrRevenant` with hand-built ASGI scopes whose
      `path`/`raw_path` are `/../pyproject.toml` and `/%2e%2e/pyproject.toml` (httpx would normalize them); the
      bodies differ from `pyproject.toml` bytes
    - Req 1.9: with no `web/dist/`, GET `/` is 200 `text/html`, contains `yahoo-finance-ichart` and a link to
      `/api/graveyard`
    - Req 1.11: `REVENANT_ROOT` (monkeypatched) set to a `tmp_path` copy of the Req 2.1 files and
      `crypt/yahoo-finance-ichart/` with a changed tombstone `name`; GET `/api/graveyard` equals
      `build_graveyard(copy)` and shows the changed `name`
    - Req 1.1, 1.2: `/docs`, `/redoc`, `/openapi.json` give the revenant's response; `/api/graveyard` is 200
      `application/json` and equals the document; run the task 1.3 privacy helper on the response JSON (Req 2.12)
    - Req 1.6: `server.py` bytes unchanged after `load_revenant`; `crypt/yahoo-finance-ichart/__pycache__/` already
      exists, so compare its file names and contents before and after loading and assert no new or changed `.pyc`
      (do not assert the folder is absent)
    - Timing: run `.venv\Scripts\python -m pytest tests/api --durations=10` and the full default suite; record in the
      task report that `tests/api` adds at most 15 s; if it exceeds 15 s, lower Property 3 examples and report
    - _Requirements: 1.1, 1.2, 1.6, 1.8, 1.9, 1.10, 1.11, 2.12_

- [x] 3. Scaffold `web/` (Vite + React + TS + Tailwind v4) and the page shell
  - Cut-rule reminder: if `npm run build` is not working by 12:00 PT on 2026-12-01, replace `web/` with one static HTML page plus inline JS that reads `/api/graveyard`; Requirements 1–6 stay the same.
  - **Checkpoint (cut rule):** at the end of this task `npm run build` must pass in `web/`; check the clock and apply
    the cut rule if it does not.
  - [x] 3.1 Write the `web/` scaffold and config
    - `package.json` with exact versions (`npm install --save-exact` for react, react-dom, vite,
      @vitejs/plugin-react, typescript, tailwindcss, @tailwindcss/vite, @types/react, @types/react-dom);
      scripts `dev` and `build` (`tsc -b && vite build`); `package-lock.json`
    - `vite.config.ts`: react and `@tailwindcss/vite` plugins (no PostCSS config); dev `server.proxy` for `/api`
      and `/table.csv` to `http://127.0.0.1:8000`; `tsconfig` files
    - `index.html`: `<title>Revenant: the Yahoo Finance API, resurrected</title>`, `<meta name="description">`,
      `og:title`, `og:description`, `<link rel="icon" type="image/svg+xml" href="/favicon.svg">`;
      `public/favicon.svg`
    - `src/index.css`: `@import "tailwindcss"` plus theme tokens bg `#0b0d0c`, text `#d6dbd8`, green `#39ff88`,
      amber `#d4a24c`; system font stack only; no external URLs anywhere
    - _Requirements: 5.1, 5.5, 5.6, 5.7_
  - [x] 3.2 Write `src/types.ts`, `src/lib.ts`, `src/main.tsx` and `src/App.tsx`
    - `types.ts` mirrors `Graveyard` from task 1.1
    - `lib.ts`: `ecgPath(beats, width, height): {green, amber}`, `pulseSummary(properties)` giving ranges such as
      "PL1–PL6", `buildQuery(symbol, start, end)` per the Try_Query glossary (month − 1, no leading zeros, `^` as
      `%5E`), `clampDate(date, first, last)`
    - `App.tsx`: one `fetch("/api/graveyard")` on load; on a network error or non-200, show only a message with
      the status code or error text; otherwise render the seven sections in order (Hero, Timeline, HeartMonitor,
      Gaps, TryIt, Proof, Footer) as placeholders in `src/sections/` to be filled by tasks 4 and 5
    - Check: `npm run build` passes and `web/dist/index.html` holds the Req 5.7 tags
    - _Requirements: 3.1, 3.2, 3.7, 3.9, 4.2, 4.3, 4.4, 4.8, 5.7_

- [x] 4. Write the story sections
  - Cut-rule reminder: if `npm run build` is not working by 12:00 PT on 2026-12-01, replace `web/` with one static HTML page plus inline JS that reads `/api/graveyard`; Requirements 1–6 stay the same.
  - [x] 4.1 Write `Hero`, `Timeline`, `HeartMonitor` and `Gaps` in `src/sections/`
    - Hero: `name`, "died <died>", every host in tombstone order, oldest and newest capture dates
    - Timeline: Exhume, Autopsy, Reanimate, Pulse, Haunt in order with the Req 3.7 figures ("<passed> of <total>",
      `pulseSummary` then the PL6 replay text, Dead → Alive status and "library unmodified" only when true)
    - HeartMonitor: SVG with one segment per Beat via `ecgPath`; green path for 200 spikes and flat nulls, amber
      path for downward spikes; CSS `stroke-dashoffset` animation disabled under `prefers-reduced-motion` (trace
      drawn complete); property list with id, title and a status badge (green for pass, amber for gap)
    - Gaps: PL7 and PL8 fixed captions, the property title for any other gap id
    - _Requirements: 3.4, 3.7, 3.9, 3.13, 3.14, 5.1, 5.3, 5.4_
  - [x] 4.2 Write `Proof` and `Footer` in `src/sections/` and wire all sections into `App.tsx`
    - Proof: Dead_Log and Alive_Log side by side at ≥768 px (`md:` grid), stacked Dead first below; fields
      `status`, `call`, `library`, `library_unmodified`, `rows`, `error`, `ran_at_utc` with null as "—"; Alive_Log
      `sample` table, one row per date in order, columns Open, High, Low, Close, Volume, Adj Close, values as given
    - Footer: "Built with Kiro", links to `https://github.com/Manthan-1610/revenant/tree/main/.kiro/specs` and
      `https://github.com/Manthan-1610/revenant`
    - Long text (URLs, logs) wraps or scrolls inside its own box so the page has no horizontal scroll from 360 px
      to 1920 px
    - Check: `npm run build` passes; with uvicorn running, view the page at 360 px wide and with reduced motion
      emulated in the browser devtools, and note the result in the task report
    - _Requirements: 3.15, 3.17, 3.19, 5.1, 5.2_

- [x] 5. Write the Try it section
  - Cut-rule reminder: if `npm run build` is not working by 12:00 PT on 2026-12-01, replace `web/` with one static HTML page plus inline JS that reads `/api/graveyard`; Requirements 1–6 stay the same.
  - [x] 5.1 Write `src/sections/TryIt.tsx` and wire it into `App.tsx`
    - Symbol select from `donor_symbols` in order, first selected; start/end date inputs with `min`/`max` from the
      selected symbol's `first_date`/`last_date`, defaults from `donor_cover` clamped with `clampDate`; on symbol
      change, clamp both dates and leave in-range dates unchanged
    - Dead_URL (`http://ichart.yahoo.com/table.csv?` + Try_Query) and Live_URL (`window.location.origin` +
      `/table.csv?` + Try_Query) shown together, rebuilt on every input change; unchanged inputs give
      `s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv`
    - Send: GET the Live_URL, show the status and `await res.text()` as `{text}` in
      `<pre class="max-h-96 overflow-auto whitespace-pre-wrap break-all">` (never `dangerouslySetInnerHTML`); a
      network error shows its message, no status, and replaces any earlier result
    - `curl "<Live_URL>"` line with a copy button using `navigator.clipboard.writeText` of exactly that line
    - Check: `npm run build` passes; with `.venv\Scripts\uvicorn revenant.api.app:app` running, the default Send
      returns 200 CSV and `s=ZZZZ` shows the 404 HTML as plain text; note the result in the task report
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 5.2_

- [~] 6. Write the Dockerfile and `.dockerignore`
  - [x] 6.1 Write `Dockerfile` and `.dockerignore`
    - Generate and commit `constraints.txt` with `.venv\Scripts\python -m pip freeze --exclude-editable`, with a first comment line saying how it was made (e.g. `# Generated by: .venv\Scripts\python -m pip freeze --exclude-editable`). Constraints only cap versions and install nothing extra, so dev-only and Windows-only lines are harmless. If one pinned package has no Linux wheel and fails the build, remove that line only and name it in the task report.
    - Stage `web` (`node:22-slim`): copy `web/package.json` and `web/package-lock.json`, `npm ci`, copy `web/`,
      `npm run build`
    - Runtime (`python:3.12-slim`): `WORKDIR /srv/revenant`, `ENV REVENANT_ROOT=/srv/revenant`, copy
      `pyproject.toml`, `constraints.txt` and `revenant/`, `pip install --no-cache-dir -c constraints.txt .`; explicit COPY lines for `tombstones/`,
      `evidence/yahoo-finance-ichart/index.json`, `crypt/yahoo-finance-ichart/` `server.py`, `donor/`,
      `error-404.html`, `contract.json`, `pulse.json`, `reanimate.json`, `haunt.json`,
      `victims/ystockquote/evidence/*.json`, and `--from=web /web/dist web/dist`;
      `CMD ["sh","-c","uvicorn revenant.api.app:app --host 0.0.0.0 --port ${PORT:-8000}"]`
    - `.dockerignore`: `.git .venv **/.venv web/node_modules web/dist evidence/*/*/ **/__pycache__ .hypothesis
      .pytest_cache .ruff_cache videos .kiro .claude`
    - No provider config files (`fly.toml`, `render.yaml`, `vercel.json` or similar)
    - _Requirements: 6.1, 6.2, 6.3_
  - [ ] 6.2 Build and check the image
    - `docker build -t revenant-graveyard .`; `docker run --rm -e PORT=8080 -p 8080:8080 revenant-graveyard`;
      within 30 s `curl http://127.0.0.1:8080/api/graveyard` gives 200 and the demo
      `/table.csv?s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv` gives 200 with media type `text/csv`
    - List `/srv/revenant` in the image (`docker run --rm revenant-graveyard find /srv/revenant`) and confirm it holds
      only the Req 6.2 files plus `constraints.txt`: no capture bodies under `evidence/<slug>/<host>/`, no `.venv`, no `node_modules`
    - Paste both outputs into the task report; fix only the Dockerfile or `.dockerignore` if a check fails
    - _Requirements: 6.1, 6.2, 6.3, 6.4_

- [x] 8. Design polish
  - Cut-rule reminder: if `npm run build` is not working by 12:00 PT on 2026-12-01, replace `web/` with one static HTML page plus inline JS that reads `/api/graveyard`; Requirements 1–6 stay the same.
  - Runs after task 5 and before tasks 6 and 7, so the Docker check and the final checks use the finished page.
  - Frontend only: no change to `revenant/api`, the Graveyard_Document or any Python test.
  - [x] 8.1 Intro, status banner, Kiro section, type scale, section order
    - Add `Intro`, `StatusBanner` and `KiroSection` in `src/sections/`
    - Intro: wordmark "REVENANT" and the line "Resurrects dead APIs from their remains in the Internet Archive."
    - StatusBanner: when Haunt `status` is `alive` and Alive_Log `status` is `ALIVE`, a green dot with
      `motion-safe:animate-pulse`, "ALIVE again", the sentence "The unmodified <library> client got <rows> rows back
      from <hosts[0]>." ("unmodified " only when `library_unmodified` is true) and `<a href="#try-it">Try it ↓</a>`;
      otherwise the Haunt `status` text in amber, no dot, no "ALIVE again"
    - KiroSection: heading "How Kiro built this", the fixed Req 3.18 list with `reanimate.kiro_version` and
      `reanimate.build_seconds`, and a link to `https://github.com/Manthan-1610/revenant/tree/main/.kiro/specs`
    - `App.tsx`: render Intro, Hero, StatusBanner, Timeline, HeartMonitor, Gaps, TryIt, Proof, KiroSection, Footer in
      that order; on a network error or non-200, render Intro plus the status / error message in place of the rest
    - Give the TryIt section `id="try-it"`
    - Type and spacing per design: body `text-[15px] md:text-base`, section headings `text-2xl` or larger, sections
      `space-y-8 md:space-y-12`
    - _Requirements: 3.1, 3.2, 3.3, 3.5, 3.6, 3.18, 5.1, 5.3, 5.4, 5.8_
  - [x] 8.2 Heart monitor as a real ECG
    - Rewrite `ecgPath(beats, step, height): { line, amber, width }` in `src/lib.ts`: `line` is one continuous path on
      a flat baseline with a narrow sharp spike per Beat (up for 200, down for other integers, none for null);
      `amber` holds only the downward spike segments at the same x/y, so it lies on `line`; `width = beats.length *
      step`; export `BEAT_STEP = 12`
    - Add `beatReadout(beats, passSummary)` in `src/lib.ts`; with the committed data it gives
      "300 requests · 243 × 200 · 57 × 404 · PL1–PL6 pass"; the "<cother> × <codes> · " part is left out when cother is 0
    - `HeartMonitor`: readout above the trace; `<div class="overflow-x-auto">` holding an SVG `width` px wide; a
      faint low-opacity grey `<pattern>` grid behind; glow (`feGaussianBlur` or CSS `drop-shadow`) on the green path
      only; amber path over it
    - Sweep: both paths inside one `<clipPath>` whose `<rect>` animates once with `transform: scaleX(0→1)`
      (`transform-box: fill-box; transform-origin: left`, about 4 s, `forwards`); under
      `prefers-reduced-motion: reduce` set `animation: none; transform: none`, so the rect stays full width and the
      trace is complete and static
    - _Requirements: 3.9, 3.10, 3.11, 3.12, 5.1, 5.2, 5.3, 5.4_
  - [x] 8.3 Stage verbs, connector and proof labels
    - `Timeline`: a fixed `STAGE_VERBS` map with the five Req 3.7 phrases, shown on each card above its figures;
      cards stack below `lg`; at `lg:` (1024 px) a 5-column row with a thin connector line or arrow between
      consecutive cards
    - Add `callParts(call)` in `src/lib.ts`: segments split directly after each comma
    - `Proof`: a fixed `LABELS` map (Status, Call, Library, Library unmodified, Rows returned, Error, Ran at (UTC));
      true/false as "yes"/"no", null as "—"; Dead_Log `status` in amber, Alive_Log `status` in green; `call` rendered
      from `callParts` as React text with `<wbr />` after each comma (never innerHTML), in a box with
      `overflow-x-auto` so a segment wider than the box scrolls inside it
    - _Requirements: 3.7, 3.8, 3.15, 3.16, 5.1, 5.2_
  - [x] 8.4 Check and report
    - `npm run build` passes in `web/`
    - With `.venv\Scripts\uvicorn revenant.api.app:app` running, check in the browser: at 360 px wide, no horizontal
      page scroll, and the heart monitor and the call boxes scroll inside themselves; at 1280 px, the timeline
      connectors are visible; with reduced motion emulated in devtools, the trace is complete and static and the
      banner dot is static
    - The task report SHALL state the SVG width in px for the committed Beats, the beat spacing used, and exactly how
      the sweep and the dot pulse are turned off under reduced motion
    - Commit `graveyard: task 8 - Design polish`, staging files by name
    - _Requirements: 3.8, 3.10, 5.2, 5.3, 5.4_

- [x] 7. Acceptance and final checks
  - [x] 7.1 Run the Pulse_Check against the Graveyard_App
    - From the repo root with the venv active, run the design's PowerShell procedure (Testing Strategy,
      Acceptance): uvicorn on free port 8765 from the repo, a `$env:TEMP` copy of `tombstones/`, `evidence/`
      (with capture bodies) and `crypt/`, then `revenant pulse yahoo-finance-ichart --url http://127.0.0.1:8765
      --examples 20` with cwd = the temp copy; stop uvicorn afterwards
    - Pass: exit 0; the temp copy's `crypt/yahoo-finance-ichart/pulse.json` records PL1–PL6 `pass` and PL7, PL8
      `gap`; `git diff --exit-code crypt/yahoo-finance-ichart/pulse.json` reports no change
    - If it fails, report the exit code and counterexamples; do not edit `server.py` or the committed `pulse.json`
    - _Requirements: 6.5, 6.6_
  - [x] 7.2 Final lint, tests and build
    - `.venv\Scripts\ruff check .`, `.venv\Scripts\ruff format --check` on the Python files this spec created or changed, listed by name (not `.`), `.venv\Scripts\python -m pytest`
      (all non-live tests pass), and `npm run build` in `web/`
    - `git status` shows no change under `crypt/`, `evidence/`, `victims/` or `.kiro/steering/`, and no tracked
      file under `web/node_modules/` or `web/dist/`
    - Ensure all tests pass, ask the user if questions arise.
    - _Requirements: 1.1, 2.11, 5.7, 6.6_

- [x] 9. HEAD for UI routes
  - [x] 9.1 Accept HEAD on `/` and `/api/graveyard` and test it
    - In `revenant/api/app.py`, change the two routes to accept GET and HEAD; for HEAD return the GET response's status and headers with an empty body. No change to the Graveyard_Document, the page, `DistOrRevenant`'s routing or `crypt/*/server.py`
    - Add Graveyard_Tests in `tests/api/test_app.py`: HEAD `/` with `web/dist/` present (tmp Repository_Root copy with a small dist) and absent; HEAD `/api/graveyard`; HEAD on a `web/dist/` file; HEAD on the demo `/table.csv` equals the Revenant_Server's own response (status, Content-Type, X-Revenant-Donor, body)
    - Run `.venv\Scripts\ruff check .`, `.venv\Scripts\ruff format --check revenant\api\app.py tests\api\test_app.py`, and `.venv\Scripts\python -m pytest`; `tests/api` stays under 15 s
    - Commit `graveyard: task 9 - HEAD for UI routes`, staging `revenant/api/app.py`, `tests/api/test_app.py` and the spec files by name
    - _Requirements: 1.12, 1.13_

- [x] 10. Kiroween redesign
  - Frontend only (`web/` and `public/`): no change to `revenant/api`, the Graveyard_Document, Python tests, `crypt/`, `evidence/`, `victims/` or `.kiro/steering/`. Try it behaviour (Req 4.1–4.8) and every Req 3 data rule stay as they are.
  - Visual source of truth: the Design_Reference (`docs/design/graveyard-redesign.html`, `graveyard-redesign-desktop.png`, `graveyard-redesign-360.png`). Where it disagrees with a criterion, the criterion wins; list each case in the task report.
  - Every number comes from `/api/graveyard`; fixed copy only where Req 3 gives it. Icons are inline SVG copied from the mock; no icon library.
  - Commit each sub-task as `graveyard: task 10.N - <title>`, staging files by name. `web/` dependencies pinned exact (`npm install --save-exact`), `package-lock.json` committed.
  - Order: 10.1 first; 10.2 and 10.3 touch different files and may run in parallel; then 10.4; then 10.5.
  - [x] 10.1 Tokens, fonts, favicon, icons, motion and helpers
    - `src/index.css`: Tailwind v4 `@theme` tokens and font stacks per design; keyframes `drift`, `pulse-dot`, `sweep`, the card hover lift and smooth scroll, each switched off under `prefers-reduced-motion: reduce`; `section[id]` scroll margin; purple `:focus-visible` ring
    - `npm install --save-exact @fontsource/cinzel @fontsource/inter @fontsource/jetbrains-mono`; `src/fonts.ts` imports only the latin CSS files listed in the design
    - `public/favicon.svg` replaced by the nav mark; `src/icons.tsx` with the mock's inline SVGs, `aria-hidden="true"`
    - `src/lib.ts`: add `parseReplay`, `heroSub`, `pulseLead`; change `ecgPath` to height 150 / baseline 82 per design, keeping the continuous green line and `BEAT_STEP = 12` (all lib.ts changes happen here so 10.2 and 10.3 never edit the same file)
    - `ecgPath`'s signature stays compatible, or the existing `HeartMonitor.tsx` is updated in the same commit, so `npm run build` passes after 10.1.
    - Check: `npm run build` passes
    - _Requirements: 3.9, 3.10, 3.20, 3.21, 3.22, 3.23, 3.24, 5.1, 5.3, 5.4, 5.5, 5.6, 5.7, 5.9, 5.10_
  - [x] 10.2 Nav, hero and stats strip
    - `src/sections/Nav.tsx`, `Hero.tsx` (kicker, h1, sub-copy via `heroSub`, CTAs, `StatusCard` with the Req 3.5/3.6 content and the "Try it ↓" link, `HostChips`, `TombstoneScene`: stars, moon, ground SVG, fog, tombstone with the noise texture and green crack), `StatsStrip.tsx`. `Hero.tsx` replaces the existing file and keeps its `{ doc }: { doc: Graveyard }` props, so the current `App.tsx` still builds; `Nav.tsx` and `StatsStrip.tsx` are new files; do not edit `App.tsx` (10.4 wires it)
    - Check: `npm run build` passes
    - _Requirements: 3.3, 3.4, 3.5, 3.6, 3.20, 3.21, 3.22, 3.24, 5.1, 5.2, 5.3, 5.4, 5.8_
  - [x] 10.3 Ritual and pulse sections
    - `src/sections/Ritual.tsx` (five cards with icons, verb phrases, Req 3.7 figures, gradient connector ≥1024 px) and `Pulse.tsx` (kicker/h2/lead via `pulseLead`, monitor bezel with the Req 3.12 readout in the header, `HeartMonitor` with grid, glow and sweep, property grid with pass/gap pills, "Honest gaps" callout with the Req 3.14 captions). New files only; do not edit `App.tsx` or `lib.ts`
    - Check: `npm run build` passes
    - _Requirements: 3.7, 3.8, 3.9, 3.10, 3.11, 3.12, 3.13, 3.14, 3.23, 3.24, 5.1, 5.2, 5.3, 5.4_
  - [x] 10.4 Try it terminal, proof, Kiro section, footer and page wiring
    - Restyle `TryIt.tsx` as the terminal panel (DEAD and ALIVE URL rows, Send in the field row, curl line with Copy, response pane) without changing its behaviour; date inputs stay `type="date"` with `min`/`max`; section `id="try-it"`
    - Rewrite `Proof.tsx` (DEAD card, bolt connector "REVENANT", ALIVE card with glow; all seven Req 3.15 labels), `KiroSection.tsx` (four cards, text only), `Footer.tsx`
    - `App.tsx`: render the Req 3.1 order with the new components and the Req 3.2 failure state
    - Delete every file in `src/sections/` and `src/` that `App.tsx` no longer imports, directly or indirectly (at least `Intro`, `StatusBanner`, `Timeline`, `Gaps`; also `HeartMonitor.tsx` or `Badge.tsx` if they become unused). `npm run build` shows no unused-file leftovers.
    - Check: `npm run build` passes
    - _Requirements: 3.1, 3.2, 3.15, 3.16, 3.17, 3.18, 3.19, 3.23, 3.24, 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 5.1, 5.2, 5.8_
  - [x] 10.5 Checks and report
    - `npm run build` in `web/`; `.venv\Scripts\ruff check .` and `.venv\Scripts\python -m pytest` (default run) both pass and are unchanged
    - Run `.venv\Scripts\uvicorn revenant.api.app:app` and confirm in the browser's network panel: exactly one `/api/graveyard` request, no request to any other origin, and a working Send (default query gives HTTP 200 CSV; `s=ZZZZ` shows the 404 HTML as text)
    - Compare against the reference screenshots at 1280 px and 360 px (no horizontal page scroll at 360 px), and with reduced motion emulated (no fog drift, no dot pulse, no hover lift, ECG drawn in full)
    - Report the built JS, CSS and font (woff2) sizes, and every case where the Design_Reference and a criterion disagreed
    - Commit any fixes as `graveyard: task 10.5 - Checks and report`; if nothing changed, make no commit and say so
    - _Requirements: 3.1, 3.2, 4.5, 5.2, 5.3, 5.4, 5.5, 5.6_
  - [x] 10.6 Proof and readout wrapping
    - `web/src/lib.ts`: `callParts` also splits after each "." before the first "(", with a short comment (Req 3.16)
    - `web/src/sections/Proof.tsx`: below 768 px each row shows its label above its value (one column); at 768 px and up the current two-column grid stays; the `ran_at_utc` value is `whitespace-nowrap` (Req 3.15, 3.16, 5.2)
    - `web/src/sections/Pulse.tsx`: each " · "-separated readout group in its own `whitespace-nowrap` span, so lines break only at the separators; the text content still equals `beatReadout(beats, summary)` (Req 3.12)
    - Done when: at 1280 px and 360 px every Proof value is fully visible without scrolling inside its box, the call shows as "ystockquote." / "get_historical_prices('AAPL'," / "'2016-01-04'," / "'2016-01-08')" or fewer lines, and the readout never breaks inside a group
    - Only these three files and the spec files change; no other visual changes. `npm run build` passes
    - Commit `graveyard: task 10.6 - Proof and readout wrapping`, staging by name, including the spec files `tasks.md` and `tasks.meta.json`
    - _Requirements: 3.12, 3.15, 3.16, 5.2_

## Notes

- No sub-task is marked optional. Properties 1–3 are cheap and guard safety (path containment, the privacy
  whitelist, unchanged fall-through), and the example tests implement Requirements 1.8–1.11, 2.10–2.12, which
  are themselves acceptance criteria.
- Req 2.12 is checked twice with one helper: on the dumped document (task 1.3) and on the `/api/graveyard`
  response (task 2.4).
- Tasks 4.2, 5.1 (manual browser checks), 6.2 (docker) and 7.1 (Pulse_Check) are verification steps run by hand;
  their outputs go in the task report, not in the default pytest run.
- `web/dist/` is never committed; Graveyard_Tests that need a dist build a small fixture `dist` in `tmp_path`.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "3.1"] },
    { "id": 1, "tasks": ["1.2", "2.1", "3.2"] },
    { "id": 2, "tasks": ["1.3", "2.2", "4.1"] },
    { "id": 3, "tasks": ["2.3", "4.2"] },
    { "id": 4, "tasks": ["2.4", "5.1"] },
    { "id": 5, "tasks": ["8.1"] },
    { "id": 6, "tasks": ["8.2"] },
    { "id": 7, "tasks": ["8.3"] },
    { "id": 8, "tasks": ["8.4"] },
    { "id": 9, "tasks": ["6.1"] },
    { "id": 10, "tasks": ["6.2"] },
    { "id": 11, "tasks": ["7.1"] },
    { "id": 12, "tasks": ["7.2"] },
    { "id": 13, "tasks": ["9.1"] },
    { "id": 14, "tasks": ["10.1"] },
    { "id": 15, "tasks": ["10.2", "10.3"] },
    { "id": 16, "tasks": ["10.4"] },
    { "id": 17, "tasks": ["10.5"] },
    { "id": 18, "tasks": ["10.6"] }
  ]
}
```
