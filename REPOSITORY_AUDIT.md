# SignalBridge AI V2 — repository audit

**17 December 2026** · `feature/signalbridge-ai-v2` · baseline `46e8bda45eb070238b6006d0b83cac04eef1ee5b`

**Decision — preserve V1 and build a separate paper-only runtime.** The existing app connects Telegram instructions to an authenticated futures trader. It can resume that trader when FastAPI starts. V2 needs an independent path from public market observations to research, human approval and a simulated ledger. The first milestone should prove that V2 cannot reach exchange accounts or hosted inference, including after a restart with old configuration.

This audit changes only this document. **The current checkout still contains reachable real-order code.** No safety control proposed below has been installed. No current account, exchange mode, session validity, deployed service or open position is inferred from source files.

## 1. Findings that determine the upgrade order

| Priority | Evidence and impact | Required response |
|---|---|---|
| P0 | Starting the API schedules workspace resume. An eligible workspace can start a credentialed trader. New and edited messages can lead directly to exchange mutations. | Give V2 its own entry point, dependencies, storage root, route allowlist and outbound policy. Never resume a V1 trading worker. |
| P0 | Testnet still submits exchange requests. The MEXC configuration rejects sandbox mode. The dashboard also requests private account data while the worker is stopped. | Permit only approved public market reads. Use an internal simulator for both venues. Exclude the legacy account panel and controls from V2. |
| P0 | The existing worker requires a hosted parser key. Unrecognized text can send message context to a provider. The replay CLI can do this too. | Use offline rules and optional local inference. No hosted fallback, provider keys, paid endpoints or automatic upgrade when a quota runs out. |
| P1 | Offline checks reproduced an ORM mapping failure and sensitive input reflection in an HTTP 422 response. Google and password identities also rely on different stores. | Repair and test the identity path and safe error handling before enabling approval actions. |
| P1 | Execution memory, deduplication and limits do not survive a process restart. There is no fill ledger or time-aware market dataset. | Persist decisions, risk reservations, fills and point-in-time inputs before relying on performance metrics. |
| P2 | UI and infrastructure have reusable foundations but center on exchange setup and bot control. | Reuse the visual system and server-side proxy pattern. Redesign navigation, data contracts and account views around research and simulated outcomes. |

P0 blocks running V2 safely. P1 blocks trusting its data or exposing it to a user. P2 covers quality and maintainability. These priorities describe release impact.

## 2. Scope and verification

The branch was already checked out and clean. The baseline has **58 tracked files**. Review covered Python entry points, all API route groups, authentication, Telegram, signal processing, trading, persistence, migrations, App Router pages, configuration templates, manifests, lockfile, tests and launch notes. Line references below refer to the baseline commit.

| Check | Result |
|---|---|
| Python unit tests | **16 passed, 0 skipped** under Python 3.14.2 using the existing virtual environment. Ran unittest discovery on temporary copies of the Python source and tests with a clean application environment, an ephemeral signing secret and external socket connections, DNS and subprocesses blocked. Loopback was allowed for Windows asyncio. |
| Frontend static checks | **Passed** local TypeScript `--noEmit --incremental false` and ESLint `--no-cache` on `app`, `middleware.ts` and `tailwind.config.ts`. Existing generated Next types may participate in type checking. |
| Additional offline checks | SQLAlchemy registered 10 tables but `configure_mappers()` raised `AmbiguousForeignKeysError`. A synthetic invalid login through an in-process FastAPI test client returned the fake password marker in the validation response. A stub registry prevented worker startup. Neither check is part of the committed suite. |
| Secret review | Checked ignored filenames, tracked paths and patterns across **43 locally reachable commits and 147 unique text blobs** from local refs. Reviewed only sanitized classifications of possible credentials. Findings and limits are in §5. |
| External references | Consulted public documentation and security advisories. No market data, exchange accounts, paid APIs, Telegram, OAuth, SMTP or external database services were used for testing. |

No deployment, production build, browser walkthrough, migrations, history replay, live worker startup or exchange order tests were performed. Runtime secret files, session contents and logs were left unopened. Offline test results do not establish production readiness, venue availability, API quotas, profitability or safety of the legacy runtime.

## 3. Existing system

### 3.1 Python and FastAPI

```text
Browser → Next.js /api/bridge/* → FastAPI → session → workspace registry
                                            │
                    filesystem config, logs and BotSupervisor
                                            │
                 Telethon → parser → signal registry → CCXT trader
                                            │
                       exchange actions → result → Saved Messages

Separate startup path: FastAPI lifespan → resume_all → saved run intent → start_bot
Separate identity path: Google callback → SQLAlchemy repository → local session issuer
```

