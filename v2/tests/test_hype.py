import sys
import unittest
from decimal import Decimal as D
from test_containment import V2
sys.path.insert(0,str(V2))
from signalbridge_v2.hype import assess
from signalbridge_v2.social_store import summarize


def review(metrics=None,complete=True,**kwargs):
    post = dict(count=6,authors=6,repeated=0,shared=1,tone="Positive",rising=False,concentrated=False)
    post.update(kwargs)
    return assess("BTC_USDT",metrics or {},{"$BTC":(post,complete)})


class Hype(unittest.TestCase):
    def test_unknown(self):
        r = assess("BTCUSDT",{}, {})
        self.assertIsNone(r["score"])
        self.assertEqual(r["available"],0)

    def test_maximum_and_no_mutation(self):
        m = dict(relative_volume=D(3),sustained=False,return_1h=D(5),return_5m=D(-2),
                 spread_improvement=D(-50),depth=D(999),price_gap=D(-2))
        before = m.copy()
        r = review(m,tone="Negative",rising=True)
        self.assertEqual(r["score"],100)
        self.assertEqual(m,before)

    def test_partial(self):
        self.assertEqual(review(dict(depth=999))["score"],10)
        self.assertEqual(review(dict(spread_improvement=80))["available"],1)

    def test_quiet(self):
        m = dict(relative_volume=2,sustained=False,return_1h=4,return_5m=-2,
                 spread_improvement=-49,depth=1000,price_gap=D("1.99"))
        self.assertEqual(review(m)["level"],"No flags")

    def test_stale(self):
        self.assertIsNone(review(complete=False,shared=3)["score"])
        self.assertIsNone(review(count=4,rising=True)["score"])

    def test_repeat_authors(self):
        def pulse(authors):
            rows = [dict(labels='["$BTC"]',created=100,author=a,fingerprint="same",tone=1)
                    for a in authors]
            return summarize(rows,100,True)[0]
        for authors,expected in (("aaaaa",10),("aabbc",20)):
            p = pulse(authors)
            self.assertEqual(assess("BTCUSDT",{},{"$BTC":(p,True)})["score"],expected)

    def test_concentrated_tone(self):
        self.assertEqual(review(dict(return_1h=-2),concentrated=True)["score"],10)
        self.assertEqual(review(dict(return_1h=-2))["score"],20)

    def test_isolated_spike(self):
        self.assertEqual(review(dict(relative_volume=3,sustained=True))["score"],10)
        self.assertEqual(review(dict(relative_volume=3,sustained=False))["score"],20)
