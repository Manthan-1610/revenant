# Design Document: graveyard

## Overview

One FastAPI process serves the React page, `/api/graveyard` and the unmodified revenant at `/` (Req 1).
`build_graveyard` turns nine committed files into one whitelisted Pydantic document, built once at
startup (Req 2); the page only renders it (Req 3–5). A two-stage Docker image ships it (Req 6).

## Architecture

```mermaid
flowchart LR
  B[Browser] --> G[Graveyard_App]
  G -->|GET /api/graveyard, GET /| D[doc built at startup; index.html or fallback]
  G -->|mount '/' last| R[DistOrRevenant]
  R -->|file inside web/dist| F[FileResponse]
  R -->|anything else, unchanged| S[Revenant_Server]
```

A dispatcher, not StaticFiles: StaticFiles at `/` would swallow the fall-through and answer misses
with its own 404 (Req 1.7). With docs/redoc/openapi URLs None, the revenant's `/docs` passes through (Req 1.1).

## Components and Interfaces

**`revenant/api/graveyard.py`** (pure; reads only the Req 2.1 files)
```python
class GraveyardError(Exception): ...                 # __init__(path_rel, reason); message names path_rel
def victim_log_view(raw: dict) -> VictimLogView: ... # whitelist mapping (Req 2.8, 2.9)
def build_graveyard(root: Path) -> Graveyard: ...
```

- Tombstone read with `tomllib`, not the exhume `Tombstone` model, which may lack `donor_*` (Req 2.2).
  Alive_Log = `root / haunt["victim_log"]`; Dead_Log = last of sorted `victims/ystockquote/evidence/*-dead.json`.
- Every read goes through `_load(root, rel, parser)`, which turns `OSError`, decode errors, `KeyError`
  and `ValidationError` into `GraveyardError(rel, …)`; no `victim_log` or no dead log also raises (Req 2.10).
- Build seconds = `int((ended_at - started_at).total_seconds())` (Req 2.5); dates = `served_timestamp[:8]`
  as `YYYY-MM-DD` (Req 2.3); quirks in the fixed Req 2.4 order; `beats[:300]` (Req 2.6).

**`revenant/api/app.py`**
```python
def resolve_root() -> Path: ...    # REVENANT_ROOT else Path(revenant.__file__).parent.parent
def load_revenant(root: Path) -> FastAPI: ...
def dist_file(dist: Path, path: str) -> Path | None: ...
class DistOrRevenant:              # ~20-line ASGI app
    def __init__(self, dist: Path, revenant: ASGIApp) -> None: ...
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None: ...
def create_app(root: Path) -> FastAPI: ...
app = create_app(resolve_root())
```

- `load_revenant`: `compile(server.py bytes, str(path), "exec")`, `exec` into a fresh
  `types.ModuleType("revenant_crypt_yahoo_finance_ichart")` with `__file__` = real path, return
  `module.app`. server.py's `Path(__file__).parent` still works; no `__pycache__`, no write (Req 1.6).
- `dist_file`: `unquote(path)`, `\` → `/`, strip leading `/`, `(dist / p).resolve()`; return it only
  if `is_relative_to(dist.resolve())` and `is_file()`, else None (Req 1.4).
- `DistOrRevenant`: for `http` GET/HEAD, call `dist_file` on `scope["path"]` and on
  `scope["raw_path"].decode("latin-1")`; send `FileResponse` only when both hit, so `%2e%2e` cannot
  slip past. Misses, other methods and other scope types (`lifespan`) go to the revenant untouched (Req 1.7).
- `create_app`: build the document once (a broken input fails startup loudly); `FastAPI(docs_url=None,
  redoc_url=None, openapi_url=None)`; GET `/api/graveyard` returns `doc.model_dump(mode="json")`
  (Req 1.2); GET `/` returns `web/dist/index.html` bytes, else `FALLBACK_HTML` containing
  `yahoo-finance-ichart` and `<a href="/api/graveyard">` (Req 1.3, 1.5); then mount `DistOrRevenant`.
  Both routes accept GET and HEAD (`app.api_route(..., methods=["GET", "HEAD"])`); for HEAD the handler returns the GET response's
  status and headers (including Content-Type and Content-Length) with an empty body (Req 1.12). FastAPI's `@app.get` does not add HEAD,
  which is why HEAD fell through to the revenant mount. `DistOrRevenant` already serves HEAD for dist files; the revenant gets no HEAD handling.

**`web/`**: Vite + React + TS + Tailwind v4 via `@tailwindcss/vite` (no PostCSS config);
`npm install --save-exact`, `package-lock.json` committed.
- `vite.config.ts`: dev `server.proxy` sends `/api` and `/table.csv` to `http://127.0.0.1:8000`.
  `index.html`: title, meta description, `og:title`, `og:description`, icon link to `/favicon.svg`
  (`public/favicon.svg`) (Req 5.7).
