import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
from test_scanner import quote, T, MarketStore, Research, seed, scan, ds
from signalbridge_v2 import listing_support as ls, discovery_views as views
from signalbridge_v2.asset_class import category,supported
from signalbridge_v2.scanner import shortlist


class Listings(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.rows=[quote(i,'XYZ',v,k) for i,(v,k) in enumerate(
            [('MEXC','perp'),('MEXC','spot'),('Bybit','spot')],1)]
        for x in self.rows:
            x['invalid']=[]
        self.asset('xyz')

    def asset(self,key):
        with ls.fundamentals.connect(self.root,True) as db:
            db.execute("INSERT INTO assets(seen,id,symbol,updated) VALUES(?,?,?,?)",(T,key,'XYZ',T))

    def test_examples(self):
        self.assertEqual(category(quote(base='IOTX',venue='MEXC')),'Crypto')
        self.assertEqual(category(quote(base='VERONA',kind='spot')),'Crypto')
        self.assertEqual(category(quote(base='VERONA')),'Unverified')
        self.assertEqual(category(quote(base='MRNASTOCK',venue='MEXC')),'Equity')

    def test_cross_match(self):
        ls.tag(self.rows,T,self.root)
        self.assertTrue(all(x['classification']=='Crypto' for x in self.rows))
        self.assertEqual(supported(self.rows[0],T+75001),'Unverified')

    def test_divergence(self):
        self.rows[-1]['last']='110'
        ls.tag(self.rows,T,self.root)
        self.assertEqual(self.rows[0]['classification'],'Unverified')

    def test_duplicate(self):
        self.asset('second')
        ls.tag(self.rows,T,self.root)
        self.assertEqual(self.rows[0]['classification'],'Unverified')

    def test_reserved(self):
        rows=[]
        for i in range(100):
            x=quote(i+1,'ABC')
            x.update(invalid=[],limits=[],recent=False,emerging=False,rate=None,
                     classification='Crypto' if i>=60 else 'Unverified')
            rows.append(x)
        picked=shortlist(rows,T,60)
        self.assertGreaterEqual(sum(x['classification']=='Crypto' for x in picked.values()),30)

    def test_day(self):
        market=MarketStore(self.root/'market')
        repo=Research(self.root/'research')
        seed(market,[quote()])
        scan(market,repo,ds.Policy(threshold=40),T)
        with repo.db() as db:
            db.execute("""INSERT INTO snapshots(uid,event,id,t,price,cohort,body) SELECT ?,event,id,t+1,price,cohort,body FROM snapshots WHERE cohort='discovery' LIMIT 1""",("b"*32,))
        reader=Research.reader
        with patch.object(Research,'reader',lambda: reader(repo.root)):
            page=views.context({'tab':'day'},T+1)
            self.assertEqual(page['daily'][0],1)
            self.assertEqual(len(page['rows']),1)
            self.assertEqual(views.context({'tab':'day'},T+86400002)['rows'],[])
