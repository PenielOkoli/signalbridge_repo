"""Bounded background history requests and diagnostics independent of scoring."""
import json
from .telemetry import rates

MINUTE = 60000


def name(x):
    return f'{x["venue"]} {x["kind"]} {x["symbol"]}'


def recent(db,now,interval):
    rows = db.execute("""SELECT t,json_extract(summary,'$.members') FROM runs
                         WHERE t>? AND t<=? ORDER BY t DESC""",
                      (now-max(10*MINUTE,interval*2000),now))
    previous = None
    seen = {}
    for n,(t,raw) in enumerate(rows):
        if raw is None:
            continue
        members = json.loads(raw)
        if n==0 and now-t<=interval*2000+15000:
            previous = set(members)
        if t>now-10*MINUTE:
            for key in members:
                seen.setdefault(key,t)
    return previous,seen


def reserve(candidates,picked,seen,now,budget=12):
    # At most 12 recent departures and 18 extra candidates. Re-evaluate
    # eligibility every scan. Never renew a departure from background work.
    available = {name(x):x["id"] for x in candidates if x["id"] not in picked
                 and not x["invalid"] and not x["limits"] and x["active"]}
    held = {}
    for key in sorted(seen,key=seen.get,reverse=True):
        expiry = seen[key]+10*MINUTE
        if key in available and expiry>now and len(held)<12:
            held[available[key]] = expiry
    ahead = {}
    for ident in available.values():
        if ident not in held and len(ahead)<budget:
            ahead[ident] = now+2*MINUTE
    return held,ahead


def rotation(picked,frames,previous):
    members = {name(x) for x in picked.values()}
    result = dict(members=sorted(members),rotation=None)
    if previous is None:
        return result
    new = members-previous
    missing = {name(x) for i,x in picked.items() if frames[i]["frames"]["5m"]["latest_missing"]}
    result["rotation"] = dict(added=sorted(new),removed=sorted(previous-members),
                              kept=len(members & previous),missing_new=len(missing & new),
                              missing_kept=len(missing & previous))
    return result


def percent(n,d):
    return round(100*n/d,2) if d else None


def rolling(db,now):
    rows = [json.loads(r[0]) for r in db.execute("""SELECT summary FROM runs
            WHERE t>? AND t<=? ORDER BY t DESC""",(now-60*MINUTE,now))]
    result = []
    for minutes in (15,60):
        scans = [r for r in rows if "members" in r and r["completed"]>now-minutes*MINUTE]
        if not scans:
            continue
        active = sum(r["scanned"]-r["inactive"] for r in scans)
        shortlisted = sum(r["shortlisted"] for r in scans)
        means = [r["completeness"] for r in scans if r["completeness"] is not None]
        result.append(dict(minutes=minutes,runs=len(scans),**rates(scans),
            quotes=percent(active-sum(r["active_invalid"] for r in scans),active),
            fast=percent(sum(r["within_minute"] for r in scans),sum(r["observed_closes"] for r in scans)),
            ready=percent(sum(r["ready_5m"] for r in scans),shortlisted),
            evidence=round(sum(means)/len(means),1) if means else None,
            missing=sum(r["latest_missing"] for r in scans),
            additions=sum(len(r["rotation"]["added"]) for r in scans if r["rotation"]),
            missing_new=sum(r["rotation"]["missing_new"] for r in scans if r["rotation"])))
    return result
