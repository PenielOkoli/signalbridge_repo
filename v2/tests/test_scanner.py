"""Deterministic synthetic discovery examples. No exchange transport."""
import json
import sqlite3
import sys
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path

from test_containment import V2, IsolatedInstallation, Browser
sys.path.insert(0, str(V2))
from signalbridge_v2 import discovery as ds
from signalbridge_v2.scanner import scan, Research, exclusive
from signalbridge_v2.market_store import MarketStore, HOUR, clock

STEP = 300000
T = 1800000000000


def quote(i=1, base="ETH", venue="Bybit", kind="perp", now=T):
    symbol = base + ("_USDT" if venue=="MEXC" and kind=="perp" else "USDT")
    return dict(id=i, venue=venue, symbol=symbol, kind=kind, base=base, quote="USDT",
                active=True, listed=now-100*24*HOUR, seen=now-50*24*HOUR, source=now,
                received=now, last="102", turnover="15000000", spread=".02", bid="101.99",
                ask="102.01", multiplier=".01" if venue=="MEXC" else None, oi="110",
                funding=".0001", interval=480, missing=[], error=None, depth="30000")


def series(end=T, close="102", vol=400):
    result = {}
    for i in range(49):
        v = D(vol if i==0 else 200 if i in (1,2) else 100)
        c = D(close if not i else 100)
        result[end-(i+1)*STEP] = dict(o=D(100),h=max(D("100.5"),c),l=min(D("99.5"),c),
                                       c=c,v=v,q=v*c)
    return result


class Signals(unittest.TestCase):
    def test_volume_and_breakout(self):
        bars = series()
        bars[T-10*STEP]["v"] = D(1000000)
        m = ds.features(bars,T)
        self.assertEqual(m["relative_volume"],4)
        self.assertEqual(m["acceleration"],2)
        self.assertEqual(m["turnover_ratio"],D("4.08"))
        self.assertEqual(m["return_5m"],2)
        self.assertEqual(m["return_4h"],2)
        self.assertTrue(m["sustained"])
        self.assertEqual(m["structure"],"breakout")
        self.assertEqual(ds.features(series(close="97"),T)["structure"],"breakdown")

    def test_wick_failure_and_gaps(self):
        bars=series(close="100")
        bars[T-STEP]["h"]=D(105)
        self.assertEqual(ds.features(bars,T)["structure"],"wick only")
        bars[T-2*STEP].update(c=D(102),h=D(103))
        self.assertEqual(ds.features(bars,T)["structure"],"failed breakout")
        bars.pop(T-4*STEP)
        bars[T]=dict(c=D(9999))
        m=ds.features(bars,T)
        self.assertIsNone(m["relative_volume"])
        self.assertIsNone(m["return_15m"])
        self.assertEqual(m["return_5m"],-D(2)/102*100)

    def test_equivalence_and_normalization(self):
        a=quote(base="1000PEPE")
        b=quote(base="PEPE",venue="MEXC")
        b["last"]=".102"
        self.assertEqual(ds.gap(a,b),0)
        for other in (dict(b,source=T-31000),dict(b,base="DOGE"),dict(b,kind="spot")):
            self.assertIsNone(ds.gap(a,other))
        self.assertIsNone(ds.gap(quote(base="ABC"),quote(base="ABC",venue="MEXC")))
        self.assertEqual(ds.funding(".001",240),D(".2"))
        self.assertIsNone(ds.funding(".001",None))


def seed(store, rows, now=T, bars=True):
    from itertools import groupby
    def group(x):
        return x["venue"],x["kind"]
    for (v,k), batch in groupby(sorted(rows,key=group),group):
        batch=list(batch)
        meta={x["symbol"]:{field:x[field] for field in
              ("base","quote","venue","symbol","kind","listed","multiplier","interval","active")}
              for x in batch}
        for m in meta.values():
            m.update(pair=m["base"]+"/USDT",status="Trading")
        store.catalog(v,k,meta,now)
        ticks={x["symbol"]:{field:x[field] for field in
               ("last","turnover","bid","ask","spread","oi","funding","interval","source","missing")}
               for x in batch}
        for tick in ticks.values():
            tick.update(next_funding=None,oi_value=None)
            if k=="spot":
                tick.update(oi=None,funding=None,interval=None)
        store.ticks(v,k,ticks,now,5)
    if bars:
        with store.db() as db:
            ids = [r[0] for r in db.execute("SELECT id FROM instruments")]
        for i in ids:
            store.bars(i,"5m",[(t,*row.values(),True) for t,row in series(now).items()],now)
            store.bars(i,"1h",[(now-n*HOUR,100,102,99,c,100,True) for n,c in ((1,102),(25,100))],now)