- `main.py:18–31` exports a Uvicorn application and defaults to binding all interfaces. `api_server.py:172–215,665` builds the app at import and `main.py` constructs another. This duplicates initialization and can allocate unused engines. The lifespan of the served app owns background work.
- `api_server.py:290–531` defines **22 operations**. Health exposes a workspace count. Auth covers state, signup, login, recovery, reset, Google start/callback, current user and logout. Protected routes cover status, logs, exchange state, config read/write, start/stop and five Telegram operations. There are no scanner, strategy, paper account, approval or backtest endpoints.
- `workspace_services.py:29–97` lazily builds a config manager, 1,000-entry log store and supervisor per workspace. Resume enumerates workspace directories with configs. `bot_runtime.py:114–121,191–249,289–321` preserves run intent on process shutdown, clears it on explicit stop and rechecks it at restart. This is deliberate V1 behavior, including in tests.
- Locks and service caches are process-local. Multiple API processes can attempt the same resume. A slow parser holds the workspace event lock across external work. Synchronous file access, password hashing and SMTP occur in request paths. Health can be green before worker recovery completes.
- `api_server.py:113–126,449–461,557–589` accepts default-filled sections and replaces non-secret fields on save. Onboarding and settings send broad snapshots. Concurrent edits can overwrite settings. `bot_runtime.py:532–551` warns that restarts are needed, so displayed configuration can differ from the active worker. Prefer versioned, scoped updates plus separate effective-state reporting.

### 3.2 Next.js and dashboard

The lockfile resolves Next.js 15.5.19, React 18.3.1 and TypeScript 5.9.3. The App Router provides landing, login, signup, recovery, reset, Telegram onboarding, settings and dashboard pages. Tailwind, CSS theme variables, icons, status indicators and reduced-motion rules provide a useful starting point.

| Area | What exists | V2 implication |
|---|---|---|
| Data access | `app/lib/signalbridge.ts:155–231` handles activity-based renewal, credentials, errors and 401 navigation. The normal UI passes an empty token and uses the server proxy. A direct-token branch remains. | Keep one same-origin route and generate response types from FastAPI schemas. Prevent any browser bearer configuration. |
| Refresh | `app/dashboard/page.tsx:59–140` polls status and logs every five seconds, then gets exchange state. Manual refresh repeats the logic. Slow intervals can overlap. | Serve cached research snapshots with age, source and partial-failure flags. Pause hidden tabs, cancel stale requests and back off. Never fan browser refreshes out to exchanges. |
| Performance | `app/dashboard/page.tsx:177–179,257–266` sums both P&L figures from **currently open** positions. Closed trades are absent. | Compute realized results from settled ledger entries over an explicit time range. Separate unrealized P&L, fees, funding, equity and drawdown. |
| Layout | Dashboard and settings duplicate `AppSidebar`. `app/globals.css:502–510` hides it at 1023px and below. Header links remain, but account logout is in the hidden sidebar. Settings also has a distinct Telegram logout. The positions table requires 720px with horizontal scrolling. | Share one responsive shell, provide a mobile account menu and compact position cards. Clearly distinguish app logout from disconnecting Telegram. |
| Setup | `app/onboarding/page.tsx:42–108` centers on Telegram. `app/settings/page.tsx:249–277,510–527` requests trading credentials and offers mainnet. The dashboard exposes start/stop. | Let the owner reach research with no exchange credentials, Telegram account or hosted AI key. Exclude legacy setup from V2 routes. |

These mobile findings are from source inspection. No rendered viewport was measured.

### 3.3 Telegram, parsing and context

**Telegram identity.** `bot_runtime.py:323–444,477–531,1383–1421` uses Telethon as a user account. The flow requests a phone code, supports a second-factor password, lists chats and stores a workspace-local session. Pending login is in memory. Status can infer authentication from a file's existence before checking authorization with Telegram. Changing the configured phone can leave the same session path. Require verified identity binding and expiry for pending challenges.

**Message processing.** `bot_runtime.py:557–650,794–1014` reconnects, listens for new posts and edits, collects reply text and serializes processing. Results are sent to the user's Saved Messages. The chat filter selects sources. It does not constitute approval by the owner. There is no persisted approve/reject workflow.

**Parser.** `signal_parser.py:151–250,319–452,459–533,571–623` applies structured-card and shortcut rules first. Other input may go to OpenAI Responses or Groq JSON chat through the OpenAI client. Pydantic validates open, amend, close and cancel shapes, including protective levels. Partial instructions may be resolved later. A valid extraction represents an interpretation of a post. The confidence field, sometimes assigned by a shortcut, provides no measured probability of a profitable opportunity.

