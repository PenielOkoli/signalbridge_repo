# SignalBridge AI V2 · Phase 0 architecture

**Boundary.** One local process serves synthetic status. It has no exchange or model client, trade mechanism, worker, background schedule, database connection, Telegram session, or V1 import. Paper-only identifies the intended domain. **All execution, including simulated execution, is disabled in Phase 0.**

```text
Git Bash → python -m signalbridge_v2
                │
                ├─ validate V2 environment
                ├─ create asyncio loop → install process guard
                └─ create_app() → validate settings and reserve empty .state
                           │
                 Uvicorn on 127.0.0.1
                           │
         ┌─────────────────┼───────────────────────┐
      /health           /status              / and /dashboard.css
       local API       synthetic snapshot     local HTML and CSS
```

## Startup, permissions and storage

- `v2/signalbridge_v2/__init__.py` declares the version. Importing the package has no startup side effects. `__main__.py` validates settings early, lets Windows asyncio create its local wakeup sockets, installs the process guard and starts one loopback-only Uvicorn server. There is no reload, proxy header trust, access log or WebSocket service.
- `offline.py` uses a CPython audit hook to reject audited outbound connects, resolution, datagram sends, common process launches and non-loopback binds. The hook is process-wide and cannot be removed normally. It belongs in the dedicated launcher. Never wrap V1 with it.
- `app.py` exports the independent factory `signalbridge_v2.app.create_app()`. Factory validation also runs when called independently. The factory alone does **not** install a process guard in another caller's interpreter. The supported startup command in [V2_SETUP.md](V2_SETUP.md) installs it. There is no module-level app instance.
- `config.py` inspects environment names and reads only the one supported V2 setting. Unknown V2 settings fail closed without displaying values. The app never looks up V1 keys, imports dotenv, searches for a config file or accepts a workspace location. Inherited operating-system environment variables may still exist in the process. Use a separate clean shell.
- Storage is resolved from the V2 package location to `v2/.state`, independent of working directory or workspace IDs. The directory must be empty and cannot itself be a symlink or Windows reparse point. Only directory metadata and the presence of entries are checked. There are no persisted decisions, balances or recovery flags. Restart builds a fresh snapshot.
- This is application-level containment. CPython audit hooks do not isolate arbitrary hostile code, native extensions or compromised dependencies. The interpreter, checkout and parent directories must be trusted. No operating-system firewall rule, network namespace or deployment was installed. Keep broader egress blocked at the OS level if a stronger boundary is needed.

## HTTP surface

| GET path | Result |
|---|---|
| `/health` | Local health and system version. No dependency probes. |
| `/status` | Health, version, paper-only flag, execution and data mode, synthetic starting capital, timezone, venue status, AI budget and spend, and risk settings with an enforcement flag. |
| `/` | A server-rendered dashboard built from the same snapshot as the JSON endpoint. |
| `/dashboard.css` | Bundled responsive styles. |

There is no catch-all proxy, mutation route, interactive API documentation or OpenAPI route. Host checks allow only `127.0.0.1` and `localhost`. Responses prevent caching, embedding, script execution and third-party resources. Refresh is a same-origin navigation. The dashboard contains no JavaScript, remote fonts, analytics, images or account requests. Its decorative SVG has no financial meaning.

`dashboard.py` renders fixed, local `dashboard.html` and `dashboard.css`. Template inputs are constrained to internal labels, version, generated SVG and validated numeric values. The template performs no general HTML escaping. Use an escaping renderer before introducing arbitrary text or research content.

## Experimental settings

| Setting | Default | At $100 starting capital |
|---|---:|---:|
| Core asset risk | 0.5% | $0.50 |
| Small-cap risk | 0.25% | $0.25 |
| Maximum combined open risk | 1% | $1.00 |
| Daily loss limit | 1.5% | $1.50 |
| Weekly loss limit | 3% | $3.00 |
| Review drawdown | 5% | $5.00 |
| Suspension drawdown | 10% | $10.00 |

`Decimal` values originate from strings. Rates are percentage points. Each USD illustration uses starting capital × rate ÷ 100, rounded half up to cents only for display. The API serializes monetary values and rates as strings to preserve precision. The timezone label is `Africa/Lagos`. No daily or weekly reset clock exists.

**Implemented controls.** The CLI permits only offline operation and loopback binding. Neither real nor testnet orders can be submitted through the app. Bybit and MEXC are offline by design. AI budget and expenditure are fixed at $0.00 because no AI adapter exists. These fields describe the local runtime and do not measure an external billing account.

**Configured only.** The seven risk settings describe future policies. There is no account equity history, sizing function, risk reservation, loss counter, suspension action or drawdown calculation. The status explicitly returns `risk_enforced: false`. The USD examples do not define a future drawdown reference point.

## Minimal interfaces

`ports.py` contains structural Python protocols and two immutable inputs. An instrument distinguishes venue, perpetual versus spot, and symbol. A synthetic or future observation carries a decimal price and observation time. These declarations have no registered implementations and are not invoked by startup.

| Interface | Contract |
|---|---|
| `PublicMarketData` | Read one observation without an account. |
| `MarketScanner` | Select instruments from supplied observations. |
| `Research` | Analyze an observation. |
| `RiskManagement` | Assess proposed loss and open risk. |
| `SimulatedExecution` | Simulate a decision against an observation and quantity. No exchange submission interface exists. |
| `PaperPortfolio` | Report simulated equity. |
| `DecisionJournal` | Record a decision ID and rationale. |
| `Notifications` | Accept a notification for future delivery. |
| `HistoricalBacktest` | Replay supplied observations with synthetic capital. |

The contracts reserve boundaries for later review. They do not define fill behavior, data sourcing, authorization or a complete accounting model. See [the Phase 0 report](PHASE_0_REPORT.md) for test evidence and remaining work.
