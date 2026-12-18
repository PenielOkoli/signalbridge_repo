import sys
import tempfile
import time
import unittest
from datetime import datetime,timezone
from pathlib import Path
from test_containment import Browser,IsolatedInstallation,V2

sys.path.insert(0,str(V2))
from signalbridge_v2 import social as s, social_store as store

T = 1800000000000
HN = "Hacker News"


def post(i,body=None,t=T):
    return dict(objectID=str(i),author="person"+str(i),created_at_i=t//1000,
                comment_text=body or f"<b>Bitcoin</b> bullish test {i}")


class Pulse(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def populate(self,repeat=False):
        for t in range(T-7200000,T+1,600000):
            for name in store.FEEDS:
                rows = []
                if t==T and name==HN:
                    rows = [s.parse(name,post(i,"BTC rally" if repeat else None,T-10000),T)
                            for i in range(6)]
                store.record(self.root,name,t,rows,"OK",0)

    def test_clock_and_privacy(self):
        self.populate()
        self.assertIsNone(store.related("BTCUSDT",T-1,-1,self.root))
        item = store.related("BTC_USDT",T,-1,self.root)
        self.assertTrue(item["rising"] and item["opposed"])
        self.assertEqual(item["tone"],"Positive")
        self.assertFalse(store.related("BTCUSDT",T,1,self.root)["opposed"])
        data = (self.root/"pulse.db").read_bytes()
        for token in (b"person1",b"bullish"):
            self.assertNotIn(token,data)

    def test_repeat_filter(self):
        self.populate(True)
        d = store.related("BTCUSDT",T,-1,self.root)
        self.assertTrue(d["concentrated"])
        self.assertEqual(d["votes"],1)
        self.assertFalse(d["rising"] or d["opposed"])

    def test_gap(self):
        self.populate()
        self.assertFalse(store.context({},T+900001,self.root)["comparable"])
        store.record(self.root,"Mastodon",T,[],"HTTP 401",0)
        self.assertFalse(store.related("BTCUSDT",T,-1,self.root)["opposed"])
        self.assertTrue(store.context({"source":HN},T,self.root)["comparable"])

    def test_partial_and_dedup(self):
        row = post(9,t=int(time.time()*1000)-1000)
        self.assertFalse(s.poll(HN,self.root,lambda *_:dict(hits=[row,{}])))
        self.assertTrue(s.poll(HN,self.root,lambda *_:dict(hits=[row])))
        with store.database(self.root) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM posts").fetchone()[0],1)
        with self.assertRaises(ValueError):
            s.fetch(HN,"/other")

    def test_mastodon(self):
        row = dict(id="9",visibility="public",account=dict(id="10"),content="#Ethereum not bullish staking",
                   created_at=datetime.fromtimestamp(T/1000,timezone.utc).isoformat())
        parsed = s.parse("Mastodon",row,T)
        self.assertIn("$ETH",parsed[-1])
        self.assertIn("Staking",parsed[-1])
        self.assertEqual(parsed[-2],0)
        for field,value in (("visibility","private"),("sensitive",True),("account",dict(bot=True))):
            self.assertIsNone(s.parse("Mastodon",dict(row,**{field:value}),T))

    def test_bad_clock(self):
        with self.assertRaises(ValueError):
            s.parse(HN,post(1),T-1)
        self.assertIsNone(s.parse(HN,post(1),T+7200000))

    def test_retention(self):
        self.populate()
        store.record(self.root,HN,T+8*24*store.HOUR,[],"OK",0)
        self.assertIsNone(store.related("BTCUSDT",T,-1,self.root))


class SocialPage(IsolatedInstallation):
    def test_private_route(self):
        with self.running() as port:
            self.assertEqual(Browser(port).request("/social")[0],303)
            owner = self.setup_owner(port)
            self.assertIn("No sample yet",owner.request("/social")[1])
            now = int(time.time()*1000)
            store.record(self.work/".social",HN,now,[s.parse(HN,post(1,t=now),now)],"OK",0)
            code,html,_ = owner.request("/social?source=Hacker+News&poll=1")
            self.assertEqual(code,200)
            self.assertIn("$BTC",html)
            self.assertEqual(owner.request("/social?source=bad")[0],400)
