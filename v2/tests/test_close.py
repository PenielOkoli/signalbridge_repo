"""Controlled collector and scanner boundary checks without public traffic."""
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from test_scanner import seed, quote, T, STEP, MarketStore, Research, ds
from signalbridge_v2 import scanner, collector, discovery_views


class Boundary(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.market = MarketStore(Path(folder.name)/"market")
        self.repo = Research(Path(folder.name)/"research")
        seed(self.market,[quote()])
        self.policy = ds.Policy(threshold=40)

    def scan(self,t):
        return scanner.scan(self.market,self.repo,self.policy,t)

    def delay(self):
        self.assertEqual(self.scan(T)["active"],1)
        with self.market.db(True) as db:
            db.execute("UPDATE latest SET received=?,payload=json_set(payload,'$.source',?)",(T+STEP,T+STEP))
        result = self.scan(T+STEP)
        self.assertEqual((result["pending"],result["active"],result["latest_missing"]),(1,0,1))

    def test_pending_is_separate_and_recovers(self):
        self.delay()
        reader = Research.reader
        with patch.object(Research,"reader",side_effect=lambda:reader(self.repo.root)):
            page = discovery_views.context(dict(tab="pending"),T+STEP)
            self.assertEqual(len(page["rows"]),1)
            self.assertEqual(page["summary"]["active"],0)
        self.assertEqual(self.scan(T+STEP+5000)["pending"],1)
        self.market.bars(1,"5m",[(T,102,105,100,104,600,62400,True)],T+STEP+9000)
        result = self.scan(T+STEP+10000)
        self.assertEqual((result["pending"],result["recovered"],result["max_recovery_ms"]),(0,1,10000))
        with self.repo.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM snapshots WHERE cohort='discovery'").fetchone()[0],1)

    def test_stale_quote_ends_pending(self):
        self.delay()
        self.assertEqual(self.scan(T+STEP+76000)["pending"],0)
        with self.repo.db() as db:
            self.assertFalse(db.execute("SELECT 1 FROM events WHERE status='Pending close'").fetchone())

    def test_wait_interruptible_and_skipped_when_ready(self):
        self.scan(T)
        stop = Mock()
        stop.is_set.return_value = False
        stop.wait.return_value = True
        with patch.object(scanner,"clock",return_value=T):
            scanner.wait_for_close(self.market,stop,60)
        stop.wait.assert_not_called()
        with patch.object(scanner,"clock",return_value=T+STEP):
            scanner.wait_for_close(self.market,stop,60)
        stop.wait.assert_called_once_with(2)

    def test_contract_exclusions_scoped_to_venue_and_kind(self):
        self.assertIsNone(scanner.excluded_group(quote(base="IVV",kind="spot")))
        self.assertIsNone(scanner.excluded_group(quote(base="IVV",venue="MEXC")))
        seed(self.market,[quote(base="IVV"),quote(base="NVO"),quote(base="NATGAS"),quote()])
        result = self.scan(T)
        self.assertEqual(result["excluded"],dict(ETF=1,Equity=1,Commodity=1))
        self.assertEqual(result["shortlisted"],1)
        self.assertEqual(result["scanned"],4)

    def test_priority_and_book_limit(self):
        picked = {i:None for i in range(2,27)}
        seed(self.market,[quote(i,str(i)) for i in picked],bars=False)
        scanner.request_history(self.market,picked,T,{25})
        jobs = list(self.market.scanner_jobs("Bybit",T))
        self.assertEqual(sum(bool(d) for _,_,d in jobs),20)
        worker = collector.Worker("Bybit",self.market,threading.Event())
        for kind in ("spot","perp"):
            for job in ("meta","ticks"):
                worker.due[kind,job] = float("inf")
        with patch.object(collector,"clock",return_value=T),patch.object(worker,"detail",return_value=True) as run:
            worker.cycle()
            self.assertEqual(run.call_args.args[0::2],(25,"5m"))

    def test_cached_window_avoids_transport(self):
        worker = collector.Worker("Bybit",self.market,threading.Event())
        with patch.object(collector,"clock",return_value=T),patch.object(worker,"request") as fetch:
            self.assertTrue(worker.detail(1,quote(),"5m",True))
            fetch.assert_not_called()
