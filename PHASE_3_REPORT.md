# Phase 3 verification · Automated opportunity discovery

17 December 2026 · feature/signalbridge-ai-v2 · starting commit 67081ea · scanner 3.0

## Scope

An independent offline scanner reads public observations, allocates a rotating shortlist, queues additional history through the existing controlled collector and evaluates completed evidence. A separate research database preserves current and historical assessments and subsequent observed price movement. The protected Discovery page groups status, shortlist, active candidates, emerging markets, bullish and bearish observations, unusual volume, positioning, range events, risk warnings, rejected candidates and snapshot history. Evidence panels include a local as-of chart.

This is research only. Execution, including simulated execution, remains disabled. No AI provider, paid feed, private exchange API, Telegram integration, external deployment or V1 runtime was used. No new dependency was required. No commit or push was made.

## Readiness and migration

A read-only pre-implementation inspection found market schema 2 with 3,572 instruments, 3,518 latest quotes, 17,595 funding and 17,595 open-interest rows. There were zero candles or book snapshots. The latest table had no price, spread or turnover series. Prior funding and OI rows had no separate availability timestamp. The scanner therefore starts its own time-aware samples. It never backdates those latest quotes.

The local cache was changing during verification. A later disposable SQLite copy held 27,370 rows each for funding and OI. The migration preserved the counts of instruments, quotes, funding, OI, candles and watches. The first offline pass on that copy took 857 ms. It counted 3,572 instruments, 54 invalid or unavailable entries and 995 eligible instruments. Among the 60 selected there were 46 warming, 14 high risk and **zero active discoveries**. A shortlist can contain explicit high-risk exploration candidates. This result validates cold-start behavior, not market efficacy.

The original installation was left at market schema 2. Stop older processes before launching the new binaries. Market schema 3 and the research database initialize automatically. The existing owner database is independent.

## Test evidence

| Check | Result |
|---|---|
| Windows Git Bash V2 suite | 59 passed in 162.111 seconds, 0 failures, 0 errors, 0 skipped |
| Existing security and market regression coverage | 12 containment, 14 identity and 17 market tests passed. The market migration assertion now expects version 3. |
| New offline discovery coverage | 16 tests passed, including CLI restrictions, locking, pagination, authenticated views, non-mutating refresh, rotations, eligibility, risk, look-ahead rejection, lifecycle, missing, delayed and delisted outcomes. |
| Collector handoff | Mock public transport confirmed separate 5m, 1h and depth requests, deduplication and immediate expansion to the larger owner-requested history window. |
| Mobile browser | Headless Edge at a 410-pixel requested width with synthetic owner and data. Login, active discovery list, evidence, chart readout, local refresh and sign-out passed. |
| Continuous service | Two scans at a 30-second interval in a disposable installation. Invoking the registered SIGINT handler stopped the loop and allowed the lock to be reacquired. |
| Source and environment | pip check and git diff --check passed. Git reported Windows line-ending notices only. Research state and lock are ignored. |

The test monitor denies legacy configuration and external connections. Synthetic outages intentionally print controlled errors. No live public smoke was required or run for Phase 3. Public samples were read from the local cache. No user account, actual session or credential was required for the checks.

### Scale experiment

The supplied offline benchmark builds four synthetic groups of 1,000 catalog instruments, runs a cold scan, seeds the selected 60 with 49 completed 5m bars and both 24-hour hourly endpoints, then runs three warm passes. A separate pass measures Python allocations with tracemalloc.

| Measurement | Observed |
|---|---:|
| Cold pass, internally timed | 416 ms |
| Warm passes including call overhead | 557, 400, 555 ms |
| Peak traced Python allocations during measured pass | 15,713,997 bytes |
| Research database after short run | 2,338,816 bytes |
| Synthetic mean completeness | 74% |

The longest measured warm pass used less than 1% of the 60-second interval. This supports local feasibility for this short workload. It excludes exchange response time, native process memory, sustained retention load and long-term outcome backlogs. Synthetic qualifying observations have no financial interpretation.

### Corrections during verification

- The initial exploration slice could overlap the entire leading group. It now rotates from outside the leading allocation.
- Early test data omitted nullable ticker keys and assumed deserialized score text was a Decimal. The fixtures now match the storage boundary.
- A synthetic non-loopback bind was intercepted by the test harness before the scanner hook. The check now uses an audited loopback connect that the harness permits and the scanner must deny. It sends no packet.
- A handoff check expected one request per owner timeframe. The 300-period owner window requires two 200-period-or-smaller pages per frame. The final test verifies the four requests.
- A first inline benchmark invocation had a Git Bash quoting error. The documented benchmark runs as a standalone script.

## Operating commands

Use [V2_SETUP.md](V2_SETUP.md) for installation and the separate dashboard and optional public collector commands. In an additional Git Bash terminal choose one scanner mode.

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -B -m signalbridge_v2.scanner --once
.venv/Scripts/python.exe -B -m signalbridge_v2.scanner --interval 60 --limit 60
```

Run the tests independently.

```bash
cd "/c/Dev/Business idea project/v2"
.venv/Scripts/python.exe -I -B -m unittest discover -s tests -v
.venv/Scripts/python.exe -B tests/benchmark_scanner.py
```

## File inventory and limitations

- Added scanner.py, discovery.py, research.py, discovery_views.py and discovery.html under v2/signalbridge_v2. Updated collector.py, feeds.py, market_store.py, market_views.py, dashboard.html, markets.css, __init__.py and v2/.gitignore.
- Added test_scanner.py and benchmark_scanner.py under v2/tests. Updated test_markets.py for the additive schema.
- Updated [setup](V2_SETUP.md), [architecture](V2_ARCHITECTURE.md), [storage](V2_DATABASE.md) and [market data](MARKET_DATA_SPEC.md). Added this report, [scanner specification](SCANNER_SPEC.md), [scoring](DISCOVERY_SCORING.md) and [research evaluation](RESEARCH_EVALUATION.md).

No score calibration, profitability study, physical handset audit, 72-hour live wait, disk exhaustion test or prolonged soak was performed. The five horizons were tested with synthetic time. Asset equivalence uses a small explicit registry. An older listing with unknown metadata can be classified under the smaller-market policy, and first-seen time on upgrade is approximate. Finite public data, gaps and throttling can leave candidates warming. Sampling can miss intraperiod extremes. Research records are outside owner backups and subject to local retention and storage limits. Existing risk preferences still do not execute orders or manage positions.

Implementation stops at Phase 3.
