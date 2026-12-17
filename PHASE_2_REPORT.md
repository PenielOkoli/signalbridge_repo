# SignalBridge AI V2 · Phase 2 verification

17 December 2026 · `feature/signalbridge-ai-v2` · Local Windows checkout

## Delivered

The V2 dashboard remains an offline loopback application for a single owner. Public data collection is an explicitly enabled second process. The two processes share only the separate market cache. The collector has no owner login, V1 adapter, exchange account, exchange SDK, order interface, hosted inference, Telegram, scoring or execution code. No new package installation was needed. No V1 source, real owner record, backup or credential was changed. No commit, push or deployment was made.

| Area | Files under v2 unless noted |
|---|---|
| Collector and isolation | signalbridge_v2/collector.py, public_http.py, feeds.py, intervals.py |
| Market store | signalbridge_v2/market_store.py, .gitignore |
| Authenticated routes and UI | signalbridge_v2/app.py, identity.py, dashboard.py, dashboard.html, market_views.py, markets.html, markets.js, markets.css, __init__.py |
| Offline regression tests | tests/test_markets.py and tests/market_samples.json |
| Repository documentation | [Setup](V2_SETUP.md), [architecture](V2_ARCHITECTURE.md), [database](V2_DATABASE.md), [market specification](MARKET_DATA_SPEC.md), [field mapping](EXCHANGE_FIELD_MAPPING.md) and this report |

## Run locally

Windows Git Bash, from an installed Phase 1 environment. No owner reset is required. See [setup](V2_SETUP.md) for fresh installation, recovery, offline health checks and first-time bootstrap.

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -B -m signalbridge_v2 migrate
.venv/Scripts/python.exe -B -m signalbridge_v2 --port 8021
```

Open [Markets](http://127.0.0.1:8021/markets) and sign in. For optional public updates in a second terminal run the following.

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -B -m signalbridge_v2.collector --public
```

For verification run the offline test suite first. The last command below is a separate live public check. Run it only with the continuous collector stopped.

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -I -B -m unittest discover -s tests -v
.venv/Scripts/python.exe -B -m signalbridge_v2.collector --public --smoke
```

## Evidence

| Check | Result |
|---|---|
| V2 offline tests on Python 3.11 | 43 passed in 155.173 seconds, 0 failed and 0 skipped. Includes 26 existing and 17 new tests. |
| V1 regression suite on Python 3.14.2 | 16 passed, 0 skipped. Temporary source copy with synthetic environment, no user state and outbound calls blocked. |
| Free public smoke | 37 passed, 0 skipped on the final Git Bash run. Each of four feeds returned metadata, tickers, six BTC candle intervals and depth. MEXC perpetual funding detail also passed. |
| Public pagination | Four 300-hour BTC/ETH perpetual series. Each had 299 completed bars plus one forming bar. All four aligned returns and both MEXC schedules were available. |
| Browser | Temporary Edge profiles and synthetic owner. Mobile-width sign-in, chart readout, automatic DOM refresh, watchlist save. Desktop forced-dark comparison, chart and same round trip. |
| Synthetic scale | 4,000 instruments. Markets, quality, comparison, losers and spot page two rendered with 30 rows each in 266–516 ms in one local run. This measures server-side rendering only. |
| Dependency and source checks | pip check, Node syntax check for markets.js and git diff --check passed. Windows line-ending notices only. |

The market tests use selected public example fields from MEXC's official ticker pages and synthetic responses. They cover request rejection, direct HTTPS behavior, scoped access, percentage and contract conversion, malformed values, migration and refusal, transaction persistence, time and gap handling, retention, independent failures and recovery, locking, throttling, owner authentication, CSRF, idle expiry, dashboard restart and backup separation. Phase 0 and Phase 1 test sources stayed unchanged. Expected simulated outages print controlled error labels.

An isolated public catalog check observed the following active USDT counts. Every retained active instrument in that sample matched a valid ticker. These point-in-time counts reflect the local filters.

| Venue | Perpetual | Spot |
|---|---:|---:|
| Bybit | 847 | 381 |
| MEXC | 1,108 | 1,182 |

### Failures investigated

- The first sandbox probe could not connect. Direct approved public requests succeeded. No alternate host, proxy, private data or account was used.
- The initial smoke found a Decimal binding failure for Bybit OI value. It is now stored as decimal text. A regression case and the repeated public smoke passed.
- An initial offline run reported 40/41 passing. The test expected one HTTP page for a 300-bar job with a 200-bar page limit. It now verifies the two exact disjoint windows and one depth and funding call despite duplicate demand.
- A first ad hoc scale check replaced a static return calculation with a mock object. A temporary store using the actual implementation resolved that harness error.

### Accuracy and limits

The new BTC and ETH samples supported a calendar-day reference for MEXC perpetual native changes. BTC aligned hourly returns were +4.0244% and +4.0082%. ETH aligned returns were +5.6492% and +5.6493%. The [investigation and official links](EXCHANGE_FIELD_MAPPING.md) explain why the prototype discrepancy cannot be proved retrospectively.

All configured public route families were verified in the final public smoke. Non-empty Bybit continuation cursors, failure paths and delisting behavior were exercised through fixtures or local simulations where applicable. No outage was induced at an exchange. No prolonged soak, disk exhaustion test, operating-system security audit or exhaustive per-symbol data validation was performed. High detail demand can slow refresh. Tests used temporary storage and did not seed the owner's database. The market watchlist remains local and outside owner backups. A stale or missing market observation never falls back to example prices.

The implementation stops at Phase 2. Risk controls remain illustrative and execution remains disabled.
