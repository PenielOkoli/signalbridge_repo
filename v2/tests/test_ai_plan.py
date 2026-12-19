import sys
from pathlib import Path
import unittest
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from signalbridge_v2.ai_plan import forecast, USD
from signalbridge_v2.ai_gate import prepare, reserve, settle, route
from signalbridge_v2.dashboard import render


class Forecast(unittest.TestCase):
    def test_default(self):
        p = forecast()
        self.assertEqual((p['requested'],p['projected'],p['blocked']),('9.6246','4.9998',1481))
        self.assertEqual(p['providers']['DeepSeek'],'0.0000')

    def test_funded(self):
        p = forecast([('openai','8'),('deepseek','3')])
        self.assertEqual((p['blocked'],p['projected']),(0,'9.6246'))

    def test_invalid(self):
        for args in [[('budget','16')],[('inputs','0')],[('openai','1')]*2,
                     [('debug','1')],[('outputs','8193')]]:
            with self.assertRaises(ValueError):
                forecast(args)

    def test_repeats(self):
        self.assertEqual(forecast([('duplicates','100')])['skipped'],3870)

    def test_caps(self):
        p = forecast([('inputs','32000'),('outputs','8192'),('budget','1')])
        self.assertTrue(p['over'])
        self.assertLessEqual(float(p['projected']),1)

    def test_render(self):
        html = render('ai','test',1,'',boot='demo',plan=forecast())
        for word in ('Paid AI disabled','GPT-6 Luna','DeepSeek V4 Pro','9.6246','Recalculate'):
            self.assertIn(word,html)


class Gate(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.db.close)
        prepare(self.db)
        self.options = dict(enabled=True,allowances={'OpenAI':5*USD})

    def hold(self, i=0, **kwargs):
        return reserve(self.db, format(i,'064x'),0,3000,700,**(self.options|kwargs))

    def test_disabled(self):
        self.assertEqual(reserve(self.db,'a'*64,0,3000,700)[0],'disabled')

    def test_route(self):
        self.assertIsNone(route(fresh=False,complete=True,stage='screen'))
        self.assertIsNone(route(fresh=True,complete=False,stage='conflict'))
        self.assertEqual(route(fresh=True,complete=True,stage='critic'),2)

    def test_duplicate(self):
        self.assertEqual(self.hold()[0],'reserved')
        self.assertEqual(self.hold()[0],'duplicate')

    def test_unknown(self):
        _, key = self.hold()
        settle(self.db,key,None,200)
        self.assertEqual(self.hold(1,budget=650000)[0],'blocked')
        with self.assertRaises(ValueError):
            settle(self.db,key,0,100)

    def test_reconcile(self):
        _, key = self.hold()
        settle(self.db,key,100000,20)
        self.assertEqual(self.hold(1,budget=750000)[0],'reserved')

    def test_missing_allowance(self):
        self.assertEqual(self.hold(allowances={})[0],'blocked')

    def test_concurrent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'test.sqlite'
            db=sqlite3.connect(path)
            prepare(db)
            db.close()
            def work(i):
                conn=sqlite3.connect(path,isolation_level=None)
                try:
                    return reserve(conn,format(i,'064x'),0,3000,700,budget=650000,**self.options)[0]
                finally:
                    conn.close()
            with ThreadPoolExecutor(4) as pool:
                self.assertEqual(list(pool.map(work,range(8))).count('reserved'),1)
