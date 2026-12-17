"""Opt-in offline scale check. Uses disposable stores and a fixed synthetic timeline."""
import json
from pathlib import Path
import tempfile
import time
import tracemalloc

from test_scanner import MarketStore, Research, scan, seed, series, quote, T, HOUR, ds
from signalbridge_v2.offline import install_guard


def main():
    install_guard()
    with tempfile.TemporaryDirectory() as folder:
        market = MarketStore(Path(folder)/"market")
        repo = Research(Path(folder)/"research")
        rows = [quote(n, "BTC" if n==0 else f"X{n}",v,k)
                for v in ("Bybit","MEXC") for k in ("perp","spot") for n in range(1000)]
        seed(market,rows,bars=False)
        policy = ds.Policy()
        first = scan(market,repo,policy,T)
        assert first["scanned"]==4000 and first["warming"]==60
        with market.db() as db:
            ids = [r[0] for r in db.execute("SELECT id FROM scanner_demand")]
        for i in ids:
            market.bars(i,"5m",[(t,*x.values(),True) for t,x in series().items()],T)
            market.bars(i,"1h",[(T-j*HOUR,100,102,99,c,100,True) for j,c in ((1,102),(25,100))],T)
        times = []
        for i in range(1,4):
            start = time.perf_counter()
            result = scan(market,repo,policy,T+1000*i)
            times.append(round((time.perf_counter()-start)*1000))
            assert result["scanned"]==4000 and result["shortlisted"]==60 and not result["warming"]
        tracemalloc.start()
        scan(market,repo,policy,T+5000)
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        print(json.dumps(dict(cold_ms=first["duration_ms"],warm_ms=times,peak_python_bytes=peak,
                              file_bytes=repo.path.stat().st_size,summary=result)))


if __name__=="__main__":
    main()
