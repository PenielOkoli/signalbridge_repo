"""Phase 4.4, local synthetic data only."""
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from test_scanner import T, STEP, MarketStore, Research, seed, quote, scan, ds
from signalbridge_v2 import collector, discovery_views as views, scanner


class Reliability(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.market = MarketStore(Path(folder.name)/"market")
        self.repo = Research(Path(folder.name)/"research")
        seed(self.market,[quote()])
        reader = Research.reader
        mock = patch.object(Research,"reader",side_effect=lambda:reader(self.repo.root))
        mock.start()
        self.addCleanup(mock.stop)
        root = patch.object(views,"ROOT",self.market.root)
        root.start()
        self.addCleanup(root.stop)

    def test_active_matches_filtered_rows_between_scans(self):
        scan(self.market,self.repo,ds.Policy(threshold=40),T)
        for age,q,n in [(0,"",1),(75000,"ETH",1),(75001,"",0),(0,"BTC",0)]:
            page = views.context(dict(tab="active",q=q),T+age)
            self.assertEqual(page["summary"]["active"],n)
            self.assertEqual(len(page["rows"]),n)
            self.assertEqual(len(page["hidden"]),int(age>75000))
            self.assertEqual(page["summary"]["scan_active"],1)

    def test_previous_saved_observation_and_no_future(self):
        policy = ds.Policy(threshold=40)
        scan(self.market,self.repo,policy,T)
        scan(self.market,self.repo,policy,T+5000)
        uid = views.context(dict(tab="active"),T+5000)["rows"][0]["uid"]
        page = views.context(dict(uid=uid),T+5000)
        self.assertEqual(page["previous"]["as_of"],T)
        self.assertEqual(len(page["trend"]),2)
        with self.repo.db() as db:
            snap = db.execute("SELECT uid FROM snapshots WHERE cohort='discovery'").fetchone()[0]
        self.assertIsNone(views.context(dict(tab="history",uid=snap),T+5000)["previous"])

    def test_partial_window_repaired_without_rewriting_past(self):
        with self.market.db(True) as db:
            db.execute("DELETE FROM candles WHERE frame='5m' AND t=?",(T-3*STEP,))
        with self.market.db() as db:
            f = scanner.technical_report(db,1,T)["frames"]["5m"]
        self.assertEqual((f["present"],f["missing_close"],f["latest_missing"]),(48,T-2*STEP,False))
        worker = collector.Worker("Bybit",self.market,threading.Event())
        meta = quote()
        with patch.object(collector,"clock",return_value=T+1000),patch.object(
                collector.feeds,"history",return_value=[(T-STEP,100,102,99,100,100,10000,True)]) as fetch:
            self.assertIn("internal gap",worker.detail(1,meta,"5m",True))
            fetch.return_value = [(T-3*STEP,100,102,99,100,100,10000,True)]
            with patch("signalbridge_v2.market_store.clock",return_value=T+1000):
                self.assertIs(worker.detail(1,meta,"5m",True),True)
        with self.market.db() as db:
            for at,count in [(T,48),(T+1000,49)]:
                self.assertEqual(scanner.technical_report(db,1,at)["frames"]["5m"]["present"],count)

    def test_retention_is_bounded_and_respects_invalid(self):
        rows = [ds.screen(quote(i,str(i)),T,ds.Policy()) for i in range(1,201)]
        for x in rows:
            x["rid"] = x["id"]
        before = scanner.shortlist(rows,T,20)
        self.assertEqual(list(before),list(scanner.shortlist(rows,T,20,set(before))))
        target = next(x for x in rows if x["id"] not in before)
        selected = scanner.shortlist(rows,T,20,{target["rid"]})
        self.assertEqual(len(selected),20)
        self.assertIn(target["id"],selected)
        target["invalid"] = True
        self.assertNotIn(target["id"],scanner.shortlist(rows,T,20,{target["rid"]}))
