"""Standalone deterministic load replay using temporary databases and no live APIs."""
import json
import tempfile
import time
from pathlib import Path
from test_scanner import MarketStore, Research, T, STEP, quote, seed, ds
from signalbridge_v2 import stream, scanner
from signalbridge_v2.offline import install_guard


def main():
    install_guard()
    start = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp:
        store = MarketStore(Path(tmp)/"market")
        repo = Research(Path(tmp)/"research")
        rows = [quote(i,"TOKEN"+str(i)) for i in range(1,85)]
        seed(store,rows,bars=False)
        total = conflicts = 0
        samples = []
        for cycle in range(288):
            now = T+cycle*STEP
            if cycle%48==0:
                store = MarketStore(store.root)
                repo = Research(repo.root)
            batch = {}
            for ident in range(1,85):
                price = 100+(ident+cycle)%21
                batch[f"TOKEN{ident}USDT"] = dict(last=str(price),turnover="20000000",
                    bid=str(price),ask=str(price+.01),spread=".01",source=now,missing=[],
                    funding=None,next_funding=None,oi=None,oi_value=None,interval=None)
                if cycle%31==0 and ident%7==0:
                    continue
                bar = (now-STEP,100,125,85,price,100,10000,True)
                entry = ident,"5m",bar
                stream.persist(store,entry,now)
                total += 1
                if ident==1:
                    stream.persist(store,entry,now+1)
                    try:
                        stream.persist(store,(ident,"5m",(*bar[:4],99,*bar[5:])),now+2)
                    except ValueError:
                        conflicts += 1
            store.ticks("Bybit","perp",batch,now,10)
            if cycle%12==0:
                store.prune(now,12,100)
            tic = time.perf_counter()
            result = scanner.scan(store,repo,ds.Policy(),now+1000)
            samples.append(time.perf_counter()-tic)
            if result["shortlisted"]>60:
                raise RuntimeError("shortlist overflow")
        with store.db() as db:
            count = db.execute("SELECT count(*) FROM candles").fetchone()[0]
            if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok" or count>84*112:
                raise RuntimeError("cache bound or integrity failure")
        with repo.db() as db:
            if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
                raise RuntimeError("research integrity failure")
        if conflicts!=288:
            raise RuntimeError("missed conflict")
        print(json.dumps(dict(simulated_hours=24,scan_interval_seconds=300,
            seconds=round(time.perf_counter()-start,2),accepted=total,conflicts_detected=conflicts,
            scanner_p95_ms=round(sorted(samples)[273]*1000),remaining_bars=count,
            market_mib=round(store.path.stat().st_size/1048576,2),
            research_mib=round(repo.path.stat().st_size/1048576,2))))
if __name__=="__main__":
    main()
