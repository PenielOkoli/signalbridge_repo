import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from signalbridge_v2.provider_report import load_report
from signalbridge_v2.dashboard import render
from signalbridge_v2.ai_plan import forecast


class Reports(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/'status.json'

    def test_unavailable(self):
        self.assertIsNone(load_report(self.path))
        for content in ['{','{}','null','[]']:
            self.path.write_text(content)
            self.assertIsNone(load_report(self.path))

    def test_stale(self):
        now=int(time.time())
        entry=dict(state='verified',checked=now-3000,latency=45,listed=1,total=1)
        test=dict(started=now,state='settled',inputs=10,outputs=8,usd='0.000005000',
                  outcome='passed',latency=31)
        self.path.write_text(json.dumps(dict(version=1,issued=now,paused=True,
            providers=dict(openai=entry,deepseek=entry),test=test)))
        page=render('ai','token',1,'',boot='test',plan=forecast(),diagnostics=load_report(self.path))
        for expected in ['OpenAI · stale','10 input tokens','0.000005000','paused']:
            self.assertIn(expected,page)
