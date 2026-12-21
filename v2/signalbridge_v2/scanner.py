"""Independent offline discovery service. Run with python -m signalbridge_v2.scanner."""
import argparse
from contextlib import contextmanager
from dataclasses import asdict
from decimal import Decimal as D
import hashlib
import json
import os
import signal
import sqlite3
import sys
import threading
import time

from . import discovery as ds
from . import offline, technical, reliability, readiness, telemetry
from . import research as repo
from .discovery import DAY, HOUR, MINUTE, STEP
from .market_store import MarketStore, clock, dump
from .research import Research


@contextmanager
def exclusive(root):
    with (root/"scanner.lock").open("a+b") as handle:
        handle.seek(0)
        if os.name=="nt":
            import msvcrt
            msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def depth(meta,book,now):
    if not book or not meta.get("last"):
        return None
    t = book.get("source") or book["received"]
    if not (0<=now-t<=6*MINUTE and 0<=now-book["received"]<=6*MINUTE):
        return None
    if not book["bids"] or not book["asks"]:
        return None
    bid,ask = D(book["bids"][0][0]),D(book["asks"][0][0])
    ref = (bid+ask)/2
    if bid<=0 or ask<bid:
        return None
    sides = []
    for side in ("bids","asks"):
        levels = [D(p)*D(q) for p,q in book[side] if abs(D(p)/ref-1)<=D(".01")]
        if not levels:
            return None
        sides.append(sum(levels))
    return min(sides)


def universe(market,now,p):
    with market.db() as db:
        db.execute("BEGIN")
        details = {(i,job):dict(json.loads(body),received=t) for i,job,body,t in
                   db.execute("SELECT * FROM details WHERE received BETWEEN ? AND ?",(now-10*MINUTE,now))}
        conflicts = set()
        for job,at in db.execute("SELECT job,attempt FROM health WHERE job LIKE 'conflict-%' AND attempt<=?",(now,)):
            _,ident,frame = job.split("-")
            if now-at < technical.WINDOW*(STEP if frame=="5m" else HOUR):
                conflicts.add(int(ident))
        items = {}
        for r in db.execute("""SELECT id,meta,active,first_seen,payload,received,error
                FROM instruments LEFT JOIN latest USING(id) WHERE updated<=?""",(now,)):
            x = json.loads(r["meta"])
            x.update(id=r["id"],active=r["active"],seen=r["first_seen"],error=r["error"])
            if r["payload"] and r["received"]<=now:
                x.update(json.loads(r["payload"]),received=r["received"])
            schedule = details.get((r["id"],"funding"))
            if schedule and (schedule.get("source") or schedule["received"])<=now:
                x["interval"] = schedule["interval"]
                x["schedule_at"] = schedule["received"]
            book = details.get((r["id"],"book"))
            x["depth"] = depth(x,book,now)
            if x["depth"] is not None:
                x["depth_at"] = book["received"]
                x["depth_source"] = book.get("source")
            items[x["id"]] = ds.screen(x,now,p)
            if x["id"] in conflicts:
                x["invalid"].insert(0,"Conflicting completed candle")
        return items


