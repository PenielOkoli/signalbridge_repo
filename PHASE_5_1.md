# Phase 5.1 · Exchange notices

Start the dashboard as usual and open /news after signing in. In a separate
terminal from v2 run the one-cycle check, then the continuous command if desired.

```bash
.venv/Scripts/python.exe -B -m signalbridge_v2.news --public --once
.venv/Scripts/python.exe -B -m signalbridge_v2.news --public
```

The independent collector polls every five minutes after a cycle. Ctrl+C stops it.
One-shot exits 1 on a failed source. Partial results report skipped rows.
The dashboard reads the local cache every 20 seconds on News. Freshness refers
to a successful poll within 15 minutes, even if the latest notice is older.
Failures retain previous observations. When a feed fails, interpret prior
incident states as last observed. Source addresses are plain text for manual review.

- [Bybit](https://bybit-exchange.github.io/docs/v5/announcement) English first page,
  20 latest announcements. Categories use title keywords. Unknown publishTime
  stays unknown. Scheduled event time and author dates are not publication times.
- [Coinbase Status](https://status.coinbase.com/api) recent service incidents.
  A resolved incident may appear with its original creation date.

Only the latest 100 matching locally observed revisions across distinct notices
are displayed, filtered by headline, source and category. A source can omit
items between polls. This is partial coverage. No MEXC news, media articles,
social sentiment, AI inference, order submission or changes to discovery scores.

Discovery details display up to five recent ticker mentions from the retained
cache as of scan time, matched on explicit pair, cashtag or parenthesized symbol.
Tickers can collide. No causal or cross-venue identity claim is made. Prior
headlines remain available until pruning. Historical matches are recomputed and
can disappear after retention. The first scan cannot see older news collected later.

The separate .news/news.db is outside owner backups. Old revisions are pruned
after 30 days without observation. No owner or market schema migration is needed.
Use the existing V2 offline test command. The live check above is optional and
requires internet access from the collector only.
