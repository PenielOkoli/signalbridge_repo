# SignalBridge AI V2 · Phase 3 architecture

## Discovery boundary

```text
Optional public collector ────► market SQLite ◄─── scanner demand leases
                                     │                       ▲
                                     └──► offline scanner ───┘
                                                 │
                                                 ▼
Owner session → authenticated FastAPI ───► research SQLite (read-only views)
```

The independent scanner launcher installs the CPython offline guard, acquires an OS file lock and runs one bounded scan at a time. It imports no public transport, collector, web app, identity service or V1 runtime. `scanner.py` reads the local universe and writes bounded collector demand. `discovery.py` calculates deterministic, decimal-safe observations. `research.py` owns time series, episode state, immutable snapshots and separate outcome records. Public network permissions remain exclusively in the opt-in collector.

Only the existing owner-authorized request handler exposes GET `/discovery`. The current, historical and detail views share one navigation entry. They use `discovery_views.py`, local templates, the existing chart renderer and same-origin polling. Polls check expiry without renewing idle sessions. There is no HTTP scanner control endpoint. Refreshes neither trigger scans nor create collector demand. The original owner store and 32 MiB backup format remain unchanged.

See [scanner tiers](SCANNER_SPEC.md), [scoring](DISCOVERY_SCORING.md), [research design](RESEARCH_EVALUATION.md) and [Phase 3 verification](PHASE_3_REPORT.md).

V2 is a local, single-owner FastAPI application. It serves server-rendered HTML and a protected JSON status endpoint. SQLite stores identity and preferences separately from public market data. The dashboard starts no worker. There is no execution client, hosted AI adapter, Telegram client, external identity service or Next.js proxy.

```text
Windows Git Bash → dedicated V2 launcher → CPython offline guard
                     ├─ migrate / bootstrap / recover / backup / restore
                     └─ Uvicorn on 127.0.0.1 → FastAPI
                                               ├─ public health and account forms
                                               └─ session + owner check → protected views
Both paths → Store transaction → independent SQLite database + activity history
                              → restricted backup directory for logical snapshots
```

## Public market boundary

```text
Explicit collector --public → scoped audit hook → HTTPS GET → Bybit / MEXC
                           → adapters → .market/markets.sqlite3
Offline FastAPI → owner check → cached market views + local canvas
                → CSRF check → watchlist and bounded detail demand
```

`collector.py` runs independently. Its two workers use `public_http.py` and `feeds.py`. Neither network module is imported by the dashboard. The shared interval definitions and SQLite repository have no networking dependency. Only the offline process accesses owner state. `market_views.py` provides filtered snapshots and display context. The local chart and polling code run under the existing script hash policy with connect-src limited to self. No third-party resource is needed.

Polling and /status check the session and absolute and idle deadlines without renewing idle time. Market writes occur inside the owner authorization scope but commit to a separate SQLite file. No cross-file atomic transaction is assumed. Data quality is independent of dashboard health. [Market specification](MARKET_DATA_SPEC.md) defines the trust boundary, refresh cycle and normalization. [Field mapping](EXCHANGE_FIELD_MAPPING.md) lists every public endpoint.

## Containment retained

- Use [the supported startup command](V2_SETUP.md). The module entry point builds the asyncio loop for Windows before installing the offline hook. CLI maintenance installs the guard before loading storage and identity services. The app factory itself has no module-level instance and never changes another caller's interpreter.
- In the dashboard, `offline.py` rejects audited client connects, DNS resolution, datagram sends, non-loopback binds and common subprocess calls. No public binding, proxy trust, reload, interactive API docs, access log, WebSocket server or dashboard worker is enabled. No V1 runtime, session, key, hosted inference or account adapter is imported.
- `config.py` reads only the supported capital seed. Other V2-prefixed settings cause refusal. V1 settings cannot override policies or cause a restart. No environment files are loaded. The application has no credential entry fields for integrations.
- The guard protects the supported Python runtime. It does not isolate hostile native code or compromised dependencies. The checkout, interpreter, browser, Windows user and storage hierarchy must be trusted. No firewall or deployment changes were made.

## Identity and security

### Establishing the owner

The local bootstrap command generates a 256-bit random code. Only a SHA-256 digest, purpose and expiry are stored. New codes replace the previous ticket. Codes are valid for ten minutes. A successful setup atomically creates the singleton owner, consumes the ticket, creates a new session and logs the decision. A second submission cannot create another owner even if it races the first.