**Context.** `signal_context.py:37–65,71–199,201–318` tracks up to 200 signals per chat and supplies up to eight candidates by default. It prioritizes message ID, explicit reference, reply and contextual matches. It checks duplicate active setups and tracks lifecycle from execution results. The single-active fallback can select a signal despite a mismatched symbol. Recovery can also infer the only active exchange symbol (`bot_runtime.py:1294–1320`). Keep this as a suggestion requiring disambiguation. Persist event IDs and revisions. An edit must invalidate any earlier approval.

**Historical replay.** `history_replay.py:41–104,118–209,248–284` reads Telegram history, invokes the parser, synthesizes execution results and writes JSONL, including excerpts by default and optional full text. It measures parsing and context reconstruction. It cannot measure market returns, costs or drawdowns. Reuse its chronological iteration and counters with synthetic fixtures only. Its default session/config resolution also differs from the API's workspace layout.

### 3.4 Exchange connectivity and risk

`trader.py:28–106,249–333` configures ten CCXT futures connectors. Bybit uses linear swaps and advertises sandbox support in the code. MEXC selects swaps with sandbox disabled. A testnet request for that adapter raises a configuration error. There is no verified MEXC execution test. The parser normalizes bare symbols and spot-looking pairs to USDT perpetual form (`signal_parser.py:801–826`), losing the distinction V2 needs.

| Existing behavior | Value and limitation |
|---|---|
| `bot_runtime.py:444–475`, `trader.py:357–391` | A stopped worker can still create an authenticated client to fetch positions, open orders and balances. A balance failure can become null. V2 must read its own ledger and label missing data. |
| `trader.py:485–555,966–1016,1145–1215` | Fixed USDT or percentage of free USDT risk divided by stop distance, capped by free margin after a 2% reserve and bounded leverage. Decimal arithmetic, price geometry, amount precision and market minimum checks are useful. Extract pure functions with explicit unit inputs. |
| `config_manager.py:180–185,214–232` | Code defaults include 3× leverage, 10× cap, fixed 25 USDT risk, 1% alternative, one target and no daily cap. These are legacy defaults, not observed settings or recommended V2 values. |
| `trader.py:555–648,875–941,1207–1215` | Bybit attaches full-position protection using only the first target. Other paths submit protective orders after entry and can fail after entry succeeds. Acceptance is not proof of a fill. Model each simulated lifecycle explicitly. |
| `bot_runtime.py:1070–1115`, `trader.py:685–844,1018–1036` | Replacement cancels before reopening. Symbol-wide cancellation lacks ownership filtering. A replacement can fail halfway or affect unrelated orders. Scope simulated changes to exact account, strategy, order and revision. |
| `trader.py:288,500–527,1001–1016,1401–1418` | The rolling count is an in-memory deque pruned during enforcement. Sizing assumes base units, while a position fallback treats contract size as position count. Distinguish quantity, number of contracts and multiplier. Persist caps across restarts. |

No complete portfolio risk model was found for exposure across positions, accumulated loss, drawdown, liquidity, correlated symbols, funding, fees, slippage, maintenance margin or liquidation. A stop distance alone cannot bound simulated losses across gaps.

## 4. Persistence and identity

| Store | Current responsibility | Problem to resolve |
|---|---|---|
| Local user JSON | `auth_manager.py:118–309` handles password users, generated workspace IDs, reset tokens and session validation. | File replacement does not serialize concurrent read-modify-write operations. Password identities and SQL users do not share one authority. |
| Workspace files | `workspace_services.py:35–57` allocates config, key and activity log. Telethon also keeps session state there. | File persistence depends on the runtime volume. A copy of the workspace can contain both key and ciphertext. Root-level artifacts do not prove a workspace is configured or running. |
| Process memory | Supervisor, pending logins, event locks, registry, rate limits, trade count and recent activity. | Restart loses context and budgets. Multiple workers can diverge. File logs are not a transactional journal. |
| Optional PostgreSQL | `database.py:37–233` defines workspaces, users, memberships, OAuth identities, exchange credentials, Telegram sessions, logs, trades, audit entries and worker runtimes. `workspace_repository.py:31–137` resolves Google identities. | Runtime writes still use files and memory. Trade rows describe actions and order IDs, without a complete cash or fill ledger. No instrument, candle, feature, decision or backtest tables exist. Redis is declared but no active queue was found. |

**Three independent Google sign-in issues**

1. **Confirmed offline.** `database.py:66,76–86` has two membership foreign keys to users. The reverse `User.memberships` relationship lacks the explicit member key. Mapper configuration fails before normal ORM work. Bind the relationship to the member key and test both member and inviter associations.
2. **Source mismatch.** `api_server.py:323–350` passes a mapped user to `AuthManager.issue_session`. `database.py:55–67` lacks the `password_changed_at` attribute read in `auth_manager.py:240–244`. Verification and renewal then look for the subject in local JSON. Use one principal model and one authoritative session version and membership lookup.
3. **Redirect handling.** The auth panel navigates through the proxy. FastAPI emits redirects and sets or clears cookies (`api_server.py:303–350`). The bridge fetch follows redirects by default, buffers the body, copies one cookie header and omits `Location`. It cannot reliably deliver the intended browser flow. Use explicit redirect handling with validated destinations and distinct cookie headers. Test the full sequence with a fake provider.

