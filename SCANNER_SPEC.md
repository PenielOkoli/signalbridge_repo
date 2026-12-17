# SignalBridge discovery service · 3.0

This local service describes market observations for further research. It makes no order, recommendation, forecast, market-cap estimate or claim about participant identity. All thresholds are experimental. See [operation](V2_SETUP.md), [scoring](DISCOVERY_SCORING.md) and [outcome tracking](RESEARCH_EVALUATION.md).

## Process and cycle

Start `python -B -m signalbridge_v2.scanner` using the V2 environment. Append `--once` for a single pass. The default start-to-start interval is 60 seconds. A slow pass finishes before the next starts. A lock on .research/scanner.lock prevents a second cooperating scanner in this checkout. Ctrl+C or SIGTERM lets the current scan finish. Stopping it leaves the independently started collector and web server running.

One offline process uses the Phase 0 audit hook, the market SQLite repository, a private research store and no HTTP client. The only market write after migration replaces local scanner_demand leases in one short transaction. Only the separately enabled collector can issue allowlisted public HTTPS reads. Owner requests come first. Neither page loads nor auto-refresh starts scans. SQLite WAL keeps research readers independent. Research commits for sampling and reporting are separate. If interrupted, completed samples survive and the last committed run remains visible. A busy database can defer a continuous pass. A full or refused store requires local attention.

### Tier 1 · Eligibility and prioritization

Read the catalog and latest observation together as of scan start. Check active status, supported venue and product, USDT quote, positive last, valid observation and receipt times, no stored ticker failure, no future listing, and positive MEXC contract size for perpetuals. Both times must be within the preceding 75 seconds. Source may lead receipt by up to 10 seconds but cannot exceed the scan cutoff. Invalid records are counted and prior live events expire. No history is synthesized from latest values.

The emerging screen applies to confirmed listings up to 30 days old and to markets with no known listing date and turnover below the established floor. Use separate turnover and spread limits below. Spread in basis points is 10,000 × (ask − bid) / last, using the validated stored spread. Missing sides, inverted quotes, missing turnover and breached limits go to risk review when selected. Fresh low-liquidity markets remain in the exploration pool. Eligible counts describe fresh instruments passing these liquidity gates. Qualified discoveries must also pass detailed history and risk checks.

Samples retain source time and local availability. Prior sample comparisons use the latest observation 15–19 minutes before the current source, in one of the third and fourth preceding five-minute UTC buckets. Suppress prior comparisons if the contract size differs. No rolling 24h turnover differences enter volume calculations.

Order first by passing liquidity, then maximum absolute sampled price change, OI change or normalized funding in percentage points, with a minimum ordering value of 2 for recent listings, then turnover and stable local ID. Missing components add no input. This capacity allocation is separate from the discovery score.

- Default 60 slots. With at least ten slots reserve up to four BTC benchmarks. With at least 40 also reserve up to four ETH/SOL perpetuals.
- Rotate max(1, floor(limit/5)) positions outside the leading limit minus exploration slots every 30 minutes. Sort the pool by emerging group and local ID, advance by the allocation and wrap around. Rotation is deterministic for a stable universe.
- Fill toward three quarters perpetuals, then request up to one fifth of the limit in spot and fill unused slots by rank. Availability and reserved positions can change the final mix.

### Tier 2 · Additional data

Replace 15-minute leases for the selected IDs. The collector requests 5m and 1h candles for all selected instruments, a book for the first 20 and MEXC funding schedules for shortlisted perpetuals. OI and funding rates arrive in bulk ticker updates. Existing watch and manual chart requests share keys. Scanner-only requests use up to 60 periods per frame, subject to the collector retention setting. Keep at least 60 periods for full coverage. Requests target the next candle boundary plus two seconds, retrying missing latest bars after 60 seconds. A delayed response or backlog may shift collection. Books and funding schedules target five minutes. Standard rate limits, retries, per-venue serialization, circuit breakers and network policy remain in effect.

