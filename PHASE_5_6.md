# Phase 5.6 · Continuous market readiness

Apply to 5.5 with the launcher stopped. Restart the same six services.
No migrations, extra credentials or changes to execution settings.
The scanner continues to score its normal shortlist even with incomplete
history. Only closed bars available at each assessment can contribute.

## Background work

After each scan the collector receives low-priority 5m and 1h requests
for up to 12 upcoming candidates and 12 recently displaced instruments.
Candidates include up to six from the next exploration group under the
current rankings, then eligible leaders. Preload requests last two minutes
unless renewed. Departures retain priority within this background pool for
up to ten minutes from their last shortlist appearance. A former member can
still independently qualify for a new preload. Stale, inactive, excluded
and liquidity-filtered instruments are ineligible for the extra pool.

Owner requests and current shortlist work come first. Background jobs
never extend the scanner's wait for a close. These are requests, not
guaranteed downloads. Existing venue pacing and error backoff apply.
Heavy workloads may leave little time for background collection.

## Verify from Discovery

Open Shortlist readiness after two scans. Compare the fractions missing
the latest five-minute close among added and retained instruments.
If both groups are often missing, rotation alone cannot explain the gap.
Use Feed diagnostics for specific failures and inactive catalog entries.
The legacy terminal invalid total still includes inactive listings.
Active feed issues excludes them. Scanner counts cover all markets even
when the displayed results are filtered.

Rolling reliability uses only available 5.6 scans within each time window.
The first scan after a gap over two intervals plus 15 seconds establishes
a baseline. A dash means no denominator. Percentages for readiness and
active quotes weight each instrument per scan. The arrival rate measures
the first local availability of the latest observed closed candle relative
to its close time. Repeated scans can include the same candle. Missing
closes do not enter that denominator. Interpret arrival alongside readiness.
Mean evidence is the average of nonempty scan means across all evidence
types. A low score with incomplete data deserves reassessment.