Google code already checks signed state, expiry, PKCE, nonce, audience, issuer, verified email and optional allowlists (`google_oauth.py:78–206,240–281`). Retain these checks. Treat Google as optional until the full path passes.

**Migration hazard.** `migrations/versions/0001_initial_tenant_schema.py:16–21` invokes current metadata for both creation and wholesale removal. Later model changes can silently change the meaning of the first revision. Startup can also call `create_all_tables`. Inventory any existing schema before migration, preserve applied history, freeze the baseline for fresh installations, use explicit additive revisions and test recovery on disposable databases. Never use the current downgrade as a V2 rollback.

## 5. Security and credential exposure

### What was actually found

- **No confirmed active secret in the Git material scanned.** The review checked locally reachable filenames, common provider prefixes, private-key markers, signed-token shapes, connection strings and credential-like assignments. `alembic.ini:4` and `migrations/env.py:25` contain a credential-shaped loopback database default. The migration loader compares against that placeholder. Replace it with an explicit configuration requirement. No value was reproduced or tested.
- **Sensitive local artifacts exist.** Git ignore checks covered the local environment file, config, master key, user store, Telegram session and activity log. Their presence is a handling risk, not proof of disclosure. Contents, validity, backups, deployment environment, external forks, unreachable objects and remote-only refs were outside scope. Pattern detection can miss custom formats and plain high-entropy values.
- **Ignore coverage needs expansion.** `.gitignore` covers several specific names but lacks blanket coverage for the workspace tree, additional environment variants, session sidecars, temporary config writes and TypeScript build state. `tsconfig.tsbuildinfo` is tracked. Keep runtime data outside the checkout and deployment inputs, preserve the example template, add secret checks to CI and test packaging with synthetic files. If actual disclosure is confirmed, revoke affected sessions and rotate the specific secrets.
- **Confirmed response exposure.** A synthetic short password sent through the isolated login validation path reappeared in its 422 response. `repr=False` does not suppress validation input. The proxy forwards response bodies. This shows reflection to the requester, not a demonstrated third-party disclosure. Use an allowlisted validation error format without input, request body or exception context. Test login, reset, Telegram and config errors with canaries.

### Additional risks and controls

