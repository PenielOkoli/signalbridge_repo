"""Diagnostics independent of discovery scoring. Times in milliseconds."""
from collections import Counter

CORE = ("relative_volume","return_1h","structure","return_4h","return_24h",
        "return_5m","return_15m","spread_bps","turnover_ratio")


def evidence(report):
    missing = [key for key in CORE if report["metrics"].get(key) is None]
    frames = report["technical"]["frames"]
    for frame in ("5m","1h"):
        if frames[frame]["state"]!="Ready":
            missing.append(frame+" window")
    extra = sorted(set(report["missing"]).difference(CORE))
    return dict(core=missing,additional=extra)


def health(db,now):
    jobs = {(r["venue"],r["kind"],r["job"]):r for r in db.execute(
        "SELECT * FROM health WHERE attempt<=? AND job IN ('ticks','stream','stream_close','stream_reject')",(now,))}
    streams = {}
    recent = 0
    for kind in ("perp","spot"):
        for venue in ("Bybit","MEXC"):
            tick = jobs.get((venue,kind,"ticks"))
            if tick and tick["success"] and 0<=now-tick["success"]<=75000:
                recent += 1
        def get(job):
            return jobs.get(("Bybit",kind,job))
        state = get("stream")
        close = get("stream_close")
        reject = get("stream_reject")
        status = "No heartbeat" if not state or now-state["attempt"]>45000 else state["error"] or "Connected"
        streams[kind] = dict(status=status,closed=close["attempt"] if close else None,
                             rejected=reject["attempt"] if reject else None)
    return dict(streams=streams,tickers=recent)


def summarize(reports):
    reasons = Counter(k for report in reports for k in report["evidence"]["core"])
    return dict(critical=sum(not r["evidence"]["core"] for r in reports),
                hourly=sum(r["technical"]["frames"]["1h"]["state"]=="Ready" for r in reports),
                gaps=dict(reasons.most_common()))


def rates(rows):
    scans = [r for r in rows if "critical" in r]
    total = sum(r["shortlisted"] for r in scans)
    def rate(key):
        return round(100*sum(r[key] for r in scans)/total,2) if total else None
    return dict(hourly=rate("hourly"),core=rate("critical"),
                all_feeds=round(100*sum(r["tickers"]==4 for r in scans)/len(scans),2) if scans else None)
