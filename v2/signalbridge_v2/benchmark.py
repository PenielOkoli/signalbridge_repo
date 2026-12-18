"""Read-only local acceptance report. Never sends or changes observations."""
import argparse
import json
from .research import Research, STEP, ROOT
from .market_store import clock, ROOT as MARKET
from .offline import install_guard

TARGETS = {"fresh_quotes":99.5,"ready_5m":98,"ready_1h":98,"core":95,
           "closed_within_60s":98,"feed_minute_coverage":99.5}


def report(rows,start,end):
    # Minute bins anchored at end. Empty bins count against the feed proxy.
    bins = set()
    closes = {}
    total = active = issues = ready = hourly = core = scans = rejects = 0
    for r in rows:
        now = r["completed"]
        if not start<now<=end or "close_lags" not in r:
            continue
        scans += 1
        active += r["scanned"]-r["inactive"]
        issues += r["active_invalid"]
        total += r["shortlisted"]
        ready += r["ready_5m"]
        hourly += r["hourly"]
        core += r["critical"]
        if r["tickers"]==4:
            bins.add((end-now)//60000)
        if any(x["rejected"] and start<x["rejected"]<=end for x in r["streams"].values()):
            rejects += 1
        edge = now//STEP*STEP
        # Only assess after deadline. Missing closes count as misses.
        if edge>=start and now-edge>=60000:
            for symbol,lag in r["close_lags"].items():
                key = symbol,edge
                closes[key] = closes.get(key,False) or (lag is not None and 0<=lag<=60000)
    counts = dict(fresh_quotes=(active-issues,active),ready_5m=(ready,total),
                  ready_1h=(hourly,total),core=(core,total),
                  closed_within_60s=(sum(closes.values()),len(closes)),
                  feed_minute_coverage=(len(bins),(end-start)//60000))
    result = {}
    for key,(n,d) in counts.items():
        value = n*100/d if d else None
        result[key] = dict(percent=round(value,3) if d else None,target=TARGETS[key],
                           samples=d,met=value is not None and value>=TARGETS[key])
    return dict(scans=scans,scans_reporting_recent_rejection=rejects,metrics=result,
                review="Investigate" if rejects or not all(v["met"] for v in result.values())
                       else "Numeric targets met; review outages, conflicts and worker logs")


def main():
    install_guard()
    p = argparse.ArgumentParser()
    p.add_argument("--hours",type=int,choices=(1,6,24,48,72),default=24)
    args = p.parse_args()
    end = clock()
    start = end-args.hours*3600000
    with Research.reader() as db:
        if db is None:
            print("No research database yet.")
            return 1
        result = report((json.loads(row[0]) for row in db.execute(
            "SELECT summary FROM runs WHERE t>? AND t<=? ORDER BY t",(start,end))),start,end)
    result.update(hours=args.hours,ending_ms=end)
    for name,path in (("research",ROOT/"research.sqlite3"),("market",MARKET/"markets.sqlite3")):
        if path.is_file() and not path.is_symlink():
            result[name+"_db_mib"] = round(path.stat().st_size/1048576,2)
    print(json.dumps(result,indent=2))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
