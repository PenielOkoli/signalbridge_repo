import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from signalbridge_v2 import evidence_pack as ep
from signalbridge_v2.dashboard import TEMPLATES, local_time

T=1800000000000


class Evidence(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)/'assets'
        self.x=dict(symbol='BTC_USDT',venue='MEXC',kind='perp',last='123',source=T-300,received=T-200)
        self.report=dict(as_of=T,instrument=self.x,status='Newly detected',
            metrics={k:1 for k in ep.CORE},technical=dict(frames={
                k:dict(state='Ready',end=T) for k in ['5m','1h']}))

    def packet(self,**kwargs):
        args=dict(report=self.report,headlines=[],pulse=None,previous=None,now=T,history=False,
                  expires=T+120000,root=self.root)
        return ep.build(**(args|kwargs))

    def test_fresh(self):
        self.assertEqual(self.packet()['blockers'],[])
        self.assertFalse(self.root.exists())

    def test_lifetime(self):
        for kw in [dict(history=True),dict(now=T+75000),dict(expires=T),dict(now=T-1)]:
            self.assertTrue(self.packet(**kw)['blockers'])

    def test_invalid_price(self):
        self.x['last']='NaN'
        self.assertTrue(self.packet()['blockers'])

    def test_missing_metric(self):
        del self.report['metrics']['structure']
        self.assertTrue(self.packet()['blockers'])

    def test_late_window(self):
        self.report['technical']['frames']['5m']['end']+=300000
        self.assertNotIn('5m',self.packet()['data']['technical'])

    def test_outcome_excluded(self):
        before=self.packet()
        self.report['outcomes']={'profit':40}
        self.assertEqual(before,self.packet())

    def test_news(self):
        rows=[dict(title='BTC',seen=T+i,published=T+j) for i,j in [(0,0),(1,0),(0,1)]]
        self.assertEqual(len(self.packet(headlines=rows)['data']['unverified_headlines']),1)

    def test_identity(self):
        self.assertIsNone(self.packet(pulse={'label':'$DOGE'})['data']['discussion'])
        self.assertIsNone(self.packet(previous=self.report)['data']['previous'])

    def test_snapshot(self):
        with ep.fund.connect(self.root,True) as db:
            for at,id in [(T,'bitcoin'),(T+1,'later')]:
                db.execute("INSERT INTO assets(seen,id,symbol,updated) VALUES(?,?,'BTC',?)",(at,id,at))
        self.assertEqual(self.packet()['data']['unverified_coingecko']['id'],'bitcoin')
        with ep.fund.connect(self.root,True) as db:
            db.execute("INSERT INTO assets(seen,id,symbol,updated) VALUES(?,'other','BTC',?)",(T,T))
        self.assertIsNone(self.packet()['data']['unverified_coingecko'])

    def test_view(self):
        packet=self.packet(headlines=[dict(title='<script>BTC</script>',seen=T)])
        page=TEMPLATES.get_template('evidence_pack.html').render(packet=packet,when=lambda t:local_time(t//1000))
        self.assertIn('Core checks passed',page)
        self.assertNotIn('<script>',page)