- `src/types.ts` mirrors `Graveyard`. `src/App.tsx` fetches once and renders Intro, Hero, StatusBanner, Timeline, HeartMonitor,
  Gaps, TryIt, Proof, KiroSection, Footer (`src/sections/`); on failure it renders Intro plus the status / network error (Req 3.1, 3.2, 3.3).
- `src/lib.ts`: `ecgPath(beats, step, height): { line: string; amber: string; width: number }`: `line` is one continuous polyline `d`
  on a flat baseline with a narrow sharp spike per Beat (up for 200, down for other integers, none for null); `amber` holds only the
  downward spike segments at identical x/y, so it lies exactly on `line`; `width = beats.length * step` (Req 3.9). `BEAT_STEP = 12`
  (≥10 px, Req 3.10), so 300 Beats → 3600 px wide. `beatReadout(beats, passSummary)` → "300 requests · 243 × 200 · 57 × 404 · PL1–PL6
  pass" (Req 3.12); `callParts(call)` → segments split after each comma, rendered as React text with `<wbr />` between them, never
  innerHTML (Req 3.16); `pulseSummary(properties)` → "PL1–PL6" (Req 3.7); `buildQuery` (Req 4.4, 4.8); `clampDate` (Req 4.2, 4.3).
- HeartMonitor (Req 3.9–3.12, 5.2–5.4): readout above; `<div class="overflow-x-auto">` holding an SVG `width` px wide; a faint,
  low-opacity grey SVG `<pattern>` grid behind; green `line` path with a glow (`feGaussianBlur` filter or CSS `drop-shadow`) on it only;
  amber path over it. Both paths sit in a `<clipPath>` whose `<rect>` animates once with CSS `transform: scaleX(0→1)` (`transform-box:
  fill-box; transform-origin: left`, ~4 s, `forwards`), so both colours sweep in sync. Under reduced motion, `motion-reduce:` / `@media
  (prefers-reduced-motion: reduce) { animation: none; transform: none }` leaves the clip rect full width: the trace is complete and static.
- StatusBanner (Req 3.5, 3.6): dot with `motion-safe:animate-pulse` (static under reduced motion, Req 5.3, 5.4); sentence from
  `haunt.alive.library`, `haunt.alive.rows`, `tombstone.hosts[0]`; "Try it ↓" is `<a href="#try-it">`, TryIt's section has
  `id="try-it"`; the non-alive branch shows the Haunt status in amber.
- Timeline (Req 3.7, 3.8): a fixed `STAGE_VERBS` map holds the five verb phrases; cards stack below `lg`; at `lg:` (1024 px) a
  5-column row with a thin connector line/arrow between cards (CSS pseudo-element or small inline SVG).
- Proof (Req 3.15, 3.16): fixed `LABELS` map (Status, Call, Library, Library unmodified, Rows returned, Error, Ran at (UTC)); booleans →
  "yes"/"no", null → "—"; DEAD status amber, ALIVE green; `call` via `callParts` in a box that scrolls horizontally if one segment is too wide (Req 5.2).
- KiroSection (Req 3.18): fixed list text plus `reanimate.kiro_version` and `reanimate.build_seconds`; link to the specs folder.
- TryIt: Live_URL origin is `window.location.origin`; body rendered as `{text}` in
  `<pre class="max-h-96 overflow-auto whitespace-pre-wrap break-all">`, never
  `dangerouslySetInnerHTML` (Req 4.5); a network error replaces the previous result (Req 4.6).
- Type and spacing (Req 5.8): body `text-[15px] md:text-base`, headings `text-2xl`+ (24 px ≥ 1.5 × 16), sections `space-y-8 md:space-y-12` (32 / 48 px).
- Theme: bg `#0b0d0c`, text `#d6dbd8` (~14:1); green `#39ff88`, also for the banner dot, "ALIVE again" and ALIVE status; amber
  `#d4a24c`, also for the DEAD status text and the non-alive banner status; system fonts; no external requests (Req 5.1, 5.5, 5.6).

**Deploy** (Req 6.1–6.3). Stage `web` (`node:22-slim`): copy package + lock, `npm ci`, copy `web/`,
`npm run build`. Runtime (`python:3.12-slim`): `WORKDIR /srv/revenant`, `ENV REVENANT_ROOT=/srv/revenant`,
copy `pyproject.toml` + `constraints.txt` + `revenant/`, `pip install --no-cache-dir -c constraints.txt .`, then explicit COPY lines (the real
allow-list) for `tombstones/`, `evidence/yahoo-finance-ichart/index.json`, each Req 6.2 crypt entry,
`victims/ystockquote/evidence/*.json`, `--from=web /web/dist web/dist`;
`CMD ["sh","-c","uvicorn revenant.api.app:app --host 0.0.0.0 --port ${PORT:-8000}"]`. `.dockerignore`
backstop: `.git .venv **/.venv web/node_modules web/dist evidence/*/*/ **/__pycache__ .hypothesis
.pytest_cache .ruff_cache videos .kiro .claude`. `constraints.txt` (committed, from `pip freeze --exclude-editable` with a comment line saying so) pins the runtime to the versions the tests passed with; it joins the Req 6.2 file list.