class Model(unittest.TestCase):
    def report(self, close="102", **override):
        x = ds.screen(dict(quote(),**override),T,ds.Policy())
        x["metrics"]=dict(ds.features(series(close=close),T),return_24h=D(2))
        return ds.evaluate(x,T,ds.Policy())

    def test_bearish_and_bullish(self):
        report=self.report()
        self.assertEqual(report["direction"],"bullish")
        self.assertEqual(report["components"]["Participation"],25)
        self.assertEqual(report["components"]["Momentum"],D("7.50"))
        self.assertEqual(report["components"]["Structure"],15)
        self.assertEqual(report["score"],D("47.50"))
        self.assertIsNone(report["components"]["Liquidity"])
        self.assertEqual(report["status"],"Watching")
        self.assertEqual(self.report("97")["direction"],"bearish")
        spot=self.report(kind="spot",funding=None,oi=None)
        self.assertNotIn("Positioning",spot["components"])
        self.assertEqual(spot["components"]["Participation"],D("29.41"))

    def test_low_liquidity_spike_and_listing(self):
        result=self.report(turnover="200",spread=".99",listed=T-100,depth="100")
        self.assertEqual(result["status"],"Rejected")
        self.assertIn("Low liquidity",result["rejected"])
        self.assertIn("Excessive spread",result["rejected"])
        self.assertEqual(result["components"]["Emerging"],5)
        first=self.report(listed=None,seen=T)
        self.assertIsNone(first["components"]["Emerging"])
        self.assertTrue(first["metrics"]["first_seen"])

    def test_oi_funding_and_timestamp_checks(self):
        report=self.report(prior=dict(oi="125",price="105",rate=".01",spread="4"),funding=".002")
        self.assertEqual(report["metrics"]["oi_change"],-12)
        self.assertEqual(report["metrics"]["funding_change"],D(".19"))
        self.assertIn("Potential long squeeze",report["risks"])
        self.assertTrue(report["contrary"])
        for bad in (dict(source=T-80000),dict(source=T+1),dict(received=T+1),
                    dict(venue="MEXC",multiplier=None),dict(active=False)):
            self.assertEqual(self.report(**bad)["status"],"Rejected")
        with self.assertRaises(ValueError):
            ds.Policy(weights=(10,)*7)

    def test_rotation_and_cross_matching(self):
        from signalbridge_v2.scanner import shortlist,peers
        rows=[ds.screen(quote(i,str(i)),T,ds.Policy()) for i in range(1,201)]
        a=shortlist(rows,T,20)
        b=shortlist(rows,T+30*60000,20)
        self.assertEqual(len(a),20)
        self.assertNotEqual(set(a),set(b))
        x,y,z=quote(),quote(2,venue="MEXC"),quote(3,kind="spot")
        for item in (x,y,z):
            ds.screen(item,T,ds.Policy())
        find=peers([x,y,z])
        self.assertIs(find(x,other=True),y)
        self.assertIs(find(x,spot=True),z)
        self.assertEqual(ds.gap(x,z,True),0)
        self.assertIsNone(peers([x,y,y])(x,other=True))


