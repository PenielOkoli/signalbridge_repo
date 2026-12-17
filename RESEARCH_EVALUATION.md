# Point-in-time research and evaluation

The goal is to collect evidence that can later test a hypothesis. No trade is executed or simulated. A discovery score is not a return forecast. Fees, slippage, fills, leverage, funding payments and portfolio constraints are absent.

## What the scanner freezes

A research identity is the exact venue, market type and native symbol. The research ID is independent of the market cache integer key. A discovery event records its first and latest assessment, expiration, status, version, configuration and current evidence. Changes to current rows do not change earlier snapshots.

A new event or status change freezes an immutable snapshot. A later score move of at least five points or risk change of at least 20 from the previous assessment also qualifies after the configured cooldown since the last material change. Snapshots retain a random ID, timestamp, observed last quote, event reference, cohort and serialized evidence. SQLite rejects snapshot updates. Retention deletes old records. This is application immutability on a trusted local machine, not tamper-proof storage.

- **Discovery** records qualified directional research.
- **Rejected** records selected observations blocked by risk. Invalid catalog entries are counted rather than turned into candidate events.
- **Screen** records watching and warm-up observations. They are separate from qualified discoveries.
- **Baseline** records up to eight fresh, liquidity-eligible instruments per UTC hourly draw. Sort the eligible population by SHA-256 of the hour number, a hyphen and the stable local research ID. Take the first eight, skipping already sampled IDs in that hour. No interest, direction or future outcome enters the draw. Population changes within an hour can admit additional names. An instrument can be in the baseline and selected cohorts. Retain this overlap when measuring broad-universe returns and identify it before estimating group differences.

Each detailed snapshot contains its policy, source and receipt timestamps, prices, quantity normalization, prior sample where available, depth and schedule references, and the frame, open and availability times of candles used. Supporting and contradictory evidence and metrics survive market-cache pruning. An old chart can become unavailable when its source candles expire.

## Time alignment

The scanner takes a UTC cutoff at cycle start. Reads reject future quotes, later receipt times and unavailable candles. A candle requires both a completed interval and a recorded local availability time between its close and the cutoff. Earlier Phase 2 bars with no timestamp need a fresh collector read. No current source can stand in for an earlier observation. A closed series is never advanced across a missing interval. Market and research storage use separate transactions, so this is a conservative time cutoff rather than an exchange-wide atomic snapshot.

The initial reference price P is the fresh latest observed price at detection, distinct from a closed candle's signal price. For each instrument store the first valid point seen per UTC five-minute source bucket. Keep source time and scan availability separately. This sampling is deliberately sparse. A repeat scan in the same bucket cannot rewrite the earlier observation. No price is interpolated or carried over.

## Outcome rules

Each snapshot has five independent pending horizons, 15 minutes, 1 hour, 4 hours, 24 hours and 72 hours. Let target = detection time + horizon.

1. On a later scan inspect only already available observations. Use the earliest sample with source time in [target, target + 6 minutes] and availability no later than target + 10 minutes.
2. Mark it observed through a five-minute lag and delayed above five minutes. Save exact source and availability times. If there is no valid endpoint after the ten-minute grace period, record missing. Never convert a missing observation into a flat return.
3. When the catalog records an inactive instrument after detection and by the horizon, mark the absent outcome delisted. This means catalog removal or inactivity observed locally, which may include a suspension. Local transition times are retained even if the symbol later reappears. Missing catalog coverage during downtime can hide events.
4. For endpoint Q report 100 × (Q − P) / P. Calculate sampled upper and lower moves with the same formula using the maximum and minimum of P and the observed path through Q. Require a gap of at most seven minutes between successive points from detection through the endpoint. With a larger gap the raw endpoint change can remain available but extrema stay null.
5. For a bullish observation the upper move is favorable and the lower adverse. For bearish research interpret the lower move as favorable and the upper adverse. Store signed raw price changes in both cases. These extrema are sampled, not intrabar best or worst fills.

Up to 2,000 due rows are checked per cycle, oldest first. An extended stop can lose entire observation windows. Outcomes are never inputs to screening or scoring. The offline tests cover missed and delayed observations, relisting, incomplete paths, exact hand-calculated movements and late candle availability.

## Interpretation limits

Treat cohorts, selection time, exchange, product, model version and missingness separately. Do not discard inactive or missing cases when reporting coverage. Score-based selection, overlapping horizons, limited instrument equivalence, emerging coverage and recurring instruments can bias comparisons. A deterministic baseline reduces selection bias but does not remove it. No profitability or statistical significance claim is justified by these records alone. See [retention](V2_DATABASE.md) for the local observation and research windows.