def capture(db,items,now):
    # Stable research identity survives rebuilding the market cache with different integer IDs.
    db.executemany("""INSERT INTO instruments(venue,kind,symbol,seen,inactive)
              VALUES(?,?,?,?,?) ON CONFLICT(venue,kind,symbol) DO UPDATE SET
              inactive=excluded.inactive WHERE (inactive IS NULL)!=(excluded.inactive IS NULL)""",
              [(x["venue"],x["kind"],x["symbol"],x["seen"],None if x["active"] else now)
               for x in items.values()])
    identities = {(r["venue"],r["kind"],r["symbol"]):r for r in db.execute("SELECT * FROM instruments")}
    samples = []
    books = []
    for x in items.values():
        info = identities[x["venue"],x["kind"],x["symbol"]]
        x["rid"] = info["id"]
        x["seen"] = info["seen"]
        x["first"] = 0<=now-x["seen"]<=DAY
        if x["invalid"]:
            continue
        t = x["source"]
        samples.append((x["rid"],t//STEP,t,now,x["last"],x.get("turnover"),
                        repo.textval(x["bps"]),x.get("oi"),repo.textval(x["rate"]),x.get("multiplier")))
        if x["depth"] is not None:
            books.append((x["rid"],x["depth_at"],x["depth_source"],str(x["depth"])))
        old = db.execute("""SELECT * FROM samples WHERE id=? AND bucket BETWEEN ? AND ?
                   AND observed BETWEEN ? AND ? AND available<=? ORDER BY bucket DESC LIMIT 1""",
                   (x["rid"],t//STEP-4,t//STEP-3,t-19*MINUTE,t-15*MINUTE,now)).fetchone()
        if old and ds.dec(old["multiplier"])==ds.dec(x.get("multiplier")):
            x["prior"] = dict(old)
        x["pulse"] = ds.change(D(x["last"]),ds.dec(x["prior"]["price"])) if x.get("prior") else None
    db.executemany("INSERT OR IGNORE INTO samples VALUES(?,?,?,?,?,?,?,?,?,?)",samples)
    db.executemany("INSERT OR IGNORE INTO depth VALUES(?,?,?,?)",books)


def shortlist(items,now,limit,retained=(),background=None):
    valid = [x for x in items if not x["invalid"]]
    def rank(x):
        old = x.get("prior",{})
        oi = ds.change(ds.dec(x.get("oi")),ds.dec(old.get("oi")))
        # Ordering keys only. Missing interest metrics do not create observations.
        factors = [abs(v) for v in (x.get("pulse"),oi,x["rate"]) if v is not None]
        if x["recent"]:
            factors.append(D(2))
        return (not x["limits"], max(factors,default=D(-1)),
                ds.dec(x.get("turnover")) or D(-1),-x["id"])

    queue = sorted(valid,key=rank,reverse=True)
    picked = {}
    def take(rows,count):
        for x in rows:
            if count<=0 or len(picked)>=limit:
                break
            if x["id"] not in picked:
                picked[x["id"]] = x
                count -= 1

    if limit>=10:
        take((x for x in queue if x["base"]=="BTC"),4)
    if limit>=40:
        take((x for x in queue if x["base"] in ("ETH","SOL") and x["kind"]=="perp"),4)
    if limit>=40:
        # Reserve half the available capacity including the core. Unused places flow back.
        take((x for x in queue if x.get("classification")=="Crypto" and not x["limits"]),
             max(0,limit//2-len(picked)))
    slots = max(1,limit//5)
    # Rotate outside the leading ranks to prevent exploration duplicating the core.
    pool = sorted(queue[limit-slots:],key=lambda x:(not x["emerging"],x["id"]))
    if pool:
        offset = ((now//(30*MINUTE))*slots)%len(pool)
        take(pool[offset:]+pool[:offset],slots)
    protected = set(picked)
    take((x for x in queue if x["kind"]=="perp"),max(1,limit*3//4-len(picked)))
    take((x for x in queue if x["kind"]=="spot"),limit//5)
    take(queue,limit)
    # Only replace displaced candidates. Preserve the original core and rotating slots.
    if retained and limit>=10:
        displaced = [x for x in queue if x["id"] not in picked and
                     not x["limits"] and x.get("rid") in retained]
        replaceable = [i for i in reversed(picked) if i not in protected and
                       picked[i].get("rid") not in retained]
        for i,x in zip(replaceable,displaced[:limit//5]):
            del picked[i]
            picked[x["id"]] = x
    if background is not None:
        # Keep space for the next half-hour exploration group and rank leaders.
        if pool:
            next_start = (offset+slots)%len(pool)
            background.extend((pool[next_start:]+pool[:next_start])[:6])
        background.extend(queue)
    return picked


from .asset_class import TRAD as REVIEW, category


def excluded_group(x):
    group=category(x)
    if group in REVIEW:
        return group
    if x["venue"]=="Bybit" and x["kind"]=="perp":
        return next((g for g,names in REVIEW.items() if x.get("base") in names),None)


def wait_for_quotes(market,stop):
    """Bound cold startup only. Never wait indefinitely on a failed venue."""
    for _ in range(12):
        now = clock()
        with market.db() as db:
            if db.execute("""SELECT 1 FROM latest JOIN instruments USING(id)
                WHERE active AND error IS NULL AND received BETWEEN ? AND ?
                AND source BETWEEN ? AND ? LIMIT 1""",(now-75000,now,now-75000,now)).fetchone():
                return
        if stop.wait(1):
            return


def wait_for_close(market,stop,interval):
    """Give previous demand a bounded head start. Never move the as-of time back."""
    now = clock()
    edge = now//STEP*STEP
    budget = min(interval*2//3,40,(60000-(now-edge))/1000)
    deadline = time.monotonic()+budget
    while budget>0 and not stop.is_set():
        with market.db() as db:
            missing = db.execute("""SELECT 1 FROM scanner_demand d WHERE depth!=4 AND until>?
                AND NOT EXISTS (SELECT 1 FROM candles c WHERE c.id=d.id AND frame='5m'
                AND t=? AND complete AND available BETWEEN ? AND ?) LIMIT 1""",
                (now,edge-STEP,edge,now)).fetchone()
        if not missing or stop.wait(min(2,budget)):
            return
        now = clock()
        budget = deadline-time.monotonic()


def request_history(market,picked,now,priority=(),background=None):
    # Demand modes 0/1 are ordinary without/with depth, 2/3 priority with/without depth.
    ordered = sorted(picked,key=lambda i:i not in priority)
    with market.db(True) as db:
        db.execute("DELETE FROM scanner_demand")
        db.executemany("INSERT INTO scanner_demand VALUES(?,?,?)",
                       [(i,now+15*MINUTE,(2 if n<20 else 3) if i in priority else int(n<20))
                        for n,i in enumerate(ordered)])
        db.executemany("INSERT INTO scanner_demand VALUES(?,?,4)",
                       [(i,end) for i,end in (background or {}).items() if i not in picked and end>now])


def history(db,x,now):
    edge = now//STEP*STEP
    hour = now//HOUR*HOUR
    bars = {}
    refs = []
    hourly = {}
    for r in db.execute("""SELECT * FROM candles WHERE id=? AND complete AND available<=?
                AND ((frame='5m' AND t BETWEEN ? AND ?) OR (frame='1h' AND t IN (?,?)))""",
                (x["id"],now,edge-49*STEP,edge-STEP,hour-HOUR,hour-25*HOUR)):
        if r["available"]<r["t"]+(STEP if r["frame"]=="5m" else HOUR):
            continue
        refs.append((r["frame"],r["t"],r["available"]))
        if r["frame"]=="5m":
            bars[r["t"]] = {key:ds.dec(r[key]) for key in ("o","h","l","c","v")}
            bars[r["t"]]["q"] = ds.dec(r["turnover"])
        else:
            hourly[r["t"]] = D(r["c"])
    m = ds.features(bars,edge)
    m["return_24h"] = ds.change(hourly.get(hour-HOUR),hourly.get(hour-25*HOUR))
    x.update(metrics=m,refs=refs)


def technical_report(db, ident, now):
    steps = {"5m": STEP, "1h": HOUR}
    data = {}
    for label, step in steps.items():
        edge = now//step*step
        data[label] = {row["t"]: row for row in db.execute(
            """SELECT t,o,h,l,c,complete,available FROM candles
               WHERE id=? AND frame=? AND t>=? AND t<? AND complete AND available<=?""",
            (ident,label,edge-technical.WINDOW*step,edge,now))}
    result = technical.analyze(data,now,steps)
    for label,step in steps.items():
        frame = result["frames"][label]
        edge = now//step*step
        missing = [t for t in range(edge-technical.WINDOW*step,edge,step)
                   if t not in data[label] or data[label][t]["available"] < t+step]
        if label=="5m":
            frame["arrival_ms"] = None if edge-step in missing else data[label][edge-step]["available"]-edge
        frame.update(present=technical.WINDOW-len(missing),required=technical.WINDOW,
                     missing_close=missing[0]+step if missing else None,
                     latest_missing=edge-step in missing)
    return result


def peers(items):
    index = {}
    for x in items:
        asset = ds.identity(x)
        if asset and not x["invalid"]:
            index.setdefault((x["venue"],x["kind"],asset[0]),[]).append(x)
    def match(x,other=False,spot=False,btc=False):
        asset = ds.identity(x)
        if not asset and not btc:
            return None
        venue = x["venue"]
        if other:
            venue = "Bybit" if venue=="MEXC" else "MEXC"
        rows = index.get((venue,"spot" if spot else x["kind"],"BTC" if btc else asset[0]),[])
        return rows[0] if len(rows)==1 else None
    return match


def reference(x):
    if x:
        return {k:x.get(k) for k in ("id","symbol","venue","kind","source","received","last",
                "turnover","bps","oi","funding","interval","multiplier","listed","seen",
                "depth_at","depth_source","schedule_at","prior","refs","corroboration")}


def scan(market,research,p=ds.Policy(),now=None,interval=60):
    start = time.perf_counter()
    now = clock() if now is None else now
    items = universe(market,now,p)
    from .listing_support import tag
    tag(list(items.values()),now,research.root.parent/".fundamentals")
    excluded = {i:g for i,x in items.items() if (g:=excluded_group(x))}
    valid = [x for i,x in items.items() if not x["invalid"] and i not in excluded]
    with research.db() as db:
        last = db.execute("SELECT max(t) FROM runs").fetchone()[0]
        if last and last>now:
            raise ValueError("Local clock moved backwards")
        capture(db,items,now)
        if not last or last//HOUR!=now//HOUR:
            repo.prune(db,now)
        repo.settle(db,now)

        retained = {r[0] for r in db.execute(
            "SELECT id FROM events WHERE status IN (?,?,?) AND expires>? AND latest>=?",
            (*repo.ACTIVE,now,now-5*MINUTE))}
        retained.update(r[0] for r in db.execute(
            "SELECT id FROM events WHERE status='Pending close' AND expires>?",(now,)))

        previous,seen = readiness.recent(db,now,interval)
    candidates = []
    picked = shortlist(valid,now,p.limit,retained,candidates)
    # Expand only on a surge of new names. Shed extra work on degraded feeds.
    added = len({readiness.name(x) for x in picked.values()}-previous) if previous is not None else 0
    budget = 18 if added>=10 else 12
    if sum(bool(x["invalid"]) for x in items.values() if x["active"])>len(items)*0.05:
        budget = 4
    held,ahead = readiness.reserve(candidates,picked,seen,now,budget)
    match = peers(valid)
    needed = dict(picked)
    for x in picked.values():
        for y in (match(x,other=True),match(x,btc=True)):
            if y:
                needed[y["id"]] = y
    with market.db() as db:
        db.execute("BEGIN")
        for x in needed.values():
            history(db,x,now)
        context = {i:technical_report(db,i,now) for i in picked}
        jobs = reliability.jobs(db,now)
        signals = telemetry.health(db,now)
    from . import hype
    social = hype.samples(now,research.root.parent/".social")

    with research.db() as db:
        db.execute("UPDATE events SET status='Expired' WHERE expires<=? AND status!='Expired'",(now,))
        # Immediately retire observations that no longer pass freshness or activity checks.
        prior = {r["id"]:r["uid"] for r in db.execute("SELECT id,uid FROM events WHERE status!='Expired'")}
        by_rid = {x["rid"]:x for x in items.values()}
        for rid,uid in prior.items():
            x = by_rid.get(rid)
            if not x or x["invalid"] or x["id"] in excluded or (x["limits"] and x["id"] not in picked):
                db.execute("UPDATE events SET status='Expired',expires=? WHERE uid=?",(now,uid))
        counts = dict(crypto_slots=sum(x["classification"]=="Crypto" for x in picked.values()),scanned=len(items),eligible=sum(not x["limits"] for x in valid),
                      shortlisted=len(picked),warming=0,active=0,high=0,invalid=sum(bool(x["invalid"]) for x in items.values()),
                      excluded={g:list(excluded.values()).count(g) for g in REVIEW if g in ("ETF","Equity","Commodity") or g in excluded.values()},
                      pending=0,latest_missing=0,ready_5m=0,recovered=0)
        inactive = sum(not x["active"] for x in items.values())
        counts.update(inactive=inactive,active_invalid=counts["invalid"]-inactive,
                      held=len(held),preload=len(ahead),**readiness.rotation(picked,context,previous))
        priority = set()
        delays = []
        coverage = {}
        for x in items.values():
            if not x["active"]:
                continue
            name = x["venue"]+" "+x["kind"]
            c = coverage.setdefault(name,[0,0])
            c[0] += int(not x["invalid"])
            c[1] += 1
        completed = []
        measured = []
        for x in picked.values():
            other = match(x,other=True)
            if other and ds.gap(x,other) is not None:
                x["new_venue"] = (max(x["seen"],other["seen"])>=now-DAY and
                                  abs(x["seen"]-other["seen"])>=DAY)
            btc = match(x,btc=True)
            spot = match(x,spot=True) if x["kind"]=="perp" else None
            report = ds.evaluate(x,now,p,other,spot,btc)
            report.update(classification=x["classification"],early=x["emerging"],instrument=reference(x),peer=reference(other),spot=reference(spot),
                          btc=reference(btc),policy=asdict(p))
            report["technical"] = context[x["id"]]
            report["evidence"] = telemetry.evidence(report)
            measured.append(report)
            report["hype"] = hype.assess(x["symbol"],report["metrics"],social)
            frame = context[x["id"]]["frames"]["5m"]
            counts["latest_missing"] += int(frame["latest_missing"])
            counts["ready_5m"] += int(frame["state"]=="Ready")
            status = repo.record(db,x,report,now,p)
            if status in repo.ACTIVE or status=="Pending close":
                priority.add(x["id"])
            counts["pending"] += int(status=="Pending close")
            if "recovery_ms" in report:
                delays.append(report["recovery_ms"])
            counts["warming"] += status=="Warming up"
            counts["high"] += report["risk"]>=65
            completed.append(report["completeness"])
        # A score-blind reproducible sample of the full liquid, fresh population.
        eligible = [x for x in valid if not x["limits"]]
        def lottery(x):
            return hashlib.sha256(f"{now//HOUR}-{x['rid']}".encode()).digest()
        for x in sorted(eligible,key=lottery)[:8]:
            if not db.execute("""SELECT 1 FROM snapshots WHERE id=? AND cohort='baseline'
                  AND t>=?""",(x["rid"],now//HOUR*HOUR)).fetchone():
                repo.snapshot(db,x,now,"baseline",dict(instrument=reference(x),as_of=now,
                              version=ds.VERSION,config=p.version,policy=asdict(p)))
        counts["active"] = db.execute("""SELECT count(*) FROM events WHERE
                status IN ('Newly detected','Strengthening','Weakening')""").fetchone()[0]
        counts.update(recovered=len(delays),max_recovery_ms=max(delays,default=None),
                      seconds_after_close=now%STEP//1000)
        counts.update(**signals,**telemetry.summarize(measured))
        arrivals = [r["frames"]["5m"]["arrival_ms"] for r in context.values()]
        counts["close_lags"] = {readiness.name(picked[i]):r["frames"]["5m"]["arrival_ms"] for i,r in context.items()}
        counts.update(within_minute=sum(v is not None and v<=60000 for v in arrivals),
                      observed_closes=sum(v is not None for v in arrivals))
        counts.update(phase=reliability.phase(counts),jobs_5m=jobs,
                      unavailable_groups=reliability.exclusions(items.values(),now))
        counts.update(coverage=coverage,completed=now,interval=interval,version=ds.VERSION,config=p.version,
                      completeness=round(sum(completed)/len(completed)) if completed else None,
                      duration_ms=round((time.perf_counter()-start)*1000))
        db.execute("INSERT OR REPLACE INTO runs VALUES(?,?)",(now,dump(counts)))
    request_history(market,picked,now,priority,{**held,**ahead})
    return counts


def main():
    offline.install_guard()
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--once",action="store_true")
    parser.add_argument("--interval",type=int,default=60)
    for name,value in asdict(ds.Policy()).items():
        if name=="weights":
            parser.add_argument("--weights",type=int,nargs=7,default=value)
        else:
            parser.add_argument("--"+name.replace("_","-"),type=int,default=value)
    args = vars(parser.parse_args())
    once = args.pop("once")
    interval = args.pop("interval")
    if not 30<=interval<=600:
        parser.error("Scan interval must be 30 to 600 seconds")
    args["weights"] = tuple(args["weights"])
    try:
        policy = ds.Policy(**args)
    except ValueError:
        parser.error("Invalid discovery settings. Check limits and weight totals.")
    stop = threading.Event()
    for sig in (signal.SIGINT,signal.SIGTERM):
        signal.signal(sig,lambda *_:stop.set())
    try:
        research = Research()
        with exclusive(research.root):
            market = MarketStore()
            cold = True
            while not stop.is_set():
                start = time.monotonic()
                try:
                    if not once:
                        if cold:
                            wait_for_quotes(market,stop)
                            cold = False
                        if stop.is_set():
                            break
                        wait_for_close(market,stop,interval)
                        if stop.is_set():
                            break
                    result = scan(market,research,policy,interval=interval)
                    result.pop("close_lags",None)
                    print(dump(result),flush=True)
                except sqlite3.OperationalError as exc:
                    if once or exc.sqlite_errorcode not in (sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED):
                        raise
                    print("Market storage busy. Retrying next interval.",flush=True)
                if once:
                    break
                stop.wait(max(1,interval-(time.monotonic()-start)))
        return 0
    except (OSError,sqlite3.Error,ValueError) as exc:
        print("Scanner unavailable. Check clock, lock and local storage.",type(exc).__name__)
        return 1


if __name__=="__main__":
    sys.exit(main())