class Pipeline(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.market=MarketStore(self.root/"market")
        self.repo=Research(self.root/"research")
        self.policy=ds.Policy(threshold=40)

    def test_empty_warming_and_stale(self):
        self.assertEqual(scan(self.market,self.repo,now=T)["active"],0)
        seed(self.market,[quote()],bars=False)
        result=scan(self.market,self.repo,now=T)
        self.assertEqual((result["warming"],result["active"]),(1,0))
        with self.market.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM scanner_demand").fetchone()[0],1)
        self.assertEqual(scan(self.market,self.repo,now=T+100000)["shortlisted"],0)

    def test_restart_dedup_and_expiry(self):
        seed(self.market,[quote()])
        result=scan(self.market,self.repo,self.policy,T)
        self.assertEqual(result["active"],1)
        again=Research(self.repo.root)
        scan(self.market,again,self.policy,T+5000)
        with again.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT count(*) FROM snapshots").fetchone()[0],2)
            self.assertEqual(db.execute("SELECT count(*) FROM outcomes").fetchone()[0],10)
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE snapshots SET body='{}'")
        scan(self.market,again,self.policy,T+25*60000)
        with again.db() as db:
            self.assertEqual(db.execute("SELECT status FROM events").fetchone()[0],"Expired")
        with exclusive(self.repo.root),self.assertRaises(OSError):
            with exclusive(self.repo.root):
                self.fail()

    def test_point_in_time_candle_visibility(self):
        seed(self.market,[quote()])
        with self.market.db(True) as db:
            db.execute("UPDATE candles SET available=? WHERE frame='5m' AND t=?",(T+2000,T-STEP))
        self.assertEqual(scan(self.market,self.repo,self.policy,T)["warming"],1)
        self.assertEqual(scan(self.market,self.repo,self.policy,T+3000)["active"],1)
        with self.repo.db() as db:
            original=json.loads(db.execute("SELECT body FROM snapshots WHERE cohort='screen'").fetchone()[0])
            self.assertIsNone(original["metrics"]["relative_volume"])

    def test_cooldown_and_state_changes(self):
        from signalbridge_v2.research import record
        seed(self.market,[quote()])
        scan(self.market,self.repo,self.policy,T)
        with self.repo.db() as db:
            body=json.loads(db.execute("SELECT report FROM events").fetchone()[0])
            body["score"]=D(body["score"])
            x=dict(quote(),rid=1)
            for n,(score,status) in enumerate([(62,"Strengthening"),(50,"Weakening")]):
                actual=record(db,x,dict(body,score=D(score)),T+1000+n,self.policy)
                self.assertEqual(actual,status)
            record(db,x,dict(body,status="Rejected"),T+3000,self.policy)
            self.assertEqual(record(db,x,body,T+4000,self.policy),"Watching")
            self.assertEqual(body["priority"],"Cooldown")

    def test_observed_missing_delayed_delisted(self):
        from signalbridge_v2.research import settle
        seed(self.market,[dict(quote(),last="100")])
        scan(self.market,self.repo,self.policy,T)
        with self.repo.db() as db:
            for n,price in [(5,98),(10,105),(15,103),(65.5,101)]:
                t=int(T+n*60000)
                db.execute("INSERT INTO samples(id,bucket,observed,available,price) VALUES(1,?,?,?,?)",
                           (t//STEP,t,t,str(price)))
            settle(db,T+14*60000)
            self.assertEqual(db.execute("SELECT count(*) FROM outcomes WHERE state='pending'").fetchone()[0],10)
            settle(db,T+5*HOUR)
            db.execute("UPDATE instruments SET inactive=?",(T+6*HOUR,))
            db.execute("UPDATE instruments SET inactive=NULL")
            settle(db,T+73*HOUR)
            outcomes={r["minutes"]:r for r in db.execute("SELECT * FROM outcomes")}
            self.assertEqual([outcomes[n]["state"] for n in (15,60,240,1440,4320)],
                             ["observed","delayed","missing","delisted","delisted"])
            self.assertEqual([D(outcomes[15][k]) for k in ("movement","up","down")],[3,5,-2])
            self.assertIsNone(outcomes[60]["up"])


    def test_controlled_collector_handoff(self):
        import threading
        from unittest.mock import patch
        from signalbridge_v2.collector import Worker
        from signalbridge_v2.scanner import depth
        seed(self.market,[quote()],bars=False)
        scan(self.market,self.repo,self.policy,T)
        calls=[]
        def transport(venue,kind,op,**kw):
            calls.append((op,kw))
            if op=="book":
                return dict(retCode=0,result=dict(s="ETHUSDT",b=[["100","20"]],a=[["101","15"]],ts=T))
            step=STEP if kw["frame"]=="5m" else HOUR
            return dict(retCode=0,time=T,result=dict(category="linear",symbol="ETHUSDT",
                        list=[[T-step,"100","102","99","100","20","2001"]]))
        worker=Worker("Bybit",self.market,threading.Event(),transport)
        for k in ("perp","spot"):
            for job in ("ticks","meta"):
                worker.due[k,job]=float("inf")
        with patch("signalbridge_v2.collector.clock",return_value=T),patch.object(worker.stop,"wait",return_value=False):
            worker.cycle(True)
            worker.cycle(True)
            self.assertEqual(len(calls),3)
            self.market.action(1,"history","5m",T)
            worker.cycle(True)
            # Two owner frames of 300 periods require two pages each.
            self.assertEqual(sorted(kw["frame"] for op,kw in calls[3:]),
                             ["1h","1h","5m","5m"])
        with self.market.db() as db:
            self.assertEqual(db.execute("SELECT turnover FROM candles LIMIT 1").fetchone()[0],"2001")
            book=json.loads(db.execute("SELECT payload FROM details WHERE job='book'").fetchone()[0])
            self.assertEqual(depth(quote(),dict(book,received=T),T),1515)

    def test_opposite_funding_and_misalignment(self):
        x=ds.screen(quote(),T,self.policy)
        y=ds.screen(dict(quote(2,venue="MEXC"),funding="-.0001"),T,self.policy)
        x["metrics"]=dict(ds.features(series(),T),return_24h=D(2))
        y["metrics"]=dict(ds.features(series(vol=200),T),return_24h=D(2))
        m=ds.evaluate(x,T,self.policy,y)["metrics"]
        self.assertEqual((m["volume_gap"],m["funding_gap"],m["confirmation"]),(2,D(".02"),1))
        y["source"]-=31000
        self.assertIsNone(ds.evaluate(x,T,self.policy,y)["metrics"]["confirmation"])


class DiscoveryWeb(IsolatedInstallation):
    def test_no_dashboard_scan_and_history(self):
        import re
        now=clock()
        edge=now//STEP*STEP
        market=MarketStore(self.work/".market")
        research=Research(self.work/".research")
        seed(market,[quote(now=now)],now,False)
        market.bars(1,"5m",[(t,*row.values(),True) for t,row in series(edge).items()],now)
        hour=now//HOUR*HOUR
        market.bars(1,"1h",[(hour-j*HOUR,100,102,99,c,100,True) for j,c in ((1,102),(25,100))],now)
        scan(market,research,ds.Policy(threshold=40),now)
        with self.running() as port:
            self.assertEqual(Browser(port).request("/discovery")[0],303)
            owner=self.setup_owner(port)
            for tab in ("all","rejected","active","history","emerging","bullish","bearish",
                        "volume","position","breaks","risk","hype"):
                code,html,_=owner.request("/discovery?poll=1&tab="+tab)
                self.assertEqual(code,200,tab)
                self.assertIn("Feed diagnostics",html)
                self.assertIn("Rolling reliability",html)
                self.assertIn("Market connections",html)
                self.assertIn("Core complete",html)
                self.assertIn("Active feed issues",html)
                if tab=="hype":
                    self.assertIn("Hype /100",html)
                if tab in ("history","active"):
                    uid=re.findall(r'uid=([a-f0-9]{32})',html)
                    self.assertTrue(uid)
                    for item in uid:
                        status,page,_=owner.request("/discovery?tab="+tab+"&uid="+item)
                        self.assertEqual(status,200)
                        self.assertIn("data-bars",page)
                        if tab=="active":
                            self.assertIn("All checks and thresholds",page)
                        self.assertIn("Score breakdown" if tab=="active" else "Subsequent observations",page)
            self.assertEqual(owner.request("/discovery?tab=unknown")[0],400)
            self.assertEqual(owner.request("/discovery?sort=invalid")[0],400)
        with research.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM runs").fetchone()[0],1)

    def test_cli_guard_restart_and_invalid_policy(self):
        from test_containment import MONITOR
        import subprocess
        code=MONITOR+"""
def denied(event,args):
    if event in ('open','sqlite3.connect') and '.state' in str(args[0]):
        raise AssertionError
sys.addaudithook(denied)
from signalbridge_v2.scanner import main
assert main()==0
assert 'signalbridge_v2.collector' not in sys.modules
assert 'signalbridge_v2.public_http' not in sys.modules
try: sys.audit('socket.connect',None,('127.0.0.1',9000))
except PermissionError: pass
else: raise AssertionError
"""
        cmd=[sys.executable,"-I","-B","-c",code,"--once"]
        for _ in range(2):
            result=subprocess.run(cmd,env=self.env,cwd=self.work,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn('"scanned":0',result.stdout)
        self.assertFalse((self.work/".state").exists())
        result=subprocess.run([*cmd,"--limit","101"],env=self.env,cwd=self.work,capture_output=True)
        self.assertNotEqual(result.returncode,0)