The owner has a fixed role and signs in using a password without a public username. Passwords use Argon2id with 64 MiB memory, three iterations, two lanes, a random 16-byte salt and a 32-byte result. The database stores the PHC-encoded verifier. The password length policy is 15–256 characters. No passwords or codes are written to logs. The [OWASP password storage guidance](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) and [cryptography Argon2id API](https://cryptography.io/en/latest/hazmat/primitives/key-derivation-functions/#argon2id) informed the implementation.

Local recovery uses a separately scoped code. Success replaces the password, consumes the ticket and invalidates every session in one transaction. The CLI is the root of trust. This mechanism cannot protect against someone already able to modify the installation or account database.

### Sessions, CSRF and throttling

- A successful login creates a fresh 256-bit random opaque token. Only its digest is stored. Each protected operation joins the session to the singleton owner, requires an initialized password and checks expiry. The owner transaction stays open during protected work. Market storage uses a separate connection. No owner ID from the browser selects the principal.
- Sessions expire after 30 minutes idle or 12 hours absolute. They survive a restart until revoked or expired. Sign out deletes the current record. A distinct numeric row ID allows the owner to revoke another session without exposing a bearer token.
- Cookies are host-only, HttpOnly, SameSite Strict and scoped to the root path. This is a loopback HTTP app. Cookies do not set Secure. Cookies are shared across ports on a host, so do not run untrusted services alongside it. No public-network use is supported.
- A random per-process signing key binds the form HMAC to the authenticated token or an anonymous HttpOnly cookie. Every POST requires the form proof and a matching loopback Origin, including the actual port. Requests with a missing or null Origin fail. Old forms must be refreshed after restart. Same-origin referrer policy supports native browser form submissions. See [OWASP CSRF prevention](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html).
- Five failed credential or code verifications within five minutes block that action until old failures expire. Counters are scoped to login, setup and recovery and survive restarts. A malicious local user can still cause temporary lockouts.
- The server accepts bounded URL-encoded forms only, rejects duplicate and unknown fields, and returns safe error messages. Request data is never interpolated into validation responses. Jinja2 escapes template variables. Only a fixed, hash-authorized local script runs for busy states and duplicate-submit prevention. Forms still work when scripts are disabled.
- Activity events use fixed labels and UTC epoch seconds. Settings changes log affected field names without their values. Times are displayed in Africa/Lagos using timezone data. No passwords, raw codes, session identifiers, request bodies or exception payloads enter the activity history.

## HTTP routes

| Route | Access and behavior |
|---|---|
| GET `/health`, `/dashboard.css` | Public local health, version and bundled stylesheet. |
| GET and POST `/setup`, `/login`, `/recover` | Public account forms. Setup and recovery require short-lived CLI codes and all submissions require CSRF checks. |
| GET `/`, `/status` | Owner dashboard and JSON snapshot. Unauthorized browser navigation redirects to the appropriate form. Unauthenticated status requests return 401. |
| GET and POST `/settings` | Read and atomically update the eight validated financial settings. |
| GET `/security`, POST `/sessions/revoke`, POST `/logout` | Inspect sessions, revoke another session or end the current session. |
| GET `/activity` | Owner-only list of recent local security and configuration events. |
| GET and POST `/backups` | List local snapshots and create a new one. Restore is restricted to the CLI. |
| GET `/markets`, `/watchlist`, `/comparison`, `/quality`, `/instrument` | Authenticated local data. Poll mode returns 401 after expiration. |
| POST `/market-action` | Owner and CSRF required. Add or remove a watch, request a chart or request depth by numeric local instrument ID. |

## Changes from V1

| Legacy issue | V2 treatment |
|---|---|
| Two user stores and mismatched session fields | A single SQLite principal and foreign-keyed sessions replace the mixed JSON and OAuth paths. |
| Ambiguous ORM relationships and dynamic schema creation | Explicit versioned SQL statements and one owner reference. V1 ORM and V1 migrations remain untouched. |
| Credential-bearing proxy and broken OAuth redirect handling | Browser forms use exact same-origin paths directly. No server bearer bridge, Google sign-in or public registration exists. |
| Validation errors reflected synthetic secrets | Explicit bounded form parsing, allowlisted fields, controlled messages and field-name-only audit events. |
| On-start trading resume and private account refresh | Only database migrations run at startup. Dashboard refresh reads local preferences and session state. |

See [V2_DATABASE.md](V2_DATABASE.md) for migrations, storage invariants and recovery procedures.

## Financial settings

| Setting | Default | Illustration at $100 |
|---|---:|---:|
| Core asset risk | 0.5% | $0.50 |
| Small-cap risk | 0.25% | $0.25 |
| Maximum combined open risk | 1% | $1.00 |
| Daily loss limit | 1.5% | $1.50 |
| Weekly loss limit | 3% | $3.00 |
| Review drawdown | 5% | $5.00 |
| Suspension drawdown | 10% | $10.00 |

Starting capital defaults to $100.00. Currency is USD, timezone is Africa/Lagos, execution mode is paper only and hosted AI is disabled with zero expenditure. The database constrains these fixed values. There is no execution code, even for simulated orders. Risk thresholds are experimental preferences and are **not enforced**. The dashboard uses Decimal math to illustrate each rate against starting capital.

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

The contracts reserve boundaries for later review. The Phase 3 scanner consumes richer time-indexed records independently of these small protocol declarations. No scoring output is wired to a trading or notification interface.
