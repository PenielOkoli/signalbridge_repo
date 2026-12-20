import sys, unittest
from pathlib import Path
from decimal import Decimal as D
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from signalbridge_v2.asset_class import classify
from signalbridge_v2.discovery import features,STEP
from signalbridge_v2.evidence_pack import review,build
from signalbridge_v2.discovery_views import context


class Classes(unittest.TestCase):
    def test_perps(self):
        for name,group in [('MRNASTOCK','Equity'),('QQQSTOCK','ETF'),('XAU','Commodity'),
                           ('US500','Index'),('EURUSD','FX'),('BTC','Crypto'),('FRAX','Unverified')]:
            self.assertEqual(classify('MEXC','perp',name+'_USDT'),group)
        self.assertEqual(classify('Bybit','perp','NVDAUSDT'),'Equity')

    def test_spot_collision(self):
        self.assertEqual(classify('Bybit','spot','NOWUSDT'),'Unverified')
        self.assertEqual(classify('MEXC','perp','BTCUSDT'),'Unverified')

    def test_filters(self):
        self.assertRaises(ValueError,context,{'asset':'bad'},1)

    def test_mrna_packet(self):
        x=dict(venue='MEXC',symbol='MRNASTOCK_USDT',kind='perp',source=1,received=1,last='238.8')
        p=build(dict(instrument=x,as_of=2,status='Strengthening',metrics=dict(btc_relative='0.21')),
                [],None,None,3,False,30)
        self.assertIn('Equity · outside reviewed crypto list',p['blockers'])
        self.assertIsNone(p['data']['metrics']['btc_relative'])

    def test_199x(self):
        bars={-i*STEP:dict(o=D(1),h=D(2),l=D(1),c=D(1),q=D(10),v=D(199 if i==1 else 1))
              for i in range(1,50)}
        m=features(bars,0)
        self.assertEqual(m['volume_median20'],1)
        self.assertEqual(m['volume_5m'],199)
        self.assertEqual(m['relative_volume'],199)
        self.assertIn('Volume anomaly',str(review(m,{})))

    def test_oi(self):
        m=dict(oi_change='-13.92',sampled_move='0.08')
        self.assertIn('Short covering is unconfirmed',str(review(m,{})))
        m.pop('sampled_move')
        self.assertNotIn('Short covering',str(review(m,{})))

    def test_mexc_bare_equity_names_are_ambiguous(self):
        for base in ('IVV','NVO','NOW','NVDA'):
            self.assertEqual(classify('MEXC','perp',base+'_USDT'),'Unverified')
        self.assertEqual(classify('MEXC','perp','IVVSTOCK_USDT'),'ETF')
        self.assertEqual(classify('Bybit','perp','IVVUSDT'),'ETF')
