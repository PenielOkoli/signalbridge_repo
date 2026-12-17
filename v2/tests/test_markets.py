"""Offline tests. market_samples.json selects fields from MEXC's published examples."""
import json
import sys
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import patch

from test_containment import Browser, IsolatedInstallation, V2

sys.path.insert(0, str(V2))
from signalbridge_v2 import feeds, public_http as net
from signalbridge_v2.market_store import MarketStore, quality, compare
from signalbridge_v2.collector import Worker, exclusive

SAMPLES = json.loads(Path(__file__).with_name("market_samples.json").read_text(), parse_float=D)
BTC = dict(symbol="BTCUSDT", baseCoin="BTC", quoteCoin="USDT", settleCoin="USDT",
           contractType="LinearPerpetual", status="Trading")
CONTRACT = dict(BTC, symbol="BTC_USDT", contractSize="0.0001", futureType=1, state=0)
T = 1800000000000
BY = ("Bybit", "perp")
MX = ("MEXC", "perp")
H = 3600000


class Adapter(unittest.TestCase):
    def test_units(self):
        meta = feeds.instrument(*MX, CONTRACT)
        tick = feeds.ticker(meta, SAMPLES["perp"], None)
        self.assertEqual(tick["native_pct"], D("1.4"))
        self.assertEqual(tick["volume"], D("95483.0625"))
        self.assertEqual(tick["oi"], D("38148.5808"))
        self.assertEqual(tick["funding"], 0)
        self.assertIsNone(tick["open"])
        self.assertIsNone(feeds.ticker(dict(meta, multiplier=None), SAMPLES["perp"], T)["oi"])
        meta = feeds.instrument("MEXC","spot",dict(symbol="BTCUSDT",baseAsset="BTC",quoteAsset="USDT",status="1"))
        tick = feeds.ticker(meta, SAMPLES["spot"], None)
        self.assertEqual(tick["native_pct"], D("0.400048"))
        self.assertEqual(tick["spread"], D(".03"))
        self.assertIsNone(tick["turnover"])
        self.assertIn("turnover",tick["missing"])

    def test_bybit_and_invalid(self):
        self.assertIsNone(feeds.instrument(*BY,dict(BTC,contractType="LinearFutures")))
        meta = feeds.instrument(*BY, BTC)
        tick = feeds.ticker(meta,dict(price24hPcnt="-0.0007",lastPrice="1.234567890123456789",
                                    bid1Price="NaN",ask1Price="-2",volume24h="1e9999"),T)
        self.assertEqual(tick["native_pct"],D("-0.07"))
        self.assertEqual(str(tick["last"]),"1.234567890123456789")
        for k in ("bid","ask","volume","spread"):
            self.assertIsNone(tick[k])

    def test_allowlist(self):
        self.assertEqual(net.target(*MX,"meta"),("api.mexc.com","/api/v1/contract/detail/country"))
        for bad in ("https://evil.invalid","/api/v3/account","POST","order","../"):
            with self.assertRaises(ValueError):
                net.target(*BY,bad)
            with self.assertRaises(ValueError):
                net.target(*MX,"book",symbol=bad)
        for params in [dict(headers={"Authorization":"secret"}),dict(signature="x"),
                       dict(cursor="a&key=1"),dict(symbol="BTCUSDT"),dict(proxy="x")]:
            with self.assertRaises((ValueError,TypeError)):
                net.target(*BY,"ticks",**params)
        for ev,args in [("socket.connect",(None,("127.0.0.1",443))),
                        ("socket.getaddrinfo",("api.bybit.com",443)),
                        ("sqlite3.connect",("v2/.state/owner.sqlite3",)),("open",(".env",))]:
            with self.assertRaises(PermissionError):
                net.guard(ev,args)

    def test_comparison(self):
        a = dict(last="100",native_pct="-0.07",source=T)
        b = dict(last="100.1",native_pct="5.36",source=T)
        self.assertIn("divergence",compare(a,b))
        self.assertEqual(quality(dict(a,received=T,missing=[]),T+90000),"stale")


