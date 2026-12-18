# Phase 5.5 · Collector and scanner reliability

Install on 5.4 with the local launcher stopped. No schema changes, new
credentials, dependencies or new services. Restart the six-service launcher.
The dashboard updates after the first new scanner summary.

## Operational changes

On startup the continuous scanner allows up to 12 seconds for an initial
fresh quote. During the first minute after a five-minute close it gives
existing demand up to 40 seconds to catch up, ending early when ready.
One-shot scans bypass both waits. Summary timestamps reflect the actual
scan. Missing and stale evidence stays excluded.

The collector rechecks its queue immediately after successful automatic
five-minute jobs. Requests keep the existing 600 ms per-venue spacing,
bulk checks, owner priority, overdue work and error backoff. Five-minute
jobs generally precede hourly jobs. A partial latest close is eligible
for its first retry after five seconds, subject to queue and network
delays. Later attempts back off. Existing internal-gap repair continues.
No candles are synthesized and earlier observations stay frozen.

## Verify on live data

Open Discovery and expand Feed diagnostics. Review MEXC spot groups for
inactive listings, absent prices, stale quotes or timestamp problems.
Counts use one primary reason per instrument, with up to 60 example
symbols per group. A local inactive flag alone cannot confirm delisting.
The five-minute job table covers the latest attempt per job within five
minutes, including cached checks. It does not count individual HTTP calls.

Compare several consecutive close cycles using Mean completeness across
recent scans. Compare latest missing and ready windows at similar times
after each close. Waiting longer can improve the first displayed snapshot
without reducing actual download time. Watch for persistent missing closes
and repeated errors. No fixed completeness or recovery time is guaranteed.
