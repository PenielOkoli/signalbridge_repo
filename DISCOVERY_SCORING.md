# Discovery scoring · scanner 3.0 · policy p1

A score describes research interest on a 0–100 scale. Risk, direction, coverage and eligibility are separate. All thresholds and weights are testable hypotheses. There is no estimate of win probability, profitability, market capitalization or trade suitability. See [service lifecycle](SCANNER_SPEC.md).

## Calculation conventions

Use Decimal and UTC. A percentage change is 100 × (new − old) / old. Missing inputs or zero denominators yield null. Rates are percentage points unless stated otherwise. C0 is the latest available completed 5m candle at the required boundary. Ci is i periods earlier. Vi is base volume, Qi is venue-reported quote turnover and Wi is high − low. Medians of even samples use the arithmetic mean of the central pair. No winsorization or forward filling is applied.

| Observation | Formula or rule |
|---|---|
| Relative volume RV | V0 / median(V1…V20). The prior median reduces one-off outlier influence. |
| Volume acceleration | V0 / V1 |
| Percentile | 5 × count of V1…V20 strictly below V0. Ties do not count. |
| Sustained | V0, V1 and V2 each ≥1.5 × median(V1…V20) |
| Turnover expansion and acceleration | Q0 / median(Q1…Q20), Q0 / Q1. Flag expansion ≥3 and acceleration ≥2. |
| Price/volume disagreement | RV ≥2 with absolute 5m return <0.2%, or RV <1 with absolute return ≥2% |
| 5m, 15m, 1h and 4h | Percent change from close at indices 1, 3, 12 and 48 to C0 close |
| 24h | Exact completed hourly closes, opens E−25h and E−1h for current UTC hour E |
| Momentum acceleration | 15m return less preceding 15m change from C6 to C3 |
| Relative strength RS | 1h return R less same-venue, same-product BTC 1h return in points |
| Positioning | Percentage changes of base OI and last price against the same 15–19 minute prior sample. Skip changed multipliers. |
| Funding F | Native fraction × 100 × 480 / interval minutes, a linear 8h equivalent. Change is F now less earlier F. Unknown interval gives null. |
| Liquidity | Narrowing = negative percent change of spread in bp. Flag improvements ≥20%. Depth = lesser sum of price × base quantity across the two book sides within 1% of the best bid/ask midpoint, at most 20 levels per side. Absent sides are unknown. |
| Cross venue | 100 × (normalized own price − peer price) / peer price. Funding, RV and turnover-ratio gaps are own less peer. Basis uses same-venue normalized spot as denominator. See [identity restrictions](SCANNER_SPEC.md). |

Each missing window stays unknown. If any of the preceding 20 volume or quote observations are missing, the corresponding median ratio is unavailable. Turnover uses the completed candle fields only. Rolling 24h turnover is retained for liquidity screening and never differenced for interval volume.

## Structure

- Range high and low are maximum high and minimum low of C1…C20, excluding C0. Consolidation means high ≤1.03 × low. Compression means median(W1…W5) <0.7 × median(W6…W20).
- Range expansion = W0 / median(W1…W20). Flag ≥2. Wick fraction = (W0 − |close − open|) / W0.
- A close strictly above or below the range confirms a breakout or breakdown. An intrabar excursion with the close inside the range is wick only.
- Check the prior break against C2…C21. A prior close above that high and current close back at or below it is a failed breakout. Reverse at the low for failed breakdown.
- If the prior break still holds, a current low ≤1.003 × prior high is a potential bullish retest. For a downside break a high ≥0.997 × prior low gives a potential bearish retest. Failure and retest labels take precedence.

## Points

Let U(x) = min(1, max(0, x)). The following component values are bounded to [0,1]. Multiply by 100 × component weight / total applicable weights, round each contribution to two decimal places and cap their sum at 100. The default perpetual denominator is 100. Spot omits positioning and always uses the remaining denominator of 85 with default weights. Missing data never changes the denominator. A null component contributes no points and stays visibly unavailable. Funding extremes, wick evidence, price acceleration, percentile and participation persistence are diagnostics, without additional overlapping points.

| Group | Default weight | Value |
|---|---:|---|
| Participation | 25 | U((RV − 1) / 3) |
| Momentum | 20 | 0.75 U(abs(R) / 4) plus 0.25 U(abs(RS) / 3) only when RS and R have the same nonzero sign. RS missing earns no bonus. R missing leaves the group unavailable. |
| Structure | 15 | Confirmed break 1, potential retest 0.6, otherwise compression 0.25 or 0. Requires range history. |
| Positioning | 15 | U(abs(OI percentage change) / 10), perpetuals only |
| Liquidity | 10 | U(narrowing / 50) |
| Confirmation | 10 | 1 if peer and own hourly returns have the same nonzero sign and absolute aligned price gap <1%, otherwise 0. Requires a matched pair and both returns. |
| Emerging | 5 | 1 for a venue listing within 30 days or newly observed additional venue. Otherwise 0 for a known older listing. Unknown listing with no other evidence stays null. |

In the deterministic tests, 400 units versus a median of 100 gives RV 4 and 25 points. A 2% hourly return without BTC support gives 7.50. A confirmed break adds 15. With no other points this totals 47.50, below 55. The equivalent spot participation contribution is 25 × 100 / 85 = 29.41. This fixed rescaling is product-specific.

## Risk and readiness

Risk severity is the maximum applicable severity. It never subtracts points from interest. A warning of 65 or more rejects a selected candidate from active rankings. Ineligible or stale quotes are removed by the screen. Lower severities remain visible.

| Severity | Rule |
|---:|---|
| 90 | Invalid quote, status, timing, product or multiplier, insufficient turnover or excessive or unavailable spread under [policy limits](SCANNER_SPEC.md) |
| 85 | Absolute closed 5m return ≥5% |
| 80 | Absolute 1h ≥10% or 4h ≥20%, absolute cross-price gap or basis ≥2% |
| 75 | Smaller side depth below 1,000 USDT |
| 70 | Absolute normalized funding ≥0.10% and opposing sampled price move ≥1% in magnitude. Positive funding and falling price flag potential long squeeze, inverse for short squeeze. |
| 65 | Absolute normalized funding ≥0.10%, or range expansion ≥2 with wick fraction ≥0.70 |
| 45 | RV ≥2 without sustained expansion |
| 25 | Missing or suspect information |

An OI increase of at least 3% is contextual evidence alongside price direction. A decrease of at least 3% with a price move is counterevidence. Opposing 15m movement, BTC-relative weakness, adverse venue evidence, range failures and price-volume disagreement are reported. Neither new position direction nor actual liquidations can be inferred. These flags do not prove manipulation or identify participants.

The coverage percentage is rounded 100 × available checks / applicable checks. The seven warm-up requirements are RV, structure and all five returns. Additional checks are turnover ratio, BTC relative strength, spread improvement, depth, venue confirmation, known listing recency, volume acceleration, momentum acceleration and spread bp. Perpetuals also check OI change, normalized funding, funding change, basis and funding gap. Extra ticker warnings remain visible outside that fraction. High-risk rejection takes precedence over warm-up. Direction requires R. A flat return stays neutral even above threshold.
