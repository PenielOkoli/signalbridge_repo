"""Offline fixtures only. No live feeds or real owner state."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from test_containment import Browser, IsolatedInstallation, V2
import sys
sys.path.insert(0,str(V2))
from signalbridge_v2 import news, news_store as store

T = 1797591600000
ROW = dict(title="New listing (BAN)",url="https://announcements.bybit.com/en-US/article/abc/?tracking=1",publishTime=T-100)
INC = dict(name="Delayed transfers",id="abc123",created_at="2026-12-17T12:00:00Z",status="investigating")


class News(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)/"news"

    def test_explicit_opt_in(self):
        with patch.object(news,"fetch") as get,patch("sys.argv",["news","--once"]),patch("sys.stderr"):
            with self.assertRaises(SystemExit):
                news.main()
            get.assert_not_called()
        self.assertFalse(store.context({},T,self.root)["events"])
        self.assertFalse(self.root.exists())

    def test_fixed_transport_no_redirect_and_size(self):
        with patch.object(news.http.client,"HTTPSConnection") as conn:
            response = conn.return_value.getresponse.return_value
            response.status = 302
            with self.assertRaises(OSError):
                news.fetch("Bybit")
            conn.assert_called_once_with("api.bybit.com",timeout=10)
            response.status = 200
            response.read.return_value = b"x"*(news.LIMIT+1)
            with self.assertRaises(ValueError):
                news.fetch("Coinbase")
            with self.assertRaises(KeyError):
                news.fetch("https://localhost")
            self.assertEqual(conn.call_count,2)

    def test_validation(self):
        for change in [dict(url="https://announcements.bybit.com@evil.test/abc"),
                       dict(title=""),dict(publishTime=T+1),dict(url="http://www.bybit.com/abc")]:
            with self.assertRaises(ValueError):
                news.parse("Bybit",dict(ROW,**change),T)
        self.assertEqual(news.classify("Delisting of ABCUSDT"),"Delisting")
        self.assertIsNone(news.parse("Bybit",dict(ROW,publishTime=None,dateTimestamp=T),T)[1][0])
        with self.assertRaises(ValueError):
            store.context({"source":"wrong"},T,self.root)

    def test_revisions_exact_cutoff_and_dedup(self):
        for dt,title in [(0,"New listing (BAN)"),(1,"New listing (BAN)"),(2,"Correction (ETH)")]:
            store.save(self.root,"Bybit",T+dt,dict([news.parse("Bybit",dict(ROW,title=title),T+dt)]))
        self.assertFalse(store.related("BANUSDT",T-1,self.root))
        self.assertEqual(store.related("BAN_USDT",T+1,self.root)[0]["seen"],T)
        self.assertFalse(store.related("BANUSDT",T+2,self.root))
        self.assertFalse(store.related("ANUSDT",T,self.root))
        self.assertEqual(len(store.related("ETHUSDT",T+2,self.root)),1)
        self.assertFalse(store.context(dict(q="BAN"),T+2,self.root)["events"])
        with store.database(self.root) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM items").fetchone()[0],2)

    def test_isolated_failure_and_partial_recovery(self):
        with patch.object(news.time,"time_ns",return_value=T*1000000):
            self.assertTrue(news.poll("Bybit",self.root,lambda _:dict(retCode=0,result=dict(list=[ROW,{}]))))
            self.assertTrue(news.poll("Coinbase",self.root,lambda _:dict(incidents=[INC])))
        with patch.object(news.time,"time_ns",return_value=(T+1000)*1000000):
            self.assertFalse(news.poll("Coinbase",self.root,lambda _:{}))
        page = store.context({},T+1000,self.root)
        self.assertEqual(len(page["events"]),2)
        self.assertEqual(page["health"]["Coinbase"]["success"],T)
        self.assertEqual(page["health"]["Bybit"]["message"],"Skipped 1")
        store.save(self.root,"Coinbase",T+2000,dict([news.parse("Coinbase",dict(INC,status="resolved"),T)]))
        self.assertEqual(store.context(dict(kind="Incident"),T+2000,self.root)["events"][0]["state"],"resolved")

    def test_retention_and_clock(self):
        store.save(self.root,"Bybit",T,dict([news.parse("Bybit",ROW,T)]))
        with self.assertRaises(ValueError):
            store.save(self.root,"Bybit",T-1,{})
        store.save(self.root,"Bybit",T+31*store.DAY,{})
        with store.database(self.root) as db:
            self.assertFalse(db.execute("SELECT 1 FROM items").fetchone())


class NewsPage(IsolatedInstallation):
    def test_owner_only_and_escaped(self):
        now = news.time.time_ns()//1000000
        root = self.work/".news"
        entry = news.parse("Bybit",dict(ROW,title="<script>BAD</script>",publishTime=now-100),now)
        store.save(root,"Bybit",now,dict([entry]))
        original = (root/"news.db").read_bytes()
        with self.running() as port:
            self.assertEqual(Browser(port).request("/news")[0],303)
            owner = self.setup_owner(port)
            code,page,_ = owner.request("/news?poll=1")
            self.assertEqual(code,200)
            self.assertIn("&lt;script&gt;BAD",page)
            self.assertNotIn("tracking=1",page)
            self.assertEqual(owner.request("/news?kind=Other")[0],400)
        self.assertEqual(original,(root/"news.db").read_bytes())