class Storage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = MarketStore(Path(tmp.name))
        self.meta = feeds.instrument(*BY,BTC)
        self.store.catalog(*BY,{"BTCUSDT":self.meta},T)

    def test_failed_refresh_keeps_quote_and_marks_stale(self):
        from signalbridge_v2.market_views import health, read
        tick=feeds.ticker(self.meta,dict(lastPrice="10"),T)
        self.store.ticks(*BY,{"BTCUSDT":tick},T,50)
        self.store.record(*BY,"ticks",T,50)
        self.store.record(*BY,"ticks",T+90000,2,"ConnectionError")
        with self.store.db() as db:
            row=next(read(db,T+90000))
            self.assertEqual((row["last"],row["state"],row["received"]),("10","stale",T))
            feeds_now,_=health(db,T+90000)
            self.assertEqual(feeds_now[0]["state"],"stale")
            self.assertEqual(feeds_now[0]["error"],"ConnectionError")

    def test_candle_retention_and_finality(self):
        self.store.bars(1,"1h",[(T-i*H,1,2,1,2,None,True) for i in range(60)])
        self.store.bars(1,"1h",[(T,1,2,1,1,5,False)])
        self.store.prune(T,12,30)
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM candles").fetchone()[0],30)
            self.assertEqual(tuple(db.execute("SELECT c,v,complete FROM candles WHERE t=?",(T,)).fetchone()),
                             ("2",None,1))

    def test_restart_dedup_retention(self):
        tick = feeds.ticker(self.meta,dict(lastPrice="1",fundingRate="0",openInterest="1",openInterestValue="1.1"),T)
        for _ in range(2):
            self.store.ticks(*BY,{"BTCUSDT":tick},T,5)
            self.store.action(1,"watch","1h",T)
        reopened = MarketStore(self.store.root)
        with reopened.db() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],3)
            for table in ("watchlist","funding","open_interest","latest"):
                self.assertEqual(db.execute("SELECT count(*) FROM "+table).fetchone()[0],1)
        reopened.prune(T+2*H,1,100)
        with reopened.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM funding").fetchone()[0],0)
            self.assertEqual(db.execute("SELECT count(*) FROM watchlist").fetchone()[0],1)

    def test_hourly_endpoints_and_gaps(self):
        rows = [(T-j*H,1,2,1,2 if j==1 else 1,0,j>0) for j in range(26) if j!=4]
        for _ in range(2):
            self.store.bars(1,"1h",rows)
        with self.store.db() as db:
            self.assertEqual(self.store.rolling(db,T)[1],D("100"))
            self.assertEqual(db.execute("SELECT count(*) FROM candles").fetchone()[0],25)
            self.assertEqual(self.store.rolling(db,T+H),{})
            self.assertEqual(db.execute("SELECT sum(complete) FROM candles").fetchone()[0],24)

    def test_cursor_and_bars(self):
        def fetch(op, **args):
            if op=="meta":
                return dict(retCode=0,result=dict(category="linear",list=[BTC],
                          nextPageCursor="" if args else "next"))
            t=args["start"]
            return dict(retCode=0,time=T,result=dict(category="linear",symbol="BTCUSDT",
                        list=[[x,1,2,1,2,0] for x in [t,t,t+1,t+H]]))
        self.assertEqual(len(feeds.catalog(fetch,*BY)),1)
        rows=feeds.history(fetch,self.meta,"1h",T-201*H,T+H,T)
        self.assertEqual(len(rows),4)
        self.assertFalse(rows[-1][-1])
        self.assertTrue(rows[0][-1])

    def test_independent_outage_backoff_and_recovery(self):
        import threading
        bad = Worker("Bybit",self.store,threading.Event())
        good = Worker("MEXC",self.store,threading.Event())
        def fail():
            raise ConnectionError
        for n in range(3):
            bad.due.clear()
            self.assertFalse(bad.execute("perp","ticks",20,fail))
            self.assertIsNone(bad.execute("perp","ticks",20,fail))
        self.assertTrue(good.execute("perp","ticks",20,lambda:None))
        with self.store.db() as db:
            self.assertIn("circuit",db.execute("SELECT error FROM health WHERE venue='Bybit'").fetchone()[0])
        bad.due.clear()
        self.assertTrue(bad.execute("perp","ticks",20,lambda:None))
        self.assertFalse(bad.failures)

    def test_lock_and_rate(self):
        import threading
        with exclusive(self.store.root), self.assertRaises(OSError):
            with exclusive(self.store.root):
                self.fail()
        event=threading.Event()
        worker=Worker("Bybit",self.store,event,lambda *a:None)
        with patch.object(event,"wait",return_value=False) as wait:
            worker.request("perp","ticks")
            worker.request("perp","ticks")
            self.assertGreater(wait.call_args.args[0],.4)

    def test_out_of_order_and_inactive(self):
        for when,value in ((T,"10"),(T-1,"9")):
            tick=feeds.ticker(self.meta,dict(lastPrice=value),when)
            try:
                self.store.ticks(*BY,{"BTCUSDT":tick},T,2)
            except ValueError:
                self.assertLess(when,T)
        with self.store.db() as db:
            self.assertEqual(json.loads(db.execute("SELECT payload FROM latest").fetchone()[0])["last"],"10")
        self.store.catalog(*BY,{"ETHUSDT":dict(self.meta,symbol="ETHUSDT",base="ETH")},T)
        self.assertNotIn("BTCUSDT",self.store.universe(*BY))