## Data Models

All models use `ConfigDict(extra="forbid", frozen=True)`. `error` keeps only the text before the
first line break; paths, `traceback`, `platform`, `python`, `http_proxy`, `library_sha256`,
`urls_called`, `victim_log` and `replay_keys` have no field (Req 2.9).

```text
Graveyard
  tombstone: {name, died, hosts[], donor_symbols[], donor_cover[]}
  exhume:    {captures, hosts, by_kind{kind:int}, per_host{host:int}, oldest, newest}
  autopsy:   {documented_parameters, quirks[]}
  reanimate: {kiro_version, build_seconds, checks_passed, checks_total, check_names[]}
  pulse:     {overall, gaps[], properties[{id,title,status}], replay_text, beats[{property,status_code|null,ms}]}
  haunt:     {status, dead: VictimLogView, alive: VictimLogView}
  donors:    {symbol: {first_date, last_date}}
VictimLogView: status, call, library, library_unmodified, rows, sample, error, ran_at_utc (each | None)
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: dist_file containment

For any path string built from `..`, `%2e%2e`, `%252e`, `\`, `/`, absolute paths, drive letters and
real file names, `dist_file(dist, path)` returns None or a regular file inside `dist.resolve()`.

**Validates: Requirements 1.4, 1.10**

### Property 2: Victim log whitelist

For any victim-log dict with arbitrary extra keys and a multi-line `error`, the `VictimLogView` has
exactly the eight whitelisted keys (absent ones None) and its `error` holds no `\n` or `\r`.

**Validates: Requirements 2.8, 2.9**

### Property 3: Fall-through equality

For any `/table.csv` query (symbol from `donor_symbols` or junk; months, days, years; `g` in
d/w/m/empty), the Graveyard_App and the Revenant_Server return equal status, `Content-Type`,
`X-Revenant-Donor` and body bytes.

**Validates: Requirements 1.7, 1.8**

## Error Handling

- `GraveyardError` (root-relative path, Req 2.10) propagates out of `create_app`, so uvicorn fails at
  startup instead of serving a half page. Revenant 404/422 pass through unchanged.
- Page: a failed `/api/graveyard` keeps the Intro header and replaces all other sections (Req 3.2); a failed Send shows the error, no status (Req 4.6).
- The image holds the raw victim logs (with tracebacks) because `build_graveyard` reads them; they are
  already public in the repo, and the API never serves those fields.

## Testing Strategy

- `tests/api/test_graveyard.py`: Property 2; expected values from committed files (Req 2.11); each
  Req 2.1 file deleted or corrupted in a tmp copy raises `GraveyardError` naming it (Req 2.10).
- `tests/api/test_app.py`: Properties 1 and 3; the three Req 1.8 requests; fallback page with dist
  absent (Req 1.9); privacy scan for `Users`, `:\`, `traceback` (Req 2.12); `REVENANT_ROOT` tmp copy
  with a changed `name` (Req 1.11); server.py bytes unchanged, no `__pycache__` written (Req 1.6).
- TestClient caveat: httpx normalizes `..` in URLs, so Req 1.10 drives `DistOrRevenant` with a
  hand-built scope (`path` and `raw_path`) or calls `dist_file` directly.
- Hypothesis, in-process, no network; one test per property, tagged `# Feature: graveyard, Property N:
  <text>`. Properties 1–2 run 100 examples, Property 3 runs 50 (TestClient) so the suite stays under 15 s.
- Frontend: `npm run build` (tsc + vite) only; inspect `web/dist/index.html` meta tags (Req 5.7).

Acceptance (Req 6.5, 6.6), manual, from the repo root with the venv active:

```powershell
$port = 8765; $t = New-Item -ItemType Directory "$env:TEMP\rv-$(Get-Random)"; Copy-Item -Recurse tombstones, evidence, crypt $t
$s = Start-Process uvicorn "revenant.api.app:app --port $port" -PassThru; Start-Sleep 5
Push-Location $t; revenant pulse yahoo-finance-ichart --url http://127.0.0.1:$port --examples 20; "exit $LASTEXITCODE"; Pop-Location; Stop-Process $s
(Get-Content "$t\crypt\yahoo-finance-ichart\pulse.json" | ConvertFrom-Json).properties | Select-Object id, status
git diff --exit-code crypt/yahoo-finance-ichart/pulse.json
```

Pass: exit 0, PL1–PL6 `pass`, PL7–PL8 `gap`, and `git diff` reports no change.
