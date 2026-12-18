# Market reliability · phases 5.7 and 5.8

This combined patch starts from 5.6. Stop the Windows launcher with Enter.
In Git Bash apply the patch at the repository root, then run from v2:

    .venv/Scripts/python.exe -m pip install -r requirements.txt
    .venv/Scripts/python.exe -I -B -m unittest discover -s tests -v
    .venv/Scripts/python.exe -B tests/stress_market.py
    cmd.exe //c "Start SignalBridge.cmd"

The optional replay uses temporary databases and synthetic prices. The loopback
test binds a temporary 127.0.0.1 port. No public exchange access during tests.
The six-service launcher opts into the new public feeds. Standalone dashboard
and scanner remain offline. No credentials, AI, orders or migrations.

## 5.7 · Collection

Bybit 5m and 1h spot and linear public klines use independent sockets inside
the Markets process. Subscriptions follow scanner demand every ten seconds.
Only final, time-aligned, validated updates for requested topics enter the
existing persistent SQLite buffer. The HTTP collector still checks gaps.
Concurrent REST and stream writes preserve first availability. Overlapping
disagreements are flagged. The next scan excludes the instrument for 49
intervals from conflict detection. Existing snapshots remain immutable.
No automatic correction of disputed historical values is attempted.

MEXC uses its existing REST paths. Ticker, catalog, order book and funding
requests remain REST on both venues. Reconnect delays back off to two minutes
plus jitter. The candidate preload cap rises from 12 to 18 on ten or more
new entries and falls to four if active issues exceed 5% of all listings.
Recent departures have a separate 12-slot cap. Requests remain best effort.

Open Discovery → Market connections after the first scan. A connected state
means the exchange acknowledged a subscription or provided a validated close.
Check the last confirmed candle separately. Idle means no requested topics.
A fallback or absent heartbeat requires checking the collector console.
Core completeness covers both windows, relative volume, turnover, structure,
spread and 5m, 15m, 1h, 4h and 24h returns. Additional gaps remain visible.
This diagnostic does not enable trading or authorize AI use.

## 5.8 · Live acceptance

Leave the laptop online and awake with all services running. From another
Git Bash terminal in v2 after a full hour and again after a full day run:

    .venv/Scripts/python.exe -B -m signalbridge_v2.benchmark --hours 1
    .venv/Scripts/python.exe -B -m signalbridge_v2.benchmark --hours 24

Use the default 60-second scanner interval. The benchmark reads new scan
summaries only. It counts unique instrument/5m close pairs observed on scans
at least 60 seconds after close, including missing candles as misses.
Dashboard arrival percentages instead repeat observed candles across scans.
All-feed minute coverage is a conservative proxy counting minutes with a
scan reporting four recent ticker feeds. Empty minutes count against it.
Scanner jitter can leave an empty minute. Inspect worker logs independently.
Database sizes omit WAL files. No percentage alone establishes correctness.
Confirm live stream closes on both subscribed Bybit products, investigate
rejections, watch recovery across a temporary disconnect, and compare database
sizes at 1h and 24h. Review logs for crashes. Keep Phase 6 on hold pending
sustained evidence and no unresolved conflicts.

## Technical debt register

- Verify live Windows performance, overnight stability and storage growth.
- Verify MEXC streaming schemas and finality before adding those sockets.
- Add independent collector uptime monitoring beyond sampled scan health.
- Add systematic exchange reconciliation beyond overlaps and missing bars.
- Calibrate preload caps from observed rotation and rate-limit headroom.
