# Phase 2 public field mapping

Reviewed official documentation and ran direct unauthenticated HTTPS checks on 17 December 2026. Only USDT-quoted spot and USDT-settled perpetual instruments are in scope. Each venue and product has its own native symbol and row ID. The common pair is base/USDT. Keep multiplier prefixes, case and numeric asset names. A matching pair label alone cannot prove equivalent underlying assets.

## Approved reads

Every row is HTTPS GET on port 443. No alternate regional, private, order, time, SDK or WebSocket endpoints. Bybit uses `api.bybit.com`. Both MEXC products use `api.mexc.com` following the [futures domain update](https://www.mexc.com/announcements/article/futures-api-access-domain-update-17827791532974).

| Product and official reference | Path | Query |
|---|---|---|
| Bybit [instruments](https://bybit-exchange.github.io/docs/v5/market/instrument) | /v5/market/instruments-info | category=linear with limit=1000 and optional opaque cursor, or category=spot alone |
| Bybit [tickers](https://bybit-exchange.github.io/docs/v5/market/tickers) | /v5/market/tickers | category=linear or spot |
| Bybit [candles](https://bybit-exchange.github.io/docs/v5/market/kline) | /v5/market/kline | category, symbol, interval, start, end, limit=500 |
| Bybit [depth](https://bybit-exchange.github.io/docs/v5/market/orderbook) | /v5/market/orderbook | category, symbol, limit=20 |
| MEXC [contracts](https://www.mexc.com/api-docs/futures/market-endpoints/get-contract-info) | /api/v1/contract/detail/country | none |
| MEXC [perpetual tickers](https://www.mexc.com/api-docs/futures/market-endpoints/get-ticker-contract-market-data) | /api/v1/contract/ticker | none |
| MEXC [perpetual candles](https://www.mexc.com/api-docs/futures/market-endpoints/get-candlestick-data) | /api/v1/contract/kline/{symbol} | interval, start, end in seconds |
| MEXC [perpetual depth](https://www.mexc.com/api-docs/futures/market-endpoints/get-contract-order-book-depth) | /api/v1/contract/depth/{symbol} | limit=20 |
| MEXC [funding](https://www.mexc.com/api-docs/futures/market-endpoints/get-funding-rate) | /api/v1/contract/funding_rate/{symbol} | none |
| MEXC [spot instruments](https://www.mexc.com/api-docs/spot-v3/market-data-endpoints/exchange-information) | /api/v3/exchangeInfo | none |
| MEXC [spot tickers](https://www.mexc.com/api-docs/spot-v3/market-data-endpoints/api-24hr-ticker-price-change-statistics) | /api/v3/ticker/24hr | none |
| MEXC [spot candles](https://www.mexc.com/api-docs/spot-v3/market-data-endpoints/klinecandlestick-data) | /api/v3/klines | symbol, interval, startTime, endTime, limit=500 |
| MEXC [spot depth](https://www.mexc.com/api-docs/spot-v3/market-data-endpoints/order-book) | /api/v3/depth | symbol, limit=20 |

## Instrument and ticker mapping

A dash means no mapped value. All prices, changes in price and spread use quote units per native base. Null means unavailable. Source zero is valid for volumes, funding and changes. Zero prices and epoch placeholders are invalid.

| Stored meaning | Bybit | MEXC perpetual | MEXC spot |
|---|---|---|---|
| Identity | symbol, baseCoin, quoteCoin | symbol, baseCoin, quoteCoin | symbol, baseAsset, quoteAsset |
| Eligibility | Trading, LinearPerpetual and settleCoin USDT for derivatives | futureType 1, state 0, settleCoin USDT | status 1, isSpotTradingAllowed not false |
| Tick | priceFilter.tickSize | priceUnit | — |
| Step and minimum in base | lotSizeFilter.qtyStep (spot basePrecision), minOrderQty | volUnit and minVol times contractSize | — and baseSizePrecision |
| Multiplier | — | contractSize in base per contract | — |
| Listing | launchTime if provided | openingTime if positive | firstOpenTime if provided |
| Last / bid / ask | lastPrice, bid1Price, ask1Price | lastPrice, bid1, ask1 | lastPrice, bidPrice, askPrice |
| Mark / index | markPrice, indexPrice | fairPrice, indexPrice | — |
| Open / high / low | prevPrice24h, highPrice24h, lowPrice24h | —, high24Price, lower24Price | openPrice, highPrice, lowPrice |
| Native ratio | price24hPcnt | riseFallRate | priceChangePercent |
| Native absolute change | last minus prevPrice24h | riseFallValue | priceChange |
| Base volume / USDT turnover | volume24h, turnover24h | volume24 times contractSize, amount24 | volume, quoteVolume |
| Base open interest / value | openInterest, openInterestValue | holdVol times contractSize, — | — |
| Funding ratio / next payment | fundingRate, nextFundingTime | fundingRate, funding_rate.nextSettleTime | — |
| Interval in minutes | fundingIntervalHour × 60 or metadata fundingInterval | funding_rate.collectCycle × 60 | — |
| Source time | response time | timestamp (trade time) | closeTime, raw openTime retained |
| Depth | result.b, result.a | bids, asks with quantity times contractSize | bids, asks |

A venue-supplied precision count does not guarantee an explicit tick or step. Missing contract sizes leave converted quantities null. No OI valuation is inferred from a mark. Quantity and price changes on MEXC futures can have different windows. The code leaves the rolling open null there. The spot field name priceChangePercent is misleading. The published BTC example gives 46263.71 / 46079.37 − 1 ≈ 0.00400048, so the displayed percentage is 0.400048%. All three native ratio fields and funding fractions are multiplied by 100 once for percentage display. For bid ≤ ask the absolute spread is ask − bid. Inverted or missing sides give null.

## Candle mapping

| Local | Bybit | MEXC perpetual | MEXC [spot enums](https://www.mexc.com/api-docs/spot-v3/public-api-definitions) |
|---|---|---|---|
| 1m | 1 | Min1 | 1m |
| 5m | 5 | Min5 | 5m |
| 15m | 15 | Min15 | 15m |
| 1h | 60 | Min60 | 60m |
| 4h | 240 | Hour4 | 4h |
| 1d | D | Day1 | 1d |

Bybit and MEXC spot use the first six array positions for UTC open milliseconds, open, high, low, close and base volume. MEXC perpetual uses parallel time, open, high, low, close and vol arrays. Multiply seconds by 1,000 and contracts by contractSize. Depth uses the first two entries per level. Receipt time is local Unix milliseconds after the response. Latency includes local throttling and response decoding.

## Return investigation

The earlier prototype showed Bybit/MEXC BTC −0.07%/+5.36% and ETH −0.75%/+6.31%. Original raw fields, contract IDs, timestamps, and cache ages are unavailable. **The historical cause is unproven.**

In a separate 17 December 2026 public check around 14:38 UTC the following USDT perpetual observations were recorded. Native fields were sampled sequentially. Aligned returns use exact hourly closes at 14:00 UTC on 16 and 17 December.

| Pair | Bybit last and native | MEXC last and native | Bybit closes and return | MEXC closes and return |
|---|---|---|---|---|
| BTC | 45284.50, +4.271% | 45279, +5.73% | 43775 → 45536.7, +4.0244% | 43780 → 45534.8, +4.0082% |
| ETH | 1441.50, +6.9227% | 1441.58, +9.67% | 1369.39 → 1446.75, +5.6492% | 1369.56 → 1446.93, +5.6493% |

For MEXC, subtracting riseFallValue (2454.1 and 127.13) gives 42824.9 and 1314.45. Both exactly match the prior 16:00 UTC hourly opens, midnight UTC+8. Each riseFallRate also matched the third riseFallRatesOfTimezone entry. This supports a calendar reference for these samples. The API describes a change rate without guaranteeing its cutover. Bybit describes a 24-hour reference. MEXC spot describes rolling statistics in five-minute intervals. The spot openTime and closeTime observed in this check were only seconds apart, so these fields alone cannot establish a 24-hour comparison.

A 100× unit error, selecting a timezone array entry, stale quotes, asynchronous sampling, mixing spot and perpetual products, mark versus last, or scaled contracts can distort comparisons. The observed ratios and hourly prices support differing reference periods in the new sample. Reproducing the original numbers would require contemporaneous timestamped responses and the prototype transformation. See [market quality and comparison rules](MARKET_DATA_SPEC.md).
