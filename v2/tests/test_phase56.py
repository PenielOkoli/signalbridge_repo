import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from test_scanner import MarketStore, Research, quote, seed, T, STEP, ds
from signalbridge_v2 import readiness as rd, scanner, collector


class Readiness(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.market = MarketStore(Path(tmp.name)/"market")
        self.repo = Research(Path(tmp.name)/"research")

    def test_pool_and_ranking(self):
        rows = [ds.screen(quote(i,"TOKEN"+str(i)),T,ds.Policy()) for i in range(1,101)]
        candidates = []
        picked = scanner.shortlist(rows,T,60,background=candidates)
        self.assertEqual(list(picked),list(scanner.shortlist(rows,T,60)))
        seen = {rd.name(x):T for x in candidates}
        held,ahead = rd.reserve(candidates,picked,seen,T)
        self.assertEqual((len(held),len(ahead)),(12,12))
        self.assertFalse(set(held)&set(ahead))
        self.assertFalse(set(picked)&(held.keys()|ahead.keys()))

    def test_expiry_and_filtering(self):
        rows = [ds.screen(quote(i,str(i)),T,ds.Policy()) for i in range(1,5)]
        rows[1]["invalid"] = ["stale"]
        rows[2]["limits"] = ["low"]
        rows[3]["active"] = False
        seen = {rd.name(x):T for x in rows}
        held,ahead = rd.reserve(rows,{},seen,T+590000)
        self.assertEqual(held,{1:T+600000})
        self.assertFalse(ahead)
        self.assertFalse(rd.reserve(rows,{},seen,T+600000)[0])

    def test_rotation(self):
        rows = {i:quote(i,str(i)) for i in (1,2,3)}
        frames = {i:dict(frames={"5m":dict(latest_missing=i!=2)}) for i in rows}
        previous = {rd.name(rows[1]),"Bybit perp OLDUSDT"}
        r = rd.rotation(rows,frames,previous)["rotation"]
        self.assertEqual((len(r["added"]),len(r["removed"]),r["kept"]),(2,1,1))
        self.assertEqual((r["missing_new"],r["missing_kept"]),(1,1))

    def test_skip_background_wait(self):
        seed(self.market,[quote()],bars=False)
        scanner.request_history(self.market,{},T,background={1:T+60000})
        stop = Mock()
        stop.is_set.return_value = False
        with patch.object(scanner,"clock",return_value=T):
            scanner.wait_for_close(self.market,stop,60)
        stop.wait.assert_not_called()

    def test_priority(self):
        seed(self.market,[quote(),quote(2,"BBB")],bars=False)
        scanner.request_history(self.market,{2:None},T,background={1:T+60000})
        worker = collector.Worker("Bybit",self.market,threading.Event())
        for kind in ("perp","spot"):
            for job in ("meta","ticks"):
                worker.due[kind,job] = float("inf")
        with patch.object(collector,"clock",return_value=T),patch.object(worker,"detail",return_value=True) as task:
            worker.cycle(True)
        jobs = [(c.args[0],c.args[2]) for c in task.call_args_list]
        self.assertEqual(jobs[-2:],[(1,"5m"),(1,"1h")])
        self.assertEqual(jobs[0],(2,"5m"))

    def test_active_coverage(self):
        seed(self.market,[quote(),quote(2,"BBB")],bars=False)
        with self.market.db(True) as db:
            db.execute("UPDATE instruments SET active=0 WHERE id=2")
        r = scanner.scan(self.market,self.repo,now=T)
        self.assertEqual((r["inactive"],r["active_invalid"]),(1,0))
        self.assertEqual(r["coverage"]["Bybit perp"],[1,1])
        self.assertIsNone(r["rotation"])
        with self.repo.db() as db:
            stats = rd.rolling(db,T)[0]
            self.assertEqual(stats["quotes"],100)
            self.assertIsNone(stats["fast"])

    def test_no_future_or_legacy(self):
        seed(self.market,[quote()])
        scanner.scan(self.market,self.repo,now=T)
        with self.repo.db() as db:
            db.execute("INSERT INTO runs VALUES(?,?)",(T-1000,"{}"))
            self.assertEqual(rd.rolling(db,T-1),[])
            self.assertEqual(rd.rolling(db,T)[0]["fast"],100)
            self.assertEqual(len(rd.rolling(db,T+16*60000)),1)
            self.assertEqual(rd.rolling(db,T+3600000),[])
            self.assertIsNone(rd.recent(db,T+240000,60)[0])

    def test_scan_handoff(self):
        seed(self.market,[quote(i,"TOKEN"+str(i)) for i in range(1,16)],bars=False)
        policy = ds.Policy(limit=10)
        first = scanner.scan(self.market,self.repo,policy,T)
        self.assertEqual(first["preload"],5)
        with self.market.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM scanner_demand WHERE depth=4").fetchone()[0],5)
        r = scanner.scan(self.market,self.repo,policy,T+60000)
        self.assertEqual(r["rotation"]["kept"],10)
        self.assertEqual(r["rotation"]["missing_kept"],10)
