"""Disposable installations and offline responses only."""
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from test_containment import Browser, IsolatedInstallation, V2
sys.path.insert(0,str(V2))
from signalbridge_v2 import fundamentals as f, fundamental_views as views

T = 1800000000000


def sample(t=T,key="bitcoin",amount=40):
    return dict(id=key,name="Sample",symbol="btc",market_cap=100,fully_diluted_valuation=250,
                total_volume=10,circulating_supply=amount,total_supply=90,max_supply=100,
                last_updated=datetime.fromtimestamp(t/1000,timezone.utc).isoformat())


def collect(root,rows,t=T):
    with patch.object(f,"now_ms",return_value=t):
        return f.poll(root,threading.Event(),lambda _:rows)


class Fundamentals(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/"cache"

    def test_ratios_growth_and_duplicate_ticker(self):
        collect(self.root,[sample(),sample(key="other")])
        a = views.context({},T,self.root)
        self.assertEqual(len(a["assets"]),2)
        self.assertIsNone(a["assets"][0]["growth"])
        t=T+7*f.DAY
        collect(self.root,[sample(t,amount=45)],t)
        x = views.context({},t,self.root)["assets"][0]
        self.assertEqual((x["multiple"],x["turnover"],x["growth"]),(Decimal("2.5"),Decimal(".1"),Decimal(".125")))
        self.assertEqual(len(x["flags"]),2)

    def test_missing_values_and_failed_refresh(self):
        collect(self.root,[dict(sample(),max_supply=None,total_volume=None)])
        self.assertFalse(collect(self.root,[dict(sample(),market_cap="NaN")],T+100))
        result=views.context({},T+100,self.root)
        self.assertEqual(result["seen"],T)
        self.assertIsNone(result["assets"][0]["turnover"])
        self.assertFalse(result["run"]["accepted"])
        self.assertFalse(views.context({},T-1,self.root)["assets"])

    def test_transport(self):
        with patch.object(f.http.client,"HTTPSConnection") as connection:
            connection.return_value.getresponse.return_value.status=302
            with self.assertRaises(OSError):
                f.fetch(1)
            connection.assert_called_once_with("api.coingecko.com",timeout=15)
            with self.assertRaises(ValueError):
                f.fetch(5)

    def test_unlocks(self):
        collect(self.root,[sample()])
        due = datetime.fromtimestamp((T+f.DAY)/1000,timezone.utc).isoformat()
        with patch.object(f,"now_ms",return_value=T+1):
            f.schedule(self.root,"bitcoin",due,"1","https://example.org/schedule")
            with self.assertRaises(ValueError):
                f.schedule(self.root,"other",due,"1","https://example.org/schedule")
        self.assertFalse(views.context({},T,self.root)["unlocks"])
        self.assertEqual(len(views.context({},T+2,self.root)["unlocks"]),1)
        self.assertFalse(views.context({},T+f.DAY,self.root)["unlocks"])


class Lifecycle(IsolatedInstallation):
    def test_two_sessions_and_nonrenewing_check(self):
        with self.running() as port:
            a = self.setup_owner(port)
            b = Browser(port)
            self.assertEqual(b.login()[0],303)
            with closing(sqlite3.connect(self.database)) as db:
                db.execute("UPDATE sessions SET last_seen=last_seen-90")
                db.commit()
                before = db.execute("SELECT last_seen FROM sessions ORDER BY id").fetchall()
                self.assertEqual(len(before),2)
                saved=db.execute("SELECT * FROM sessions").fetchall()
                first=json.loads(a.request("/session-check")[1])
                self.assertTrue(first["signed_in"])
                self.assertEqual(db.execute("SELECT last_seen FROM sessions ORDER BY id").fetchall(),before)
        # Windows terminate() can skip graceful shutdown. Model leftover tokens explicitly.
        with closing(sqlite3.connect(self.database)) as db:
            if sys.platform!="win32":
                self.assertEqual(db.execute("SELECT count(*) FROM sessions").fetchone()[0],0)
            db.execute("DELETE FROM sessions")
            db.executemany("INSERT INTO sessions VALUES("+",".join("?" for _ in saved[0])+")",saved)
            db.commit()
        with self.running() as port:
            for browser in (a,b):
                browser.port=port
                self.assertEqual(browser.request("/status")[0],401)
                state=json.loads(browser.request("/session-check")[1])
                self.assertFalse(state["signed_in"])
                self.assertNotEqual(state["boot"],first["boot"])
            self.assertEqual(a.login()[0],303)

    def test_protected_fundamentals(self):
        t=f.now_ms()
        collect(self.work/".fundamentals",[dict(sample(t),name="<b>Sample</b>")],t)
        with self.running() as port:
            self.assertEqual(Browser(port).request("/fundamentals")[0],303)
            a=self.setup_owner(port)
            status,html,headers=a.request("/fundamentals")
            self.assertEqual(status,200)
            self.assertIn("Upcoming unlocks",html)
            self.assertIn("&lt;b&gt;Sample",html)
            self.assertIn("no-store",headers["Cache-Control"])
            self.assertEqual(a.request("/fundamentals?order=bad")[0],400)