class Web(IsolatedInstallation):
    def test_protected_cache_and_idle(self):
        import sqlite3,time
        from contextlib import closing
        store = MarketStore(self.work/".market")
        now = int(time.time()*1000)
        meta = feeds.instrument(*BY,BTC)
        store.catalog(*BY,{"BTCUSDT":meta},now)
        store.ticks(*BY,{"BTCUSDT":feeds.ticker(meta,dict(lastPrice="123.45"),now)},now,2)
        with self.running() as port:
            guest=Browser(port)
            pages=["/markets","/watchlist","/comparison","/quality","/instrument?id=1"]
            for path in pages:
                self.assertEqual(guest.request(path)[0],303)
            form=dict(id="1",action="watch",frame="1h")
            self.assertEqual(guest.request("/market-action",form)[0],401)
            owner=self.setup_owner(port)
            for path in pages:
                self.assertEqual(owner.request(path)[0],200,path)
            self.assertEqual(owner.request("/market-action",dict(form,csrf="bad"))[0],403)
            self.assertEqual(owner.request("/market-action",dict(form,id="../"))[0],422)
            self.assertEqual(owner.request("/market-action",form)[0],303)
            for _ in range(3):
                self.assertEqual(owner.request("/market-action",dict(form,action="history"))[0],303)
            self.assertEqual(len(store.demand(*BY,now)),1)
            with closing(sqlite3.connect(self.database,isolation_level=None)) as db:
                old=int(time.time())-100
                db.execute("UPDATE sessions SET last_seen=?",(old,))
                self.assertIn("123.45",owner.request("/watchlist?poll=1")[1])
                self.assertEqual(db.execute("SELECT last_seen FROM sessions").fetchone()[0],old)
                db.execute("UPDATE sessions SET last_seen=0")
                self.assertEqual(owner.request("/markets?poll=1")[0],401)
        with self.running() as port:
            owner=Browser(port)
            self.assertEqual(owner.login()[0],303)
            self.assertIn("BTC/USDT",owner.request("/watchlist")[1])