The API budget at 60 slots is roughly 60/300 + 60/3600 + 20/300 + up to 60/300 ≈ 0.48 detail requests per second across venues when warm, before retries, cold starts, owner demand and bulk reads. This estimate is not a service guarantee. A scanner selection cannot add a host, path or private parameter.

### Tier 3 · Evidence

Study only completed candles observed and available by the scan cutoff. UTC five-minute boundary E anchors the most recent closed candle at E−5m. A 49-position window includes the four-hour endpoint. A separate hourly boundary anchors aligned 24h. Known gaps never shift an index or become fabricated bars. Current quotes, funding, depth and sampled OI are provisional. Confirmed direction comes from the sign of the completed 1h return. An absent or flat return is neutral.

The detailed report includes the metric inputs, reasons, opposing evidence, component points, missing fields, severity and invalidation conditions. Local first-seen within one day and confirmed listing within 30 days are distinct. Additional venue availability requires a matched fresh pair, first-seen times at least a day apart and the later one within the past day. This is local discovery evidence only. No market capitalization data exists here.

### Cross-market comparison

The explicit registry in discovery.py accepts exact native symbol construction for Bybit and MEXC USDT spot and perpetuals. Current assumed common bases are BTC, ETH, SOL, XRP, DOGE, ADA, AVAX, LINK, LTC, BCH, BNB, DOT, PEPE, SHIB and SUI. The only aliases are 1000PEPE and 1000SHIB, valued at last / 1,000. This reviewed-by-code mapping is an experimental assumption. No token contract address service authenticates it. Extend only after identity review. Unmapped, ambiguous and duplicate matches get no confirmation. There is no generic numeric prefix stripping. Contract size converts quantities and does not divide price.

Same-product comparisons require opposite venues. Basis compares a perpetual against its own venue's spot. Both source and receipt times must align within 30 seconds. Compare aligned hourly moves and completed relative volume only at the common candle boundary. An unmapped asset can still have same-venue, same-product BTC relative strength. The general Phase 2 price browser remains a separate inspection tool and does not supply discovery confirmation.

## CLI controls

| Flag | Default | Range or unit |
|---|---:|---|
| --interval | 60 | 30–600 seconds |
| --limit | 60 | 1–100 instruments |
| --floor / --emerging-floor | 1000000 / 50000 | Positive integer USDT turnover, emerging ≤ established ≤ 10¹² |
| --spread / --emerging-spread | 20 / 60 | 1–500 bp, established ≤ emerging |
| --threshold | 55 | 1–100 discovery points |
| --cooldown | 60 | 1–1440 minutes |
| --expiry | 20 | 5–1440 minutes |
| --weights | 25 20 15 15 10 10 5 | Seven nonnegative integers totaling 100, with a nonzero spot denominator |

An owner can choose different experiments by restarting the process with different flags. No browser setting enables network access or orders. Configuration version p1 plus a SHA-256 prefix covers the policy fields. Interval is operational metadata. Frozen records also retain the full policy and scanner version.

## Lifecycle

One current episode per research identity. Rejection takes priority over warm-up. A complete, directional score at or above the threshold with no rejection starts Newly detected. Other complete observations are Watching. A five-point rise or fall from the preceding scan on the same active episode gives Strengthening or Weakening. Smaller changes preserve its previous label. Changed direction, model, config, expiry or transition into or out of qualifying status opens a new episode. Failure of freshness retires current events. Unselected events time out unless detected again. The live table also hides quotes over 75 seconds old. Summary counts refer to the last scan.

A prior qualifying snapshot in the cooldown window suppresses a fresh qualifying episode after rejection, watching or expiry. It remains Watching until eligible again. Continuing active evidence can still strengthen or weaken. A new episode, status change or sufficiently large later change freezes a point for evaluation. Existing event rows update latest detection and evidence. Dashboard History exposes frozen snapshots, including baseline samples. There can be zero active observations.
