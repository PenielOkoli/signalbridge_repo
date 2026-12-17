# Phase 2 market data specification

## Trust boundary

The [dashboard and collector commands](V2_SETUP.md) run in separate CPython processes. A browser cannot enable or start collection. The existing dashboard guard remains installed. The only browser requests for refresh are same-origin GETs to the current protected page with poll=1. An expired session returns 401. No market GET creates collection demand. Chart selection, watch changes and depth requests require a current owner session, matching Origin and CSRF proof. Automatic refresh never writes last_seen. Session checks remain active on every refresh.

The optional collector requires the exact --public switch. Its package imports no owner store, configuration loader, web app or V1 integration. It opens only market storage for application state. A CPython audit hook blocks ordinary opens of .state, .env and legacy session/config paths, rejects socket binds and inherits the offline guard's outbound and subprocess denials except for two narrowly scoped operations.

1. DNS lookup of an approved host on port 443 on the calling thread.
2. Connect that thread's specific TCP socket to a public, non-multicast resolved IP on port 443. The grant is cleared immediately. TLS uses system trust and hostname verification against the original official name.

The [exact host, path and parameter allowlist](EXCHANGE_FIELD_MAPPING.md) is implemented by public_http.target. The transport constructs GET requests with no request body, credentials, exchange keys, custom caller headers, cookies, signatures or redirects. It uses direct HTTPSConnection without environment proxies or netrc. No URL argument exists. Unknown operations and extra parameters fail. Detail symbols require a 1–36 character ASCII alphanumeric base and the product's fixed USDT suffix. This deliberately omits some Unicode or punctuated symbols. Bybit cursors are length and character restricted and URL encoded. Candle bounds are positive integer milliseconds before 2100 and at most 500 intervals per request.

This is a guard against programming errors in trusted code. The hook cannot inspect encrypted paths, confine native code, stop hostile code in the interpreter, validate a compromised certificate authority or prevent same-user filesystem tampering. The allowlist at request construction is essential. Public requests disclose the IP address and selected markets to exchanges, and DNS uses the host resolver. Protect local storage, Python, system trust, clock and browser. No firewall rules, proxy workarounds, service registration, remote server or paid service are required.

## Collection cycle

| Work | Target | Scope |
|---|---|---|
| Catalog | startup and every 6 hours | Complete allowed universe per product |
| Bulk ticker | 20 seconds after success | All active catalog matches, including funding and OI when supplied |
| Funding and OI records | first accepted observation in each UTC 2-minute bucket | Perpetuals with non-null fields |
| Funding schedule | 120 seconds | MEXC perpetual hourly demand only |
| History | 30, 60, 90, 120, 180, 300 seconds | 1m, 5m, 15m, 1h, 4h, 1d respectively |
| Depth | explicit request, minimum 30 seconds per symbol | ≤20 levels per side, single snapshot |
| Browser | 20 seconds while visible | Same-origin local cache |
| Retention | startup and every 5 minutes | [Database limits](V2_DATABASE.md) |

