import unittest
from pathlib import Path
import tempfile
import json
from test_scanner import T, ds, MarketStore, Research, seed, quote, scan
from signalbridge_v2.assessment import assess
from signalbridge_v2.research import ACTIVE


class Agreement(unittest.TestCase):
    def setUp(self):
        self.frames = {k: dict(state="Ready", end=T, extended=False, trend="Up",
                              regime=dict(label="Trending up", volatility="Stable",
                                          structure_direction="Up", structure="Higher highs and higher lows"))
                       for k in ("5m","1h")}
        self.report = dict(direction="bullish", risk=20, status=ACTIVE[0],
                           technical=dict(frames=self.frames), as_of=T)

    def result(self, **updates):
        return assess(dict(self.report, **updates), ACTIVE)

    def test_agree(self):
        self.assertEqual(self.result()["state"], "Aligned for research")
        self.assertEqual(len(self.result()["supporting"]),4)

    def test_down(self):
        for f in self.frames.values():
            f.update(trend="Down")
            f["regime"].update(structure_direction="Down",label="Trending down")
        self.assertEqual(self.result(direction="bearish")["state"],"Aligned for research")

    def test_no_direction(self):
        self.assertFalse(self.result(direction="neutral")["supporting"])

    def test_risk(self):
        self.assertEqual(self.result(risk=65)["state"], "Excluded by risk rules")
        self.assertEqual(self.result(status="Rejected")["state"], "Excluded by risk rules")

    def test_cooldown(self):
        self.assertEqual(self.result(status="Watching", priority="Cooldown")["state"],"Monitor only")

    def test_lag(self):
        self.frames["1h"]["end"] -= 3600000
        a=self.result()
        self.assertEqual((a["state"],len(a["supporting"]),a["total"]),("Waiting for evidence",2,4))

    def test_conflict(self):
        self.frames["5m"]["regime"]["structure_direction"]="Down"
        self.assertEqual(self.result()["state"],"Contradictory evidence")

    def test_mixed(self):
        self.frames["5m"]["trend"]="Mixed"
        self.assertEqual(self.result()["state"],"Limited confirmation")

    def test_extension(self):
        self.frames["1h"]["extended"]=True
        self.assertEqual(self.result()["state"],"Extended move")

    def test_chop(self):
        self.frames["5m"]["regime"]["label"]="Choppy"
        self.assertEqual(self.result()["state"],"Limited confirmation")

    def test_frozen(self):
        with tempfile.TemporaryDirectory() as root:
            market=MarketStore(Path(root)/"m")
            repo=Research(Path(root)/"r")
            seed(market,[quote()])
            self.assertEqual(scan(market,repo,ds.Policy(threshold=40),now=T)["active"],1)
            with repo.db() as db:
                body=json.loads(db.execute("SELECT body FROM snapshots WHERE cohort='discovery'").fetchone()[0])
                self.assertEqual(body["assessment"]["state"],"Waiting for evidence")
                self.assertEqual(body["assessment"]["version"],"alignment-4.3")
