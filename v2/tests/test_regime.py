import unittest
from decimal import Decimal as D
from test_technical import T, STEP, data, steps, analyze
from signalbridge_v2.regime import describe, pivots


class Regimes(unittest.TestCase):
    def example(self, ranges=None, efficiency="0.65", trend="Up", high=15, low=6):
        return describe([10,10,14,10,10,10,high,10,10],
                        [8,8,8,5,8,8,low,8,8],
                        list(map(D,ranges or [1]*30)),list(range(9)),1,D(efficiency),trend)

    def test_two_closed_neighbors(self):
        marks = lambda n: pivots([2,3,8,1,2][:n],list(range(n)),1,True)
        self.assertEqual(marks(4),[])
        self.assertEqual(marks(5)[0]["confirmed_close"],5)

    def test_tied_high(self):
        self.assertEqual(pivots([2,3,8,8,2],list(range(5)),1,True),[])

    def test_structure(self):
        self.assertEqual(self.example()["structure"],"Higher highs and higher lows")
        self.assertTrue(self.example(high=13,low=4)["conflict"])
        self.assertEqual(self.example(high=13)["structure"],"Narrowing range")
        self.assertEqual(self.example(low=4)["structure"],"Widening range")

    def test_volatility(self):
        self.assertEqual(self.example([4]*20+[5]*10)["volatility"],"Expanding")
        self.assertEqual(self.example([5]*20+[4]*10)["volatility"],"Contracting")
        self.assertIsNone(self.example([0]*20+[1]*10)["ratio"])

    def test_efficiency(self):
        self.assertEqual(self.example(efficiency=".25")["label"],"Choppy")
        self.assertEqual(self.example(efficiency=".6",trend="Mixed")["label"],"Transitional")

    def test_analysis(self):
        frames=analyze(data(),T,steps)["frames"]
        self.assertEqual(frames["5m"]["regime"]["label"],"Trending up")
        self.assertEqual(frames["1h"]["regime"]["label"],"Trending down")
        self.assertEqual(analyze(data((0,0)),T,steps)["frames"]["5m"]["regime"]["label"],"Flat closes")

    def test_late_confirmation(self):
        d=data()
        d["5m"][T-3*STEP]["h"]=200
        d["5m"][T-STEP]["available"]=T+1
        self.assertNotIn("regime",analyze(d,T,steps)["frames"]["5m"])
        marks=analyze(d,T+1,steps)["frames"]["5m"]["regime"]["highs"]
        self.assertEqual(marks[-1]["confirmed_close"],T)