class Boundaries(IsolatedInstallation):
    def test_collector_opt_in_and_audit(self):
        import subprocess
        from test_containment import MONITOR
        cli = "runpy.run_module('signalbridge_v2.collector',run_name='__main__',alter_sys=True)"
        result = subprocess.run([sys.executable,"-I","-B","-c",MONITOR+cli],
                                cwd=self.work,env=self.env,capture_output=True)
        self.assertEqual(result.returncode,2)
        self.assertFalse((self.work/".market").exists())
        script = """
import sqlite3,socket
from signalbridge_v2 import collector
sys.addaudithook(collector.public_http.guard)
assert not any('signalbridge_v2.'+name in sys.modules for name in ['app','identity','storage','config'])
for op in [lambda:sqlite3.connect('.state/signalbridge.sqlite3'),
           lambda:open('.state/backups/test'), lambda:sys.audit('socket.bind',None,('127.0.0.1',443))]:
    try: op()
    except PermissionError: continue
    raise AssertionError
"""
        result = subprocess.run([sys.executable,"-I","-B","-c",MONITOR+script],
                                cwd=self.work,env=self.env,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_no_redirect_proxy_or_key(self):
        with patch.dict("os.environ",HTTPS_PROXY="http://proxy.invalid:9000"), \
             patch.object(net.http.client,"HTTPSConnection") as connect:
            client=connect.return_value
            client.getresponse.return_value.status=302
            with self.assertRaises(net.Rejected):
                net.get(*BY,"ticks")
            self.assertEqual(connect.call_args.args[0],"api.bybit.com")
            client.request.assert_called_once_with("GET","/v5/market/tickers?category=linear",
                                                   headers={"Accept":"application/json"})
            client.close.assert_called_once()
        with patch.object(net.socket,"getaddrinfo",return_value=[(2,1,6,"",("127.0.0.1",443))]):
            with self.assertRaises(PermissionError):
                net.connect(("api.bybit.com",443),1,None)
        with self.assertRaises(PermissionError):
            net.connect(("evil.invalid",443),1,None)

    def test_mocked_end_to_end(self):
        import threading
        from signalbridge_v2.market_store import clock
        now=clock()
        edge=now//H*H
        store=MarketStore(self.work/".market")
        calls=[]
        windows=[]
        def transport(venue,kind,op,**kw):
            calls.append(op)
            if op=="bars":
                windows.append((kw["start"],kw["end"]))
            if kind=="spot":
                raise ConnectionError
            data={"meta":[CONTRACT],"ticks":[dict(SAMPLES["perp"],timestamp=now)],
                  "funding":dict(symbol="BTC_USDT",collectCycle=8,nextSettleTime=edge+H),
                  "book":dict(bids=[[1,10]],asks=[[2,20]]),
                  "bars":dict(time=[edge//1000-3600*i for i in (0,1,3)],
                              open=[2]*3,high=[3]*3,low=[1]*3,close=[2]*3,vol=[10]*3)}
            return dict(success=True,code=0,data=data[op])
        worker=Worker("MEXC",store,threading.Event(),transport)
        with patch.object(worker.stop,"wait",return_value=False):
            worker.cycle()
            for action in ("history","watch","history","book"):
                store.action(1,action,"1h",now)
            worker.cycle(once=True)
            worker.cycle(once=True)
        # One 300-bar request spans two disjoint pages, despite repeated actions.
        self.assertEqual(windows,[(edge-299*H,edge-99*H-1),(edge-99*H,edge+H-1)])
        for job in ("book","funding"):
            self.assertEqual(calls.count(job),1)
        with store.db() as db:
            self.assertEqual(D(db.execute("SELECT v FROM candles LIMIT 1").fetchone()[0]),D(".001"))
        with self.running() as port:
            client=self.setup_owner(port)
            status,html,_=client.request("/instrument?id=1")
            self.assertEqual(status,200)
            self.assertIn("1 missing intervals",html)
            self.assertIn("480",html)
            self.assertIn("data-bars=",html)
            self.assertEqual(client.request("/markets?sort=native_pct&venue=MEXC")[0],200)
            self.assertEqual(client.request("/markets?q=%3Cscript%3E")[0],400)
            self.assertEqual(client.request("/backups",{})[0],303)
            backup=next((self.work/".state"/"backups").glob("*.json"))
            self.assertNotIn("BTC_USDT",backup.read_text(encoding="utf8"))

    def test_real_migration_and_wrong_file_refusal(self):
        import sqlite3
        from signalbridge_v2.market_store import APP_ID, MIGRATIONS
        from contextlib import closing
        path=self.work/"markets.sqlite3"
        with closing(sqlite3.connect(path)) as db:
            for statement in MIGRATIONS[0]:
                db.execute(statement)
            db.execute("PRAGMA user_version=1")
            db.execute(f"PRAGMA application_id={APP_ID}")
            db.execute("INSERT INTO instruments(venue,kind,symbol) VALUES('Bybit','perp','BTCUSDT')")
            db.commit()
        root=self.work/".market"
        root.mkdir()
        path.rename(root/path.name)
        store=MarketStore(root)
        with store.db(True) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM instruments").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT count(*) FROM watchlist").fetchone()[0],0)
            db.execute("PRAGMA user_version=999")
        with self.assertRaises(sqlite3.DatabaseError):
            MarketStore(root)
