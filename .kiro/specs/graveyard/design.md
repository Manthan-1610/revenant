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
`npm install --save-exact`, `package-lock.json` committed. Design_Reference: `docs/design/graveyard-redesign.html`; its CSS is
ported to Tailwind utilities plus a small `src/index.css`.
- `vite.config.ts`: dev `server.proxy` sends `/api` and `/table.csv` to `http://127.0.0.1:8000`. `index.html`: title, meta
  description, `og:title`, `og:description`, icon link to `/favicon.svg` (Req 5.7).
- `index.css` `@theme`: `--color-night #07060c`, `--color-night-2 #0d0a16`, `--color-surface #13101d`, `--color-surface-2 #1a1626`,
  `--color-text #ece9f5`, `--color-muted #a49fb6`, `--color-faint #8e88a6` (the mock's #6f6a82 is 3.9:1, below Req 5.1),
  `--color-ghost #a78bfa`, `--color-ecto #4ade80`, `--color-pumpkin #f59e0b`; line tints as rgba; `--font-display "Cinzel"`,
  `--font-sans "Inter"`, `--font-mono "JetBrains Mono"`, each with system fallbacks. It also holds keyframes `drift`, `pulse-dot`,
  `sweep`, the card hover lift and `html { scroll-behavior: smooth }`, all wrapped so that `@media (prefers-reduced-motion: reduce)`
  sets `animation: none`, `transform: none`, `transition: none` and `html { scroll-behavior: auto }` (Req 5.3, 5.4);
  `section[id] { scroll-margin-top: 76px }` under the 60 px sticky nav (Req 5.10); `:focus-visible { outline: 2px solid
  var(--color-ghost); outline-offset: 2px }` (Req 5.9).
- Fonts (Req 5.5, 5.6): exact-pinned `@fontsource/cinzel`, `@fontsource/inter`, `@fontsource/jetbrains-mono`; `src/fonts.ts` imports
  only `cinzel/latin-{700,900}.css`, `inter/latin-{400,500,600,700,500-italic}.css`, `jetbrains-mono/latin-{400,600}.css`. Vite
  emits the woff2 files into `dist/assets`, same origin. The mock's Mono 500 maps to 400; Cinzel 500 is not used.
- `public/favicon.svg` is the nav mark: purple tombstone outline, green cross (Req 5.7). `src/icons.tsx`: inline SVG components
  copied from the mock (TombMark, Shovel, Scalpel, Bolt, Heartbeat, Ghost, Doc, Clock, Loop, Prompt), all `aria-hidden="true"`
  and `stroke="currentColor"`; no icon library (Req 3.7, 3.24).
- `src/types.ts` mirrors `Graveyard`. `src/App.tsx` fetches once and renders, from `src/sections/`, Nav, Hero, StatsStrip, Ritual,
  Pulse, TryIt, Proof, KiroSection, Footer (Req 3.1); on failure it renders Nav, the hero kicker and h1, and the status / network
  error (Req 3.2). The old Intro, StatusBanner, Timeline and Gaps components are removed.
- `src/lib.ts` keeps `ecgPath`, `beatReadout`, `pulseSummary`, `callParts`, `buildQuery`, `clampDate` (behaviour unchanged; `call`
  stays React text with `<wbr />`, never innerHTML) and adds pure `parseReplay(text): { n: number; t: number } | null` ("replayed N
  of T", Req 3.21, 3.22), `heroSub(doc)` (Req 3.20) and `pulseLead(beats)` (Req 3.23). `ecgPath` keeps one continuous green `line`
  (the mock breaks it at 404 beats; Req 3.9 wins) with the amber spikes as a second path on the same x/y; height 150, baseline 82,
  `BEAT_STEP = 12`, so 300 Beats → 3600 px (Req 3.9, 3.10).
- `Nav` (Req 3.3). `Hero` (Req 3.4–3.6, 3.20): kicker, h1, sub-copy, CTAs, `StatusCard`, `HostChips`, `TombstoneScene` (stars,
  moon, ground SVG, fog, tombstone with the mock's noise data-URI and crack SVG); 2 columns ≥900 px. `StatsStrip` (Req 3.21, 3.22):
  4 columns ≥768 px, else 2×2. `Ritual` (Req 3.7, 3.8, 3.23): 5 columns with the connector ≥1024 px, 2 at 600–1023 px, 1 below.
- `Pulse` (Req 3.9–3.14, 3.23): monitor bezel + `HeartMonitor` + property grid (2 columns ≥768 px) + `HonestGaps`. `HeartMonitor`
  puts the SVG in `overflow-x-auto` over a faint rgba `<pattern>` grid, glow on the green path only, both paths in a `<clipPath>`
  whose rect runs the mock's `sweep` (`scaleX` 0→1, `transform-box: fill-box`, origin left, once, `forwards`); under reduced
  motion the rect stays full width (Req 3.9–3.11). The readout is split into spans so non-200 counts and codes are amber (Req 3.12).
- `TryIt` (Req 4.1–4.8): restyled as the terminal panel, behaviour unchanged; date inputs stay `type="date"` with `min`/`max` (the
  mock's text inputs lose); Live_URL origin is `window.location.origin`; body as `{text}` in `<pre class="max-h-96 overflow-auto
  whitespace-pre-wrap break-all">`, never `dangerouslySetInnerHTML` (Req 4.5); a network error replaces the previous result (Req 4.6).
- `Proof` (Req 3.15–3.17, 3.23): three columns ≥768 px (DEAD card, Bolt + "REVENANT", ALIVE card with glow), stacked below with only
  the bolt `<svg>` rotated 90°; `<dl>` rows keep all seven Req 3.15 labels (the mock merges Library and unmodified, shows "Rows" and
  drops Status; Req 3.15 wins); `ran_at_utc` shown as stored (the mock reformats it); DEAD/ALIVE tags show the log `status` (Req 3.16).
- `KiroSection` (Req 3.18): 4 / 2 / 1 columns (≥1024 / 600–1023 / below 600 px). `Footer` (Req 3.19).
- Layout and type (Req 5.2, 5.8): container max-width 1120 px with 20 px padding; no horizontal page scroll from 360 to 1920 px;
  body `text-[15px] md:text-base`, `h2` Cinzel `text-[clamp(26px,3.2vw,36px)]`, sections 72 px apart at ≥768 px and 48 px below, as in the mock (`py-12 md:py-[72px]` on the stats strip, `pt-0` on the sections after it) (Req 5.8).
- Theme: colours per Req 5.1 tokens above; neutral decorative colours from the mock (star white, the moon's lavender-grey gradient, the tombstone's stone greys and engraving colour, the honest-gaps cream text #e8dcc4) are not accents (Req 5.1); no external requests (Req 5.5).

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
- Page: a failed `/api/graveyard` keeps Nav and the hero kicker and h1 and replaces all other sections (Req 3.2); a failed Send shows the error, no status (Req 4.6).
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
