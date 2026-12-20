import sys, unittest, tempfile, time, json
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from signalbridge_v2 import manual_report as m


class Queue(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        p=patch.multiple(m,INBOX=root,ARCHIVE=root/'archive',PAUSE=root/'pause')
        p.start()
        self.addCleanup(p.stop)
        now=int(time.time()*1000)
        self.form=dict(uid='a'*32,fingerprint='b'*64,consent='once')
        data=dict(scan=dict(event=self.form['uid']),market=dict(source=now))
        self.page=dict(packet=dict(data=data,fingerprint='b'*64,blockers=[]),expires=now+90000)

    def send(self):
        m.submit(self.form,lambda *_: self.page)

    def test_single_slot(self):
        self.send()
        self.assertTrue(m.pending())
        with self.assertRaises(FileExistsError):
            self.send()
        self.assertEqual(json.loads((m.INBOX/'request.json').read_bytes())['digest'],'b'*64)

    def test_consent(self):
        self.form.pop('consent')
        self.assertRaises(ValueError,self.send)

    def test_pause(self):
        m.PAUSE.touch()
        self.assertRaises(ValueError,self.send)

    def test_recheck(self):
        for change in [dict(history=True),dict(expires=1)]:
            with patch.dict(self.page,change):
                self.assertRaises(ValueError,self.send)
        for change in [dict(blockers=['missing']),dict(fingerprint='c'*64)]:
            with patch.dict(self.page['packet'],change):
                self.assertRaises(ValueError,self.send)
        self.assertFalse(m.pending())

    def test_free_probe_never_publishes_request(self):
        m.publish()
        self.assertEqual(list(m.INBOX.iterdir()),[])
        self.send()
        old=(m.INBOX/'request.json').read_bytes()
        m.publish()
        self.assertEqual((m.INBOX/'request.json').read_bytes(),old)

    def test_expiry_reason(self):
        self.page['expires']=1
        self.assertRaisesRegex(m.Declined,'expired',self.send)

    def test_changed_reason(self):
        self.form['fingerprint']='0'*64
        self.assertRaisesRegex(m.Declined,'changed',self.send)

    def test_readonly_probe(self):
        with patch.object(m.os,'link',side_effect=PermissionError):
            self.assertRaises(PermissionError,m.publish)
        self.assertFalse(m.pending())
