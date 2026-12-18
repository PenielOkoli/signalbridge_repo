"""Read-only diagnostics for the scanner's point-in-time market snapshot."""
from collections import defaultdict


def exclusions(items, now):
    groups = defaultdict(list)
    for x in items:
        if not x["invalid"]:
            continue
        reason = x["invalid"][0]
        if not x["active"]:
            reason = "Inactive in local catalog"
        elif x.get("error")=="missing ticker":
            reason = "Ticker absent or no valid last price"
        elif x.get("error")=="invalid source time":
            reason = "Source timestamp reversed or too far ahead"
        elif reason=="Stale or misaligned quote":
            if x["source"]>now:
                reason = "Source timestamp ahead"
            elif now-x["received"]>75000:
                reason = "Local quote older than 75s"
            elif now-x["source"]>75000:
                reason = "Exchange timestamp older than 75s"
        groups[x["venue"],x["kind"],reason].append(x["symbol"])
    return [dict(venue=v,kind=k,reason=r,count=len(names),examples=sorted(names)[:60])
            for (v,k,r),names in sorted(groups.items())]


def jobs(db,now):
    # Health stores one last attempt per key, not every request.
    return [dict(r) for r in db.execute("""
        SELECT venue,kind,count(*) AS total,sum(error IS NOT NULL) AS errors,
               round(avg(latency)) AS mean_ms,max(latency) AS worst_ms
        FROM health WHERE attempt BETWEEN ? AND ? AND job LIKE '%:5m'
        GROUP BY venue,kind ORDER BY venue,kind""",(now-300000,now))]


def phase(counts):
    if not counts["scanned"] or counts["invalid"]==counts["scanned"]:
        return "Waiting for fresh market quotes"
    if not counts["shortlisted"]:
        return "No instruments shortlisted"
    if counts["latest_missing"]:
        return "Waiting for latest five-minute closes"
    if counts["ready_5m"]<counts["shortlisted"]:
        return "Checking five-minute history"
    return "Shortlist five-minute windows ready"
