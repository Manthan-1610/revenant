# Revenant

**Resurrect dead cloud APIs from their remains in the Internet Archive.**

Yahoo Finance's CSV API (`table.csv` on `ichart.yahoo.com`) died in 2017, and every script built on it
died with it. Revenant dug up 160 of its archived responses, rebuilt it with Kiro, and proved the
rebuild with property-based tests. A 2013 client library now works again, unmodified.

[Live demo](https://revenant-bkvo.onrender.com) · [Demo video](https://youtu.be/JFGJ5MzUsWM) · [Kiro specs](.kiro/specs/)

![The Revenant graveyard page, live](docs/img/graveyard-live.png)

## Try it in 10 seconds

The live demo serves the revenant at the original path, so only the scheme and host differ from the
dead URL. Months are 0-indexed, as in the original API: `a=0` and `d=0` mean January.

```bash
curl -i "https://revenant-bkvo.onrender.com/table.csv?s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv"
```

```
HTTP/1.1 200 OK
Content-Type: text/csv; charset=utf-8
x-revenant-donor: wayback:ichart.finance.yahoo.com/20161222215700
(other headers trimmed)

Date,Open,High,Low,Close,Volume,Adj Close
2016-01-08,98.550003,99.110001,96.760002,96.959999,70798000,94.849671
2016-01-07,98.68,100.129997,96.43,96.449997,81094400,94.350769
2016-01-06,100.559998,102.370003,99.870003,100.699997,68457400,98.508268
2016-01-05,105.75,105.849998,102.410004,102.709999,55791000,100.474523
2016-01-04,102.610001,105.370003,102.00,105.349998,67649400,103.057063
```

Rows come newest first, as Yahoo sent them. In Windows PowerShell, type `curl.exe` instead of `curl`.

## The ritual

| Stage | What it does | Command | What it writes | Result (committed files) |
|---|---|---|---|---|
| Exhume | Lists captures with the Wayback CDX API and downloads a capped sample | `revenant exhume yahoo-finance-ichart` | `evidence/<slug>/<host>/`, [`index.json`](evidence/yahoo-finance-ichart/index.json) | 160 captures from 3 hosts: 150 data (50 per host), 10 errors, 2004-06-09 to 2017-03-19 |
| Autopsy | Infers the contract from the evidence, deterministically, with no LLM | `revenant autopsy yahoo-finance-ichart` | [`contract.json`](crypt/yahoo-finance-ichart/contract.json), [generated spec](.kiro/specs/revenant-yahoo-finance-ichart/requirements.md) | 14 parameters (9 documented, 5 unexplained), 4 quirks |
| Reanimate | Kiro CLI headless writes the server from the generated spec, then Revenant checks it | `revenant reanimate yahoo-finance-ichart` | [`server.py`](crypt/yahoo-finance-ichart/server.py), [`reanimate.json`](crypt/yahoo-finance-ichart/reanimate.json) | kiro-cli 3.6.2, 34 s, 3 of 3 checks pass |
| Pulse | Hypothesis properties test the running server over HTTP | `revenant pulse yahoo-finance-ichart` | [`pulse.json`](crypt/yahoo-finance-ichart/pulse.json) | PL1–PL6 pass, PL7 and PL8 are gaps; replayed 7 of 160 |
| Haunt | A local proxy routes the dead hostname to the revenant | `revenant haunt yahoo-finance-ichart --victim ystockquote` | [`haunt.json`](crypt/yahoo-finance-ichart/haunt.json), victim run log | ystockquote 0.2.4: DEAD → ALIVE |

**Exhume** reads the [tombstone](tombstones/yahoo-finance-ichart.toml), which lists the three
hostnames that served the API. It waits at least 1 second between Archive requests, retries with
exponential backoff, and treats the Archive's "Temporarily Offline" page as a failure, never as
evidence. It records the timestamp the Archive actually served and a SHA-256 for every capture.
Error captures are capped at 10 and never used as data.

**Autopsy** turns 160 captures into a contract with an evidence count for each fact. Months are
0-indexed (58 captures decide for 0-indexed, 0 for 1-indexed). Rows are newest first (147 bodies, 0
ascending). Two 2004 bodies end with a server comment line such as `<!-- ichart8.finance.scd.yahoo.com
uncompressed ... -->`, and those two bodies have a header and no rows, which is a valid response. The
header changed from `Adj. Close*` (2004–2007, 53 captures) to `Adj Close` (2007–2017, 81 captures).
Autopsy then renders the contract as a Kiro spec where every acceptance criterion cites its
captures. Running it again produces a byte-identical `contract.json` and spec.

**Reanimate** hands that spec to Kiro CLI, together with the donor data: Yahoo's own archived
full-history CSVs for AAPL, MSFT, YHOO and ^GSPC (see [`donor/index.json`](crypt/yahoo-finance-ichart/donor/index.json)).
Revenant then starts the server and runs three checks (`demo`, `unknown_symbol`, `weekly`), plus an
import audit (no violations).

**Pulse** never imports the server. Every expected answer comes from an oracle built from the
contract, the donor files and the archived evidence. PL6 replays archived captures against the
revenant: 7 of the 160 qualify. The other 153 are older-format captures (53), symbols with no donor
(42), non-daily intervals (47), errors (10) and the donor capture itself (1). The committed run used seed 427497097 and 100 examples
per property. The test suite also runs Pulse against mutant servers (oldest-first rows, 1-indexed
months, wrong header, and others) and asserts that each one fails the property it should.

**Haunt** starts the revenant and a mitmproxy forward proxy on 127.0.0.1. The old client is
redirected only through `HTTP_PROXY`. Its code, its installed library and the system's network
settings stay untouched.

## Proof of life

[ystockquote 0.2.4](victims/ystockquote/README.md) (PyPI, August 2013) runs
`get_historical_prices('AAPL', '2016-01-04', '2016-01-08')`, which calls
`http://ichart.yahoo.com/table.csv?s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv`.

| | DEAD | ALIVE |
|---|---|---|
| Run log | [`2026-12-01T003401Z-dead.json`](victims/ystockquote/evidence/2026-12-01T003401Z-dead.json) | [`2026-11-30T075705Z-alive.json`](victims/ystockquote/evidence/2026-11-30T075705Z-alive.json) |
| `HTTP_PROXY` | not set | `http://127.0.0.1:8081` (Haunt) |
| Outcome | `URLError`: the DNS lookup for `ichart.yahoo.com` fails | 5 rows; 2016-01-04 Open 102.610001, Close 105.349998 |
| Library unmodified | true | true |
| Library SHA-256 | `32bbd796…bd19f2` | `32bbd796…bd19f2` |

`call_dead_api.py` checks the installed library's SHA-256 against the published PyPI source before
every run. Haunt recorded one proxied request: `ichart.yahoo.com` → `yahoo-finance-ichart`, status
200, 390 bytes.

## Honest gaps

Pulse reports a gap when the revenant answers with documented "not reanimated yet" behaviour. A gap
is never counted as a pass.

- **PL7 Intervals.** The evidence holds weekly (`g=w`), monthly (`g=m`) and dividend (`g=v`)
  responses. The revenant serves daily rows only. For any other `g` it returns the archived 404 page
  with the header `X-Revenant-Note: interval <g> is not reanimated yet`.
- **PL8 Symbol case.** The dead API accepted lowercase symbols: 2014 captures show `s=cmg`, `s=jbl`,
  `s=rig` and `s=avp`. The revenant returns 404 for `s=aapl`, so an old client that sends lowercase
  symbols still fails.

The fix for both is to change the contract and regenerate the server, never to hand-edit it.

## How Kiro raised the dead

**Spec-driven development.** Each stage was built from its own Kiro spec (requirements, design and
tasks), and the specs cite each other by criterion number.

| Spec | What it specified |
|---|---|
| [exhume](.kiro/specs/exhume/requirements.md) | Project scaffold, Archive client (User-Agent, 1 s rate limit, retries), tombstone loader, deterministic capture sample, evidence index, `verify`; Appendix A lists 24 observed Archive facts (F1–F24) |
| [autopsy](.kiro/specs/autopsy/requirements.md) | Deterministic contract inference (month indexing, headers by year, number format, defaults, errors) and the spec renderer |
| [reanimate](.kiro/specs/reanimate/requirements.md) | The Kiro CLI headless runner, its temporary build workspace, donor fetching, the post-build checks and `reanimate.json` |
| [pulse](.kiro/specs/pulse/requirements.md) | Properties PL1–PL8, the oracle, the gap rules, the mutant servers and `pulse.json` |
| [haunt](.kiro/specs/haunt/requirements.md) | The mitmproxy addon, the host → slug routing table, victim judging and `haunt.json` |
| [graveyard](.kiro/specs/graveyard/requirements.md) | The demo page, `/api/graveyard`, serving the revenant from the same origin, and the Docker image |
| [revenant-yahoo-finance-ichart](.kiro/specs/revenant-yahoo-finance-ichart/requirements.md) | Generated by Autopsy, not written by hand: the 7 requirements the resurrected API must meet |

**Steering.** Five steering docs in [.kiro/steering/](.kiro/steering/) keep every session on the same rules:

- [product.md](.kiro/steering/product.md): the hero API, its verified contract facts, and the priority order.
- [tech.md](.kiro/steering/tech.md): the stack, mandatory Wayback etiquette, donor choices, no network in unit tests, and when an endpoint counts as alive.
- [structure.md](.kiro/steering/structure.md): the layout, slug naming, and the rule that the contract is the source of truth.
- [kiro-headless.md](.kiro/steering/kiro-headless.md): loads only for Reanimate files; always pass `--v3`, keep `--trust-tools` narrow, read `KIRO_API_KEY` from the environment.
- [necromancy-ethics.md](.kiro/steering/necromancy-ethics.md): public interfaces only, no auth-like URL parameters, the client User-Agent, and the `X-Revenant-Donor` header.

**Agent hooks.** Three hooks in [.kiro/hooks/](.kiro/hooks/) run checks without being asked:

| Hook | Trigger | Action |
|---|---|---|
| [evidence-integrity-created](.kiro/hooks/evidence-integrity-created.kiro.hook) | file created under `evidence/**` | runs `revenant verify <slug>` and flags any SHA-256 failure |
| [evidence-integrity-edited](.kiro/hooks/evidence-integrity-edited.kiro.hook) | file saved under `evidence/**` | same check on edit |
| [test-on-save](.kiro/hooks/test-on-save.kiro.hook) | `revenant/**/*.py` saved | runs that stage's `tests/<stage>` folder and reports PASS or FAIL |

**Kiro CLI headless rebuilt the server.** `revenant reanimate` writes
[`reanimate-prompt.md`](crypt/yahoo-finance-ichart/reanimate-prompt.md) next to the generated spec and
runs, in a temporary workspace:

```
kiro-cli chat --v3 --no-interactive --trust-workspace --trust-tools=fs_read,fs_write --output-format stream-json "Read reanimate-prompt.md in this directory and follow it exactly."
```

Kiro is trusted with file read and write only, and the prompt tells it that no shell tool is
available. The donors and the archived 404 page are copied into the workspace, and the prompt forbids
the server from making outbound requests. The committed run used kiro-cli 3.6.2,
exited 0 after 34 seconds (00:03:13 to 00:03:47 UTC), changed nothing outside its scope, and passed 3
of 3 checks. The full stream is in [`reanimate.log`](crypt/yahoo-finance-ichart/reanimate.log).

**`crypt/*/server.py` is Kiro-written and never hand-edited.** The git history of
[`server.py`](crypt/yahoo-finance-ichart/server.py) has two commits, both Reanimate runs. ruff
excludes it in [`pyproject.toml`](pyproject.toml) so that formatting never changes it. To change the
server's behaviour, change the contract and regenerate.

## Run it yourself

Prerequisites: Python 3.12; Node 22 for the UI; `kiro-cli` only for `reanimate`. Network access is
needed only for `exhume`, `reanimate` and package installs. Commands are for Windows PowerShell. On macOS or
Linux, use `.venv/bin/` instead of `.venv\Scripts\`.

```powershell
git clone https://github.com/Manthan-1610/revenant
cd revenant
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -c constraints.txt -e ".[dev,haunt]"
```

Run the stages in order. The evidence and crypt files are committed, so every stage after Exhume
works offline. Autopsy, Reanimate, Pulse and Haunt overwrite the committed records in `crypt/`;
`git diff` shows what changed.

```powershell
.venv\Scripts\revenant exhume yahoo-finance-ichart     # needs network (Internet Archive)
.venv\Scripts\revenant verify yahoo-finance-ichart     # re-hash the 160 captures
.venv\Scripts\revenant autopsy yahoo-finance-ichart
.venv\Scripts\revenant reanimate yahoo-finance-ichart  # needs network and a kiro-cli login (KIRO_API_KEY)
.venv\Scripts\revenant pulse yahoo-finance-ichart --seed 427497097
.venv\Scripts\revenant haunt yahoo-finance-ichart --victim ystockquote
```

Before Haunt, create the victim's own environment once (needs network for PyPI), as in
[its README](victims/ystockquote/README.md). If port 8080 is busy, add `--port 8081` to `haunt`.

```powershell
cd victims\ystockquote; py -3.12 -m venv .venv; .venv\Scripts\python -m pip install -r requirements.txt; cd ..\..
```

Run the graveyard locally, then open http://127.0.0.1:8000:

```powershell
cd web; npm ci; npm run build; cd ..
.venv\Scripts\uvicorn revenant.api.app:app
```

Docker (one container serves the page, `/api/graveyard` and the revenant). These two commands were
not run for this README because the Docker engine on the dev machine was down:

```powershell
docker build -t revenant .
docker run --rm -p 8000:8000 revenant
```

Tests: unit tests never touch the network, and tests marked `live` are deselected by default.

```powershell
.venv\Scripts\python -m pytest -q    # 724 passed, 4 deselected
```

## Repository layout

```
revenant/     Python package: exhume, autopsy, reanimate, pulse, haunt, api (one stage per folder)
tombstones/   one TOML manifest per dead API (Exhume's input)
evidence/     archived captures and their index, per slug and host
crypt/        one revenant per slug: contract, Kiro-written server, donors, run records
victims/      untouched old clients and their DEAD and ALIVE run logs
web/          React + Vite + Tailwind graveyard page
tests/        pytest and Hypothesis tests, one folder per stage
docs/         screenshots and design files
.kiro/        specs, steering and hooks
```

## Ethics

- Revenant uses public archived evidence only and rejects any capture whose URL carries auth-like
  parameters (`crumb`, `cookie`, `token`, `key`, `session`, `email`).
- It is polite to the Internet Archive: at least 1 second between requests, aggressive caching, and
  the User-Agent `Revenant/0.1 (+https://github.com/Manthan-1610/revenant)`.
- It never bypasses a bot wall. Stooq was rejected as a donor because it sits behind one.
- Every capture is stored with its SHA-256; `revenant verify <slug>` re-hashes them with no network,
  and every response names its data source in `X-Revenant-Donor`.

## License

MIT. See [LICENSE](LICENSE).

Built with Kiro for Kiroween 2026.
