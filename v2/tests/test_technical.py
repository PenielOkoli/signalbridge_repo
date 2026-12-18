import unittest
import json
import tempfile
from pathlib import Path
from test_scanner import T, STEP, HOUR, MarketStore, Research, scan, quote, seed
from signalbridge_v2.technical import analyze

steps = {"5m":STEP,"1h":HOUR}

def data(slopes=(1,-1)):
    result = {}
    for (label,step),slope in zip(steps.items(),slopes):
        rows = {}
        for n in range(49):
            t = T + (n-49)*step
            price = 100+n*slope
            rows[t] = dict(o=price,c=price,h=price+1,l=price-1,available=t+step,complete=True)
        result[label] = rows
    return result


class Technical(unittest.TestCase):
    def test_linear(self):
        a=analyze(data(),T,steps)
        self.assertEqual(a["summary"],"Conflicting trends")
        f=a["frames"]["5m"]
        self.assertEqual([float(f[k]) for k in ("ema9","ema21","rsi","atr","distance","efficiency")],
                         [144,138,100,2,5,1])
        self.assertTrue(f["extended"])
        self.assertEqual(float(a["frames"]["1h"]["rsi"]),0)

    def test_flat(self):
        a=data((0,0))
        for row in a["5m"].values():
            row.update(h=100,l=100)
        f=analyze(a,T,steps)["frames"]["5m"]
        self.assertEqual(f["trend"],"Mixed")
        for k in ("rsi","distance","efficiency"):
            self.assertIsNone(f[k])

    def test_gap(self):
        a=data()
        del a["1h"][T-7*HOUR]
        self.assertEqual(analyze(a,T,steps)["summary"],"Waiting for both timeframes")

    def test_invalid(self):
        a=data()
        a["5m"][T-STEP]["h"]="NaN"
        self.assertEqual(analyze(a,T,steps)["frames"]["5m"]["state"],"Invalid candle")

    def test_time(self):
        a=data()
        expected=analyze(a,T,steps)
        a["5m"][T]=dict(c=99999)
        self.assertEqual(analyze(a,T,steps),expected)
        a["5m"][T-STEP]["available"]=T+1
        self.assertNotEqual(analyze(a,T,steps)["frames"]["5m"]["state"],"Ready")
        self.assertEqual(analyze(a,T+1,steps)["frames"]["5m"]["state"],"Ready")
        a["5m"][T-STEP]["complete"]=False
        self.assertNotEqual(analyze(a,T+1,steps)["frames"]["5m"]["state"],"Ready")

    def test_snapshot(self):
        with tempfile.TemporaryDirectory() as root:
            market=MarketStore(Path(root)/"market")
            repo=Research(Path(root)/"research")
            seed(market,[quote()])
            scan(market,repo,now=T)
            with repo.db() as db:
                body=json.loads(db.execute("SELECT body FROM snapshots WHERE cohort='screen'").fetchone()[0])
                self.assertEqual(body["technical"]["frames"]["5m"]["state"],"Ready")
