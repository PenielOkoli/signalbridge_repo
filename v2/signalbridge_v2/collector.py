"""Explicit opt-in public data process. Never imported by the dashboard."""
import argparse
from contextlib import contextmanager
import http.client
import os
from pathlib import Path
import random
import signal
import sqlite3
import sys
import tempfile
import threading
import time

from . import feeds, public_http
from .market_store import MarketStore, ROOT, clock, dump


@contextmanager
def exclusive(root):
    with (root / "collector.lock").open("a+b") as handle:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield  # Closing the handle releases the lock, including on process exit.


class Stopped(Exception):
    pass


class FeedIssue(ValueError):
    """Only fixed, local messages may be displayed."""


class Worker:
    def __init__(self, venue, store, stop, transport=public_http.get, keep=300):
        self.venue, self.store, self.stop = venue, store, stop
        self.transport, self.keep = transport, keep
        self.blocked = self.next_call = 0
        self.due, self.failures = {}, {}
        self.automatic = set()
        self.partial = {}
        self.failed = False

    def request(self, kind, op, **options):
        if self.stop.wait(max(0,self.next_call-time.monotonic())):
            raise Stopped
        self.next_call = time.monotonic()+0.6
        return self.transport(self.venue,kind,op,**options)

    def execute(self, kind, job, gap, task, symbol=""):
        key = kind,job
        start = time.monotonic()
        if start < max(self.blocked,self.due.get(key,0)) or self.stop.is_set():
            return
        error = None
        try:
            task()
        except public_http.Rejected as exc:
            error = f"HTTP {exc.status}"
            if exc.status in (403,429,418):
                self.blocked = time.monotonic() + (610 if exc.status==403 else 120)
        except (OSError,http.client.HTTPException) as exc:
            error = type(exc).__name__
        except FeedIssue as exc:
            error = str(exc)
        except (ValueError, KeyError, TypeError, AttributeError, IndexError, ArithmeticError, RecursionError):
            error = "Invalid or incomplete public response"
        end = time.monotonic()
        if error:
            self.failed = True
            n = self.failures.get(key,0)+1
            self.failures[key] = n
            # Two scheduled retries. Then only one half-open probe per two minutes.
            gap = (120 if n>=3 else 2**n) + random.uniform(0,2)
            if n>=3:
                error += " (circuit open)"
        else:
            if self.failures.pop(key,None):
                print(self.venue,kind,symbol,job,"recovered",flush=True)
        self.due[key] = end+gap
        self.store.record(self.venue,kind,job,clock(),int((end-start)*1000),error)
        if error:
            print(self.venue,kind,symbol,job,error,"failure",n,"retry in at least",int(gap),"s",flush=True)
        return not error

    def metadata(self, kind):
        rows = feeds.catalog(lambda op,**kw:self.request(kind,op,**kw), self.venue,kind)
        self.store.catalog(self.venue,kind,rows,clock())

    def ticks(self, kind):
        meta = self.store.universe(self.venue,kind)
        if not meta:
            raise FeedIssue("No active catalog for tickers")
        start = clock()
        body = self.request(kind,"ticks")
        now = clock()
        items = {}
        source = body.get("time") if self.venue=="Bybit" else None
        for row in feeds.unwrap(self.venue,kind,"ticks",body):
            if isinstance(row,dict) and (symbol:=row.get("symbol")) in meta:
                items[symbol] = feeds.ticker(meta[symbol],row,source)
        if not items:
            raise FeedIssue("No matching ticker symbols")
        self.store.ticks(self.venue,kind,items,now,now-start)

    def detail(self, ident, meta, job, research=False):
        kind = meta["kind"]
        now = clock()
        if job in public_http.FRAMES:
            step = public_http.FRAMES[job][0]
            edge = now//step*step
            limit = min(self.keep,60) if research else self.keep
            start = edge - (limit-1)*step
            with self.store.db() as db:
                have = {r[0] for r in db.execute(
                    "SELECT t FROM candles WHERE id=? AND frame=? AND complete AND available BETWEEN t+? AND ? AND t>=?",
                    (ident,job,step,now,start))}
            if meta.get("listed"):
                start = max(start,min(edge,meta["listed"]//step*step))
            required = range(max(start,edge-49*step),edge,step)
            if research and required and all(t in have for t in required):
                return True
            start = next((t for t in range(start,edge+step,step) if t not in have),edge)
            rows = feeds.history(lambda op,**kw:self.request(kind,op,**kw),
                                 meta,job,start,edge+step,now)
            if not rows:
                raise FeedIssue("No valid candles in requested window")
            self.store.bars(ident,job,rows)
            if self.venue=="Bybit" and job in ("5m","1h"):
                # REST backfills can overlap a final already written by the stream.
                # Compare complete values without changing a frozen observation.
                from .stream import check_saved
                try:
                    check_saved(self.store,ident,job,rows,clock())
                except ValueError:
                    self.store.record(self.venue,kind,"stream_reject",clock(),0,"REST disagreement")
                    print("Conflicting closed bar",ident,job,"excluded from discovery",flush=True)
            if research:
                have.update(r[0] for r in rows if r[-1])
                missing = [t for t in required if t not in have]
                if missing:
                    reason = "latest close pending" if missing[-1]==edge-step else "internal gap"
                    return f"{reason}, {len(missing)} closed bars missing"
        else:
            body = self.request(kind,job,symbol=meta["symbol"])
            result = feeds.detail(meta,job,body)
            with self.store.db(True) as db:
                db.execute("INSERT OR REPLACE INTO details VALUES(?,?,?,?)",
                           (ident,job,dump(result),clock()))
                if job=="book":
                    db.execute("DELETE FROM demand WHERE id=? AND frame='book'",(ident,))
        return True

    def cycle(self, once=False):
        wanted = {}
        for kind in ("perp","spot"):
            self.execute(kind,"meta",21600,lambda:self.metadata(kind))
            self.execute(kind,"ticks",20,lambda:self.ticks(kind))
            for ident,meta,frame in self.store.demand(self.venue,kind,clock()):
                wanted[ident,frame] = meta
                if self.venue=="MEXC" and kind=="perp" and frame=="1h":
                    wanted[ident,"funding"] = meta
        # Explicit user demand shares job keys but always takes precedence.
        research = set()
        priority = set()
        background = set()
        for ident,meta,depth in self.store.scanner_jobs(self.venue,clock()):
            if depth==4:
                background.add(ident)
            if depth in (2,3):
                priority.add(ident)
            tasks = ["5m","1h"]
            if depth in (1,2):
                tasks.append("book")
            if depth!=4 and self.venue=="MEXC" and meta["kind"]=="perp":
                tasks.append("funding")
            for task in tasks:
                if (ident,task) not in wanted:
                    wanted[ident,task] = meta
                    research.add((ident,task))
        # Oldest due job first. Recheck bulk deadlines between detail jobs.
        jobs = []
        for (ident,job),meta in wanted.items():
            key = meta["kind"],f"{ident}:{job}"
            if (ident,job) not in research and key in self.automatic:
                self.automatic.discard(key)
                self.partial.pop(key,None)
                if key not in self.failures and job in ("5m","1h"):
                    self.due.pop(key,None)
            auto = (ident,job) in research
            due = self.due.get(key,0)
            # Owner jobs first. Age overdue work out of the priority tiers.
            tier = (0 if ident in priority and job=="5m" else
                    1 if job=="5m" else
                    2 if ident in priority and job=="1h" else 3 if job=="1h" else 4)
            if due and due < time.monotonic()-90:
                tier = -1
            if auto and ident in background:
                tier = 5 if job=="5m" else 6
            jobs.append((auto,tier if auto else 0,due,ident,job))
        for auto,_,_,ident,job in sorted(jobs):
            meta = wanted[ident,job]
            gap = {"book":30,"funding":120,"1m":30,"5m":60,"15m":90,"1h":120,
                   "4h":180,"1d":300}[job]
            if auto:
                # Once a frame has closed there is no need to poll it again before
                # the next boundary. An open circuit still owns its retry schedule.
                gap = {"book":300,"funding":300,"5m":120,"1h":600}[job]
                if job in ("5m","1h"):
                    seconds = public_http.FRAMES[job][0]//1000
                    window = clock()//(seconds*1000)
                    gap = seconds+2
            key = meta["kind"],f"{ident}:{job}"
            ready = None
            def collect():
                nonlocal ready
                ready = self.detail(ident,meta,job,auto)
            symbol = str(meta["symbol"])
            ran = self.execute(*key,gap,collect,symbol if symbol.isascii() and symbol.isprintable() else "")
            if auto and ran:
                self.automatic.add(key)
                if job in ("5m","1h"):
                    # Anchor to the window we requested, even if the response
                    # arrived after the next close. Never skip that new window.
                    remaining = max(0, (window+1)*seconds + 2 - clock()/1000)
                    if ready is not True:
                        count = self.partial.get(key,0)+1
                        self.partial[key] = count
                        delay = 5 if job=="5m" and count==1 and str(ready).startswith("latest close") else (
                            15 if count==1 else 60 if count==2 else 120)
                        remaining = min(remaining,delay)
                        if count in (1,3):
                            print(self.venue,meta["kind"],symbol,job,ready,"attempt",count,flush=True)
                    elif self.partial.pop(key,None):
                        print(self.venue,meta["kind"],symbol,job,"history recovered",flush=True)
                    self.due[key] = time.monotonic()+min(gap,remaining)
            if ran is not None and not once:
                # Rebuild priorities and check bulk deadlines before the next job.
                # request() still enforces the per-venue network spacing.
                return auto and job=="5m" and ran
        return False

    def run(self, once):
        try:
            while not self.stop.is_set():
                burst = self.cycle(once)
                if once or (not burst and self.stop.wait(1)):
                    break
        except Stopped:
            pass
        except Exception as exc:
            print(self.venue,"worker stopped",type(exc).__name__,flush=True)
            self.failed = True

    def smoke(self):
        try:
            for kind in ("perp","spot"):
                for name,task in (("meta",self.metadata),("ticks",self.ticks)):
                    ok = self.execute(kind,name,0,lambda:task(kind))
                    print(self.venue,kind,name,"OK" if ok else "FAILED",flush=True)
                    if not ok:
                        self.failed = True
                with self.store.db() as db:
                    row = db.execute("""SELECT i.id FROM instruments i JOIN latest USING(id)
                        WHERE venue=? AND kind=? AND symbol IN ('BTCUSDT','BTC_USDT')
                        AND payload IS NOT NULL""",(self.venue,kind)).fetchone()
                if not row:
                    self.failed = True
                    print(self.venue,kind,"BTC detail checks skipped",flush=True)
                    continue
                meta = next(m for m in self.store.universe(self.venue,kind).values() if m["base"]=="BTC")
                jobs = [*public_http.FRAMES,"book"]
                if (self.venue,kind)==("MEXC","perp"):
                    jobs.append("funding")
                for job in jobs:
                    ok = self.execute(kind,job,0,lambda:self.detail(row[0],meta,job))
                    if not ok:
                        self.failed = True
                    print(self.venue,kind,job,"OK" if ok else "FAILED",flush=True)
        except Stopped:
            self.failed = True
        except Exception as exc:
            print(self.venue,"smoke failed",type(exc).__name__,flush=True)
            self.failed = True


def run(store, args):
    stop = threading.Event()
    for sig in (signal.SIGTERM,signal.SIGINT):
        signal.signal(sig,lambda *_:stop.set())
    workers = [Worker(v,store,stop,keep=30 if args.smoke else args.candles)
               for v in public_http.HOSTS]
    threads = [threading.Thread(target=w.smoke if args.smoke else w.run,
                                args=() if args.smoke else (args.once,)) for w in workers]
    if not args.once and not args.smoke:
        from . import stream
        threads.extend(stream.threads(store,stop))
    try:
        if not args.smoke:
            store.prune(clock(),args.hours,args.candles)
        for thread in threads:
            thread.start()
        deadline = time.monotonic()+300
        while (any(t.is_alive() for t in threads) if args.once or args.smoke else all(t.is_alive() for t in threads)):
            for thread in threads:
                thread.join(0.5)
            if time.monotonic()>=deadline:
                store.prune(clock(),args.hours,args.candles)
                deadline = time.monotonic()+300
        if not stop.is_set() and not args.once and not args.smoke:
            raise RuntimeError("Collector thread exited unexpectedly")
    finally:
        stop.set()
        for thread in threads:
            if thread.ident:
                thread.join()
        if not args.smoke:
            store.record("Local","all","stopped",clock(),0)
    return int(any(w.failed for w in workers))


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--public",action="store_true",required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once",action="store_true")
    mode.add_argument("--smoke",action="store_true")
    parser.add_argument("--hours",type=int,default=12)
    parser.add_argument("--candles",type=int,default=300)
    parser.add_argument("--mib",type=int,default=512)
    args = parser.parse_args()
    if not (1<=args.hours<=168 and 30<=args.candles<=1000 and 64<=args.mib<=4096):
        parser.error("Use 1-168 hours, 30-1000 candles and 64-4096 MiB.")
    sys.addaudithook(public_http.guard)
    try:
        ROOT.mkdir(mode=0o700,exist_ok=True)
        MarketStore.check(ROOT)
        with exclusive(ROOT):
            if args.smoke:
                with tempfile.TemporaryDirectory() as tmp:
                    return run(MarketStore(Path(tmp)),args)
            return run(MarketStore(ROOT,args.mib),args)
    except (OSError,sqlite3.Error) as exc:
        print("Collector unavailable. Check lock, storage and size limit.",type(exc).__name__)
        return 1


if __name__=="__main__":
    sys.exit(main())
