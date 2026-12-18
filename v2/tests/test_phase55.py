import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from test_scanner import MarketStore, Research, quote, seed, T, STEP
from signalbridge_v2 import collector, scanner, reliability


class Reliability(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.market = MarketStore(Path(tmp.name)/"market")
        self.repo = Research(Path(tmp.name)/"research")
        seed(self.market,[quote()],bars=False)
        scanner.request_history(self.market,{1:None},T)
        self.worker = collector.Worker("Bybit",self.market,threading.Event())
        for kind in ("spot","perp"):
            for job in ("meta","ticks"):
                self.worker.due[kind,job] = float("inf")

    def run_job(self,answer=True,elapsed=0):
        wall = [T+STEP-1000]
        def fetch(*args):
            wall[0] += elapsed
            return answer
        with patch.object(collector,"clock",side_effect=lambda:wall[0]),patch.object(
                self.worker,"detail",side_effect=fetch),patch.object(collector.time,"monotonic",return_value=100):
            self.assertTrue(self.worker.cycle())
        return self.worker.due["perp","1:5m"]-100

    def test_boundary_crossed(self):
        self.assertEqual(self.run_job(elapsed=4000),0)

    def test_boundary_not_crossed(self):
        self.assertEqual(self.run_job(),3)

    def test_retry_latest(self):
        with patch.object(collector,"clock",return_value=T+2000),patch.object(
                self.worker,"detail",return_value="latest close pending, 1 closed bars missing"),patch.object(
                collector.time,"monotonic",return_value=100):
            self.worker.cycle()
        self.assertEqual(self.worker.due["perp","1:5m"],105)

    def test_circuit(self):
        with patch.object(collector,"clock",return_value=T),patch.object(
                self.worker,"detail",side_effect=TimeoutError),patch.object(
                collector.time,"monotonic",return_value=100):
            self.assertFalse(self.worker.cycle())
        self.assertGreaterEqual(self.worker.due["perp","1:5m"],102)

    def test_startup(self):
        stop = Mock()
        stop.wait.return_value=False
        with patch.object(scanner,"clock",return_value=T):
            scanner.wait_for_quotes(self.market,stop)
        stop.wait.assert_not_called()
        with patch.object(scanner,"clock",return_value=T+80000):
            scanner.wait_for_quotes(self.market,stop)
        self.assertEqual(stop.wait.call_count,12)

    def test_inactive_primary_reason(self):
        rows = [dict(quote(i,str(i),"MEXC","spot"),active=False,invalid=["inactive","missing"])
                for i in range(54)]
        groups = reliability.exclusions(rows,T)
        self.assertEqual(groups[0]["count"],54)
        self.assertIn("Inactive",groups[0]["reason"])
        self.assertEqual(len(groups[0]["examples"]),54)

    def test_stale_report(self):
        result = scanner.scan(self.market,self.repo,now=T+80000)
        self.assertIn("Waiting for fresh",result["phase"])
        self.assertIn("Local quote",result["unavailable_groups"][0]["reason"])

    def test_job_snapshot(self):
        for i,t in enumerate((T-STEP-1,T,T,T+1)):
            self.market.record("Bybit","perp",f"{i}:5m",t,100,"Timeout" if i==1 else None)
        result = scanner.scan(self.market,self.repo,now=T)
        job = result["jobs_5m"][0]
        self.assertEqual((job["total"],job["errors"]),(2,1))
        self.assertIn("latest",result["phase"])

    def test_shortlist_before_hourly(self):
        seed(self.market,[quote(),quote(2,"BTC")],bars=False)
        scanner.request_history(self.market,{1:None,2:None},T,{1})
        with patch.object(collector,"clock",return_value=T),patch.object(
                self.worker,"detail",return_value=True) as task:
            self.worker.cycle()
            self.worker.cycle()
        self.assertEqual([c.args[0::2] for c in task.call_args_list],[(1,"5m"),(2,"5m")])

    def test_mixed_reasons(self):
        a = dict(quote(),invalid=["Stale or misaligned quote"],source=T-80000)
        b = dict(quote(2,"BTC"),invalid=["Invalid last observation"],error="missing ticker")
        groups = reliability.exclusions([a,b],T)
        self.assertEqual([g["count"] for g in groups],[1,1])
        self.assertIn("Exchange timestamp",groups[0]["reason"])
        self.assertIn("Ticker absent",groups[1]["reason"])
