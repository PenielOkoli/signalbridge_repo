# Technical evidence for discoveries

The scanner adds technical-4.1 to new shortlist assessments and their snapshots. Existing snapshots and score-blind baseline rows remain unchanged. Open a newly assessed symbol under Discovery. The dashboard renders saved evidence without recomputing from current prices. No additional API requests, database migration or change to scanner 3.0 ranking, risk or execution.

Each frame independently uses exactly 49 consecutive completed candles ending on the last 5-minute or hourly UTC boundary at scan time. A bar must have been available between its close and the scan. Invalid OHLC or missing bars suppress that frame. A SHA256 digest covers timestamps, availability and OHLC. The 49-hour window can use backfilled data once received. A stale or missing bar can keep the panel waiting.

EMA9 and EMA21 start at the first period's simple mean and update with alpha 2/(period+1). Strict close > fast > slow indicates up, inverse down. RSI14 uses 100 × Wilder smoothed gains divided by smoothed absolute change. ATR14 smooths true range including gaps. Both start with the first 14 changes and update with alpha 1/14. Signed extension is (close − EMA21)/ATR, flagged at absolute values of at least 2. Efficiency is 20-bar absolute displacement divided by total absolute movement. Band width is 400 times 20-close population standard deviation divided by mean. Zero denominators are unavailable. Fixed windows can differ from full-history chart indicators.

These are experimental descriptions. No probability, performance advantage or reversal is inferred. Next evaluate against independent samples and extend to 4-hour swing context. Existing 30-day snapshot retention remains unchanged.