| Priority | Finding | Recommended control |
|---|---|---|
| P0 | `api_server.py:557–585` can change venue or model provider while preserving previous encrypted secrets. `config_manager.py:486–502` prefers generic parser keys. A changed destination may receive credentials intended for another provider. | V2 accepts no exchange or hosted-model credentials. Keep any preserved V1 credentials segregated by provider, workspace and environment. Never transfer them into V2. |
| P1 | `config_manager.py:307–338,451–483` uses atomic saves and Fernet for selected fields. The file can also contain a generated bridge token, Telegram metadata and legacy app fields. `auth_manager.py:385–396` can reuse a root encryption key for signing outside production. | Separate signing and encryption keys, use OS-protected secret storage, restrictive ACLs and encrypted backups. Verify Windows permissions separately. Keep sessions out of exports. |
| P1 | `bridge_logging.py:43–72,135–143` only checks top-level key names. Exception messages, nested structures, chat names and emails can survive. `bot_runtime.py:149–172,817–840` exposes paths or error strings. `google_oauth.py:221–225` includes an upstream error body. | Use structured, allowlisted event fields and stable error codes. Remove internal paths and raw upstream errors. Redact recursively before persistence, HTTP and notifications. Exclude reset URL queries and request bodies from access logs. [OWASP logging guidance](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html) |
| P1 | `auth_manager.py:125–129` enables signup by default. `api_server.py:247–273` trusts a signed workspace claim without rechecking active SQL membership, disabled status or role. `workspace_context.py` is separate from the route dependency. | Use an owner-only default and one server-side authorization service. Recheck user, workspace, role and revocation on every sensitive action. Deny access across workspaces even for guessed resource IDs. |
| P1 | `app/api/bridge/[...path]/route.ts:15–59` relays arbitrary backend GET/POST paths, all cookies and a server bearer. The bearer authenticates the bridge, not the browser user. No explicit origin or CSRF check appears on writes. | Allowlist exact methods and paths, forward only necessary cookies, limit body size and timeouts, set private no-store responses, enforce same-origin/CSRF protection and retain API authentication. [OWASP CSRF guidance](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html) |
| P1 | `production_security.py:109–139` limits per process and client IP. The proxy may collapse users onto one IP. Recovery sends synchronous mail only for known accounts and can return a distinct failure. | Limit by trusted client identity and account, bound storage and use a shared counter if replicated. Queue mail with uniform responses. Never trust arbitrary forwarded headers. |
| P1 | `package-lock.json` pins Next.js 15.5.19 within published affected ranges for [image optimization](https://github.com/vercel/next.js/security/advisories/GHSA-7qx7-33qx-rqx2) and [conditional middleware matching](https://github.com/vercel/next.js/security/advisories/GHSA-v3w4-h9c5-whmh). The current matcher is path-based, without the conditional query matcher described by the latter. | Review the [15.5.31 security release](https://github.com/vercel/next.js/releases/tag/v15.5.31) or a newer supported patched release. Retest routes and auth. Package-range matches do not establish exploitability here. No full dependency advisory scan was performed. |

Positive controls include salted PBKDF2 password hashing, constant-time digest comparison, expiring hashed reset tokens, password-change revocation, HttpOnly SameSite cookies, production host and secure-cookie checks, server-held bearer injection and redacted configuration responses. Preserve these. `middleware.ts:4–25` checks cookie presence only for dashboard and settings. Keep authorization in the backend and provide consistent navigation guards for onboarding too.

## 6. Tests and reuse decisions

| Existing suite | Passing tests | Coverage and blind spots |
|---|---:|---|
| `tests/test_auth_password_reset.py` | 4 | Single-use hashed recovery, session revocation, unknown users and idle timeout. No HTTP error privacy, OAuth, concurrency or workspace isolation checks. |
| `tests/test_trader_margin_sizing.py` | 9 | Five fake-exchange tests for margin and Bybit protection, four for formatting and error handling. Construction is bypassed. No MEXC unit conversion, complete order lifecycle or network policy coverage. |
| `tests/test_workspace_restart_resume.py` | 3 | Shutdown versus stop intent and background lifespan with a stub registry. The API test can skip if dependencies are absent. It ran here. No proof of safe V2 startup or process coordination. |

**Reuse first.** Preserve the tests, workspace scoping concept, Pydantic validation, theme and status components, renewal behavior, Google verification checks, safe notification formatting, fake exchange fixtures and explicit distinction between shutdown and user stop.

**Extract behind interfaces.** Move card parsing and context matching away from provider initialization. `signal_context.py:13` imports `ExecutionResult` from the trader, so even context reuse currently pulls in exchange code. Introduce neutral event types. Extract risk math, precision, geometry and lifecycle rules into deterministic functions. Share them between paper trading and backtesting after unit and contract tests.

**Keep isolated.** Preserve the CCXT execution adapter, private snapshots, hosted parser, historical Telegram CLI, mainnet configuration, legacy workspace files and original launch guides. They must be absent from V2's composition and deployment. The mainnet steps in `GO_LIVE_CHECKLIST.md` and `PRODUCTION_LAUNCH_PLAN.md` are historical context only.

**Maintenance debt.** The supervisor, trader and parser each exceed 1,100 lines. Configuration types and defaults drift between Python and TypeScript. For example, `config_manager.py:198–204` defaults to Groq while `api_server.py:87–93` defaults to OpenAI. Python dependencies have broad ranges and no tracked lock. The isolated run emitted Authlib JOSE and TestClient transport deprecation warnings. There is no tracked CI workflow, frontend test suite or meaningful README runbook. Pin a reproducible environment and document the safe entry point before onboarding anyone.

## 7. Recommended V2 architecture

**Design assumption.** Start with one owner, a modular Python application, one separately launched worker, PostgreSQL and the existing Next.js app. Retain workspace IDs for isolation. Use a database-backed job queue and transactional notification outbox initially. This avoids adding a service for each task. Reconsider Redis and streaming infrastructure only after measuring load. Everything below is a proposal.

```text
Bybit + MEXC public reads → normalize and validate → point-in-time data
                                                        ↓
Public disclosures + permitted text → evidence → features and discovery
                                                        ↓
                                      rules → optional local AI review
                                                        ↓
Next.js ↔ FastAPI ↔ opportunities and risk preview ↔ Telegram notification
                         ↓                               ↓
                   one authenticated approval service ← owner decision
                         ↓
               risk recheck + reservation → paper simulator → journal
                                                   ↑
                isolated historical runs → same strategy, risk and fill logic
```

### 7.1 Enforce the boundary first

- Use a V2 app factory and worker that never import `main`, the V1 app singleton, `BotSupervisor`, `CcxtFuturesTrader` or provider clients. Define a read-only market interface and an in-process simulated broker. Omit authenticated exchange libraries and keys from the V2 deployment. V1 remains in source.
- Allowlist venue host, method and public market path at the transport boundary. Reject redirects outside that policy, signed requests, private endpoints and exchange mutations including testnet. Restrict outbound network destinations separately. Backtesting runs with network disabled. The isolated Telegram notifier has only its own delivery permissions.
- Reject legacy start, private snapshot, mainnet, credential update and hosted inference settings in V2. Do not silently translate old run intent. Split production validation because `production_security.py:34–45` currently requires parser and Telegram app credentials even for research.
- Test startup with synthetic stale V1 config and a saved run flag. Exercise retries, configuration changes, dashboard refresh, crafted model outputs and replay with forbidden transports set to fail the test. Require **zero private exchange calls, zero exchange writes and zero paid calls**.
- Use separate pause controls for scanning and new paper entries. Continue recording the state of existing simulated positions when new entries are paused. On stale market data, suspend fills and clearly mark valuations stale.

### 7.2 Public market research and early discovery

Use free, unauthenticated market feeds first. These are documentation-backed integration candidates, not live connectivity results. Verify limits, history depth, regional availability and terms during implementation. A source that requires payment or private trading access remains disabled.

| Source | First reads and checks |
|---|---|
| Bybit V5 | Use [instruments](https://bybit-exchange.github.io/docs/v5/market/instrument) with linear and spot categories. Paginate linear instruments, filter actual perpetual status and settlement, and handle spot separately. Read [candles](https://bybit-exchange.github.io/docs/v5/market/kline), [tickers](https://bybit-exchange.github.io/docs/v5/market/tickers), [funding history](https://bybit-exchange.github.io/docs/v5/market/history-fund-rate) and [open interest](https://bybit-exchange.github.io/docs/v5/market/open-interest). |
| MEXC futures | Read [contract metadata](https://www.mexc.com/api-docs/futures/market-endpoints/get-contract-info), [contract candles](https://www.mexc.com/api-docs/futures/market-endpoints/get-candlestick-data), [tickers](https://www.mexc.com/api-docs/futures/market-endpoints/get-ticker-contract-market-data) and [public funding, fair price and depth data](https://www.mexc.com/api-docs/futures/market-endpoints). Open interest in contracts needs a multiplier before cross-venue comparison. |
| MEXC spot | Use [public spot markets](https://www.mexc.com/api-docs/spot-v3/market-data-endpoints) and [spot candles](https://www.mexc.com/api-docs/spot-v3/market-data-endpoints/klinecandlestick-data). Track spot liquidity, relative strength and spot/perpetual divergence independently. |

**Data identity.** Initially prioritize linear USDT perpetuals, with spot as a secondary research universe. Key instruments by venue, market type and native instrument ID with versioned base, quote, settlement, tick, quantity step, multiplier, listing status and validity dates. Maintain a reviewed asset mapping for renamed, wrapped and multiplier assets. Do not merge by ticker alone.

**Collection.** Periodically diff instrument lists, preserving first-seen, listing, suspension and delisting times. Pull broad tickers cheaply, then spend the request budget on candles, depth and derivatives data for liquid candidates and a rotating set of new listings. Keep independent venue budgets, pagination checkpoints, deduplication, exponential backoff with jitter, cooldowns and gap repair. Track provider time, observed time and earliest usable time in UTC. Normalize seconds versus milliseconds, ordering, volume units and incomplete bars before publishing.

**Example research policies to evaluate**

| Horizon | Inputs and decision timing | Output |
|---|---|---|
| Intraday | Closed 5m and 15m bars with 1h trend, relative volume, volatility, spread and depth. Compare funding and open-interest changes where available. | A time-limited setup with trigger, invalidation, expected costs and expiry. Recheck price drift before approval. |
| Swing | Closed 4h and daily structure, momentum versus benchmark, liquidity trend, catalyst timing and funding burden. | A multi-day thesis with invalidation, review date and evidence against it. |
| Early altcoins | New listings, sustained turnover acceleration, depth improvement, relative strength, spot confirmation and cross-venue breadth. | A discovery watchlist separate from paper eligibility. Flag thin books, short histories, extreme concentration, conflicting asset IDs and single-source spikes. |

Avoid promoting an asset solely because it rose quickly. Require minimum data coverage, liquidity and freshness for a paper proposal. Calibrate thresholds separately by venue, horizon and asset age using training windows only.

### 7.3 Technical, fundamental, sentiment and AI evaluation

1. **Technical features** should be deterministic and versioned. Keep input windows and values for trend, momentum, realized volatility, volume, spread, depth, funding, basis and open interest. Record reasons for exclusion alongside the ranked list.
2. **Fundamental evidence** can start with public exchange announcements, project release feeds, official token schedules and manually verified supply or unlock records. Store URL, asset identity, publication and capture times, credibility and expiry. Distinguish project claims from independently verified observations.
3. **Sentiment** can start with permitted public headlines and optional explicitly selected Telegram sources. Deduplicate reposts, cap each source's influence, mark promotional language and measure breadth as well as polarity. Keep private content local. Missing evidence is unknown, never a fabricated neutral or positive observation.
4. **Scoring** should separate hard eligibility rules from a transparent rank. Save component scores, missing inputs, weights, strategy version and counterevidence. Compare against a simple technical-only baseline. Keep extraction confidence separate from signal quality.
5. **AI review** can use an optional locally hosted model with no network tools. Feed only sanitized structured evidence. Validate a response containing a thesis, supporting evidence IDs, contrary evidence, uncertainty and an abstention reason. Reject unknown references, stale inputs and attempts to change risk or approval. Persist model and prompt versions. Show a clear rules-only state if inference is unavailable. Never send private messages, credentials or sessions to a hosted API.

### 7.4 Manual approval and paper accounting

**One workflow for both interfaces.** A qualified idea produces a versioned proposal. Display venue, market, side, horizon, data age, entry conditions, quantity and units, leverage, invalidation, targets, estimated costs, loss at the modeled stop and expiry. Mark every action **Paper only**. The owner explicitly approves or rejects each new entry and discretionary amendment or close. The approved simulation plan may include automatic protective exits. Backtests use a separate account namespace and record their assumed approval rule and latency.

Use a dedicated optional [Telegram bot callback](https://core.telegram.org/bots/api#callbackquery) or an authenticated dashboard deep link. Keep Telethon ingestion separate. Bind an opaque, expiring, single-use request to the owner, workspace, chat, action and proposal revision. Verify identities on the server, handle duplicate updates and never trust free text or forwarded messages as approval. Disable paid broadcasts. Notification retries must not generate trades.

```text
draft → pending → approved → risk recheck → reserved → simulated order
           └────→ rejected / expired / superseded         ↓
                                        partial fill → filled / canceled
```

Atomically compare the pending revision and expiry, reserve funds and record an idempotent command. Revalidate market freshness, eligibility, risk and acceptable price drift before simulation. Material changes require a fresh proposal. A timeout never implies consent. Commit the decision, audit record and outbox consistently. A retry returns the original result.

**Simulator rules**

- Use decimal quantities. For a linear contract, base exposure equals contract count times the multiplier. Compute per-contract stop loss from price distance times multiplier plus modeled costs. Round down to the venue step, then recheck notional, margin and risk. Reject unsupported contract types rather than guessing units.
- Enforce configurable per-trade risk, leverage, total open and pending exposure, per-asset and correlated exposure, rolling trade caps, daily loss, drawdown and cooldown. Persist reservations so racing approvals cannot spend the same collateral.
- Model bid/ask, latency, market slippage, limit eligibility, partial fills, cancellations, maker/taker fees and price gaps. Apply funding at its event time, distinguish mark and last price and version maintenance-margin and liquidation assumptions. For spot use cash and inventory with no perpetual funding. Label any approximations and disable unsupported modes.
- Append cash, fee, funding, fill, realized P&L and adjustment events. Rebuild positions and reconcile equity from the journal. Test both long and short, partial exits, funding signs and restart recovery. Never count an accepted order as a fill.

### 7.5 Historical backtesting

Use an injected clock, immutable dataset manifest, configuration hash, code version, model version, seed and starting capital. Replay only evidence **available by the decision time**. Preserve delisted assets and past universe membership. Never backfill old sentiment with today's narrative or assume a current model knew only historical facts. Exclude unverifiable AI features from the historical baseline.

- Warm up indicators, evaluate closed bars and place the earliest hypothetical fill on a subsequent eligible event after latency. If both stop and target occur within one bar, use finer data or a documented adverse-first policy. Flag ambiguity and test sensitivity.
- Track gaps, suspended markets and missing fee or funding history. Skip affected periods or report bounded scenarios separately. Disclose when historical depth is insufficient for realistic fills. Do not manufacture data to extend coverage.
- Split chronologically into training, validation and untouched evaluation windows. Use walk-forward testing and stress fees, spread, latency and slippage. Compare with simple benchmarks over the same universe and dates.
- Report net return, maximum drawdown, exposure, turnover, trade count, win rate, average win/loss, expectancy, profit factor, fees, funding and coverage by venue, horizon and regime. Include rejected signals and reasons. Require identical ledger outputs for identical inputs and reconcile a small hand-calculated fixture before interpreting performance.

### 7.6 Storage, API and mobile experience

| Proposed records | Important invariant |
|---|---|
| Instruments, revisions, universe snapshots, candles, ticker/depth snapshots, funding and open interest | Unique venue instrument, interval and event time per data kind and revision. Keep source units and availability timestamps. |
| Evidence, features, strategy versions, scan runs, opportunities and AI reviews | Immutable links to the observations and code that produced each score. A later edit creates a revision. |
| Accounts, proposals, approvals, risk reservations, paper orders, fills, journal entries and equity snapshots | Workspace and account scoped. Unique decision and fill keys. Transactional state transitions. Projections can be rebuilt. |
| Backtest runs, dataset manifests, metrics, jobs, outbox and audit events | Historical runs cannot write to forward paper accounts. Enforce job leases, retry limits and deduplicated delivery. |

Expose versioned read endpoints for market coverage, ranked opportunities, evidence, portfolio, history, backtest results and worker health. Limit mutations to scoped preferences, watchlists, paper decisions and asynchronous backtest requests. Return timestamps, data-quality flags, stable errors and cursor pagination. Never expose an arbitrary exchange or model proxy.

For mobile, prioritize **Research · Watchlist · Approvals · Portfolio · Backtests** with accessible account settings. Start with a ranked list and filters for venue, market, horizon, freshness and risk. A detail view should link evidence to a price chart and show why the idea could fail. Keep the paper label and decision controls visible. Use compact cards on phones, denser tables on desktop, keyboard navigation, visible focus and non-color status labels. Test at 320, 375, 768 and 1440px, including long asset names, slow connections, empty results, stale data, expiry and session loss.

## 8. Phased implementation roadmap

Each phase preserves the legacy source. Keep V2 in the requested feature branch. A failed gate blocks the next dependent phase. No phase introduces exchange orders or paid inference.

| Phase | Deliverable | Exit criteria |
|---|---|---|
| **0 · Containment** | New V2 composition, configuration, workspace root, deployment manifest and offline test harness. Document legacy entry points. | Boot, restart, dashboard refresh and replay with hostile legacy flags produce zero forbidden calls. No V1 sessions, credentials or run intent are loaded. Legacy tests still pass in isolation. |
| **1 · Identity and data safety** | Fix ORM relationships, unify principals, owner access and revocation, harden the proxy, sanitize errors and logs, review dependencies and establish additive migrations. | Mapper test passes. Fresh and upgrade databases agree. Backup restoration works. Synthetic secret markers never reach responses or logs. Cross-workspace access fails. Google stays disabled until redirect and session tests pass. |
| **2 · Public data and first dashboard** | Bybit and MEXC perpetual catalogs, secondary spot feeds, normalized history, scheduled jobs, data-quality views and a mobile watchlist. | Fixtures cover pagination, units, missing bars, listing changes, retries and duplicate events. Repeated imports converge. Provider outages are visible. No exchange key is needed. |
| **3 · Research and discovery** | Intraday, swing and early-listing screens, transparent ranks, time-stamped fundamentals and sentiment, evidence details and optional local AI. | A saved scan reproduces its ranking. Stale or thin markets cannot qualify. Unavailable sources and invalid AI output degrade visibly to the rules baseline. |
| **4 · Paper ledger and risk** | Deterministic simulator, risk reservations, simulated lifecycle, accounting and portfolio views. Keep user entries disabled until approval gates pass. | Hand-checked fixtures reconcile balances, multiplier conversion, partial fills, fees, funding and gap losses. Restart and concurrent decisions cannot duplicate fills or bypass limits. |
| **5 · Backtesting** | Offline historical runner, dataset manifests, walk-forward comparisons and mobile results. | Replay parity with paper logic on identical events. Tests catch future leakage, ambiguous bars and survivor bias. Costs, coverage, assumptions and benchmark are visible. |
| **6 · Notifications and human decisions** | Optional Telegram delivery, dashboard inbox, expiring approvals, durable outbox and decision history. | Wrong actor, wrong chat, stale revision, expiry and replay are rejected. Simultaneous approvals yield one paper command. Delivery failures never imply consent. |
| **7 · Personal release** | Responsive and accessibility checks, operational metrics, backup drill, dependency and secret checks, recovery guide and paper-only acceptance test. | Fresh installation works without legacy secrets. Demonstrate discovery → evidence → approval → simulated fill → exit → reconciled results. Repeat across restart and source outage with zero forbidden network activity. |

**Rollback and preservation.** Keep V1 data untouched. Import only reviewed non-secret preferences into a separate V2 store with a dry-run summary and an idempotent mapping. Do not migrate keys, sessions, pending instructions, open exchange positions or resume flags. Before each schema change, test backup restoration and forward repair. Roll back to a previous paper-only build or stop V2 safely. Never auto-start V1 as a recovery action.

**First end-to-end demonstration.** Demonstrate a credential-free V2 process that displays one synthetic Bybit perpetual, one MEXC perpetual with a non-unit multiplier and one spot instrument. Show the source timestamp and reject a stale proposal. Prove that opening the dashboard, restarting the process and submitting the same paper decision twice cannot contact an exchange account. Use this fixture as a regression check throughout development.