One serial worker per venue gives at most two simultaneous requests. Perpetual work comes first. Each venue spaces starts by at least 600 ms across both products. See [Bybit limits](https://bybit-exchange.github.io/docs/v5/rate-limit) and the per-route MEXC references in the mapping. Other programs on the same IP can consume quotas. The socket timeout is six seconds per operation, with at most four candidate addresses. Response reads have a 16 MiB limit and a 12-second elapsed check between chunks. OS resolution and individual blocking operations can extend wall time. No hard real-time guarantees.

Failures schedule two retries after 2 and 4 seconds plus up to two seconds of jitter. Three consecutive failures open that job's circuit. Probe again after 120 seconds plus jitter. Success resets the counter. HTTP 403 suspends the venue for 610 seconds, 418 and 429 for 120 seconds. Other venues continue. SQLite or unexpected internal failures stop the affected worker and print only its exception class. Ctrl+C signals both workers and waits for in-flight calls. A file lock prevents a second cooperating collector on the same checkout. --once and --smoke run one pass without waiting for retry cycles. Long backfills or many selections can delay other jobs.

Bybit linear discovery follows nextPageCursor with repeat detection and a 20-page bound. Catalog writes occur only after parsing all pages. Empty responses and active counts below half the preceding count are rejected. Missing instruments in accepted catalogs become inactive. Their watchlist entries and last observations survive. An omitted ticker alone never delists a market.

## On-demand history

Watchlist entries continuously request 1h candles. Selecting a symbol or timeframe requests that frame and 1h for 30 minutes. Multiple tabs converge on the same primary key. Selection does not require a running collector, but the request expires. Book demand expires after 30 minutes or is consumed on success. There is no bulk history sweep.

History uses fixed UTC open-time boundaries and pages of up to 200 periods with inclusive end one millisecond before the next boundary. Default depth is 300 periods including the forming period. Subsequent runs start at the first absent or unconfirmed bar in the retained window. Retrieval respects known listing time. Unordered arrays are normalized, duplicates use the last valid occurrence, and invalid price ranges, missing OHLC, unexpected timestamps and off-grid bars are omitted. Missing volume remains null. Closed requires open + interval ≤ observation time, bounded by the local request clock and Bybit response time when available. MEXC completeness depends on the local clock. Forming bars cannot replace completed bars. The chart shows up to 300 bars, including unconfirmed bars with hollow bodies. Gaps are counted between observations and through the last expected closed period. No leading history is assumed before the first bar and gaps are never forward-filled.

## Quality and comparisons

- Market data is always exchange sourced or unavailable. Synthetic paper capital is separate. A clean Phase 0 compatible status response can identify the synthetic balance before a market cache exists. Empty or failed feeds never seed the market screens with simulated prices.
- Feed health shows the last successful bulk receipt, latency and sanitized failure. A stopped collector, absent attempt or attempt older than five minutes means offline. Unsuccessful initial collection means unavailable. A bulk success older than 75 seconds or a wholly stale feed means stale. Errors, stale subsets or incomplete tickers yield partial coverage.
- Instruments without a valid last price are unavailable. Receipt or source older than 75 seconds is stale. A missing expected ticker field, invalid spread, inconsistent change or failed individual refresh is partial. Other observations are fresh. Source semantics differ by exchange. A trade timestamp on a thin market can be old even if the request just succeeded. Failure preserves the previous valid observation and its original timestamps. Null fields render as a dash. Missing product-specific metadata and optional detailed schedules are listed separately from required ticker quality.
- Native ratio × 100 produces the venue percentage. If open and last yield a return differing from the native ratio by over 0.001, the field is flagged and excluded from native movers. Rankings by native change always select one product and one venue. Watch a matching instrument on both venues for comparable coverage.
- Define E as the most recent UTC hour boundary. The aligned percentage is 100 × (close at E / close at E−24h − 1). Both completed 1h candles must exist at opens E−1h and E−25h. Missing endpoints give null. Interior gaps remain visible and cannot change the two endpoint prices. Comparisons require matching base, quote and product. Timing gaps over 30 seconds, unknown times, stale prices, price gaps over 1%, or a native difference of at least one percentage point at prices within 1% are diagnostics. They are not trading signals.
- Money and rate parsing uses Decimal and decimal strings. Presentation rounds values. JavaScript uses numbers for drawing coordinates only. Stored timestamps are UTC. The UI displays Africa/Lagos time (WAT).

See [verified mappings and discrepancy study](EXCHANGE_FIELD_MAPPING.md) and [verification evidence](PHASE_2_REPORT.md).


## Phase 3 research consumers

The offline scanner reads this cache directly. It has no exchange transport. Its additional demand is separate from user watches and chart selections, bounded to 100 instruments with a default of 60. Scanner leases expire after 15 minutes. The public collector consumes these IDs only while explicitly running. It resolves active metadata locally and uses the existing GET allowlist, venue rate limits, timeouts and circuit breakers. User requests take precedence and can upgrade a short research fetch to the full configured owner history window.

In addition to the Phase 2 cadence, automated jobs request the last 60 periods of 5m and 1h bars, capped by the configured collector limit. After success they target the next closed boundary plus two seconds. Missing most-recent closes retry after 60 seconds. Funding schedules for selected MEXC perpetuals and books for the first 20 positions target 300 seconds. These intervals are approximate. A single venue worker still serializes requests. The scanner does not extend the public host, path or query list.

Market version 3 retains the collector's availability timestamp for candles and captures completed quote turnover if present. The Bybit array uses index 6, MEXC spot index 7 and MEXC perpetual the parallel amount array. Absent data stays null. Relative volume uses normalized base volume. Abnormal turnover uses completed quote amounts. Rolling ticker turnover is never subtracted to estimate short-term volume.

Scanner checks use their own stricter cutoff. Future observations, uncertain availability, an unsupported multiplier or stale price cannot qualify. Automated comparisons use a limited identity mapping and aligned reference windows. Native change fields from Phase 2 are never substituted for aligned momentum. See [scanner policy](SCANNER_SPEC.md), [scoring formulas](DISCOVERY_SCORING.md) and [storage](V2_DATABASE.md).
