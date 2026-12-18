# Phase 5.2 · Sign-in lifecycle and token fundamentals

Run one V2 dashboard per owner database. Each dashboard startup and graceful
shutdown deletes all owner sessions. A hard kill can leave records until the
next startup. Worker restarts alone have no effect. Owner identity, login
throttling, preferences and research data persist. Existing pages from before
the upgrade must be opened once with the new version.

Open two browser profiles and sign in. Stop the dashboard with Ctrl+C. In
foreground tabs expect a disconnected cover after about 4–7 seconds. Restart
on the same address and port. Expect the login page and a new session only
after authentication. Background tabs are covered until a connection check
on return. Browser sleep, disabled scripts or throttled timers can delay visual
changes. The cover cannot erase copies already saved in browser memory.
The passive check never renews idle sessions. Unsaved form fields can be lost.
The dashboard reads local caches. Live updates still require the independent
collectors.

## Fundamentals

From v2, use the existing Python environment. The first command is a one-off
public check. Run the second in its own terminal for hourly updates.

```bash
.venv/Scripts/python.exe -B -m signalbridge_v2.fundamentals --public --once
.venv/Scripts/python.exe -B -m signalbridge_v2.fundamentals --public
```

Open /fundamentals. Data provided by [CoinGecko](https://www.coingecko.com/).
The [markets endpoint](https://docs.coingecko.com/reference/coins-markets)
is requested without credentials, by descending market cap, up to four pages
of 250. Access and rate limits can vary. Failures are reported without a paid
fallback. No API key is required by this code. A failed page retains the last
successful batch. The lowest cap in the sample is not necessarily a small cap.
Provider ID is the identity. Discovery links only prefill a ticker search.
Category tags cover a short built-in list. Other entries remain unclassified.

Supply growth compares circulating units against a local snapshot 7 days to
7 days and 2 hours earlier. It does not measure annual inflation. FDV/cap of
at least 2 or circulating supply under half the reported maximum is flagged for
review. These are descriptive thresholds only. No changes to signals or orders.

Upcoming unlocks are manual. Verify the asset ID, time, token units and public
source first. The Git Bash command template below uses variables that you set
yourself. Use an ISO timestamp with timezone. The address is stored as plain
text and never fetched. Re-entering the same ID and time replaces that entry.

```bash
.venv/Scripts/python.exe -B -m signalbridge_v2.fundamentals --unlock "$ID" "$ISO_TIME" "$UNITS" "$SOURCE_URL"
```

The separate .fundamentals/assets.db is outside owner backups. Market samples
are pruned after 30 days during collection. Manual unlocks persist and only the
next 30 future entries are shown. Keep the source information separately.
No owner or market database migration is required.
