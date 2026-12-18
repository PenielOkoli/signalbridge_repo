# Phase 5.3 · Social pulse

Stop the Windows launcher with Enter before upgrading. Starting it again
enables public requests to mastodon.social (#crypto and #bitcoin) and
hn.algolia.com (Bitcoin and Ethereum searches). The standalone dashboard
stays offline. No new dependencies, API keys, execution or score changes.

For a single check from v2 with the launcher stopped, run
`.venv/Scripts/python.exe -B -m signalbridge_v2.social --public --once`.
A nonzero exit indicates a partial check or error. HTTP 401 or 403 may mean
anonymous reads are restricted. The continuous worker retries each feed on
the next ten-minute cycle. Avoid running two copies.

Open Social and check the source cards. Fresh indicates a recent completed
request, even if all items were duplicates, old or filtered. A partial check
retains valid rows. Rows use publication time and must have been received
by the selected scan time. Discovery matches USDT symbols by ticker alone.
Its optional context expires with the seven-day local cache. The frozen
scanner report stays unchanged.

Each request samples one result page. Busy periods can exceed the page limit.
Counts include repeat texts and multiple posts by one account. Votes ignore
repeat authors and normalized texts per topic. The keyword rule requires
at least five votes and three directional votes, then a two-to-one margin
for positive or negative tone. Sarcasm, unrelated ticker matches, selection
bias, reposts and multiple accounts can distort results. A rise requires
two hours of checks, no successful-check gap above 15 minutes and a healthy
latest check for every selected source. Use the source selector during outages.

The .social folder contains a separate SQLite cache and lock. The worker
stores hashed account and post IDs, text fingerprints, labels, tone, check
results and timestamps. These hashes are pseudonymous. Keep the folder private.
Records older than seven days by receipt time are removed on subsequent writes.
