"""Launch a disposable dashboard with offline worker doubles. No public requests."""
import http.client
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest

from test_containment import V2


class Launcher(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/"V2 test with spaces"
        self.root.mkdir()
        with socket.socket() as probe:
            probe.bind(("127.0.0.1",0))
            self.port=probe.getsockname()[1]
        source=(V2/"launcher.py").read_text(encoding="utf8")
        self.assertIn('"127.0.0.1", 8021',source)
        source=source.replace("8021",str(self.port)).replace("os.startfile(URL)","pass")
        (self.root/"launcher.py").write_text(source,encoding="utf8")
        package=self.root/"signalbridge_v2"
        shutil.copytree(V2/"signalbridge_v2",package,ignore=shutil.ignore_patterns("__pycache__"))
        # Use the real dashboard and its offline guard. Replace public worker entry
        # points only, leaving the dashboard's local modules intact.
        for module in ("collector","news","scanner","fundamentals","social"):
            (package/(module+".py")).write_text("""
import signal,threading,sys
from pathlib import Path
if __name__=="__main__":
    done=threading.Event()
    signal.signal(signal.SIGINT,lambda *_:done.set())
    name=Path(__file__).stem
    Path(name+".started").write_text(" ".join(sys.argv[1:]))
    if Path(name+".fail").exists():
        raise SystemExit(9)
    if done.wait(40):
        Path(name+".stopped").touch()
""",encoding="utf8")

    def start(self):
        p=subprocess.Popen([sys.executable,"-I","-B","-u","launcher.py"],cwd=self.root,
                           stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        def cleanup():
            if p.poll() is None:
                p.kill()
                p.wait()
            p.stdin.close()
            p.stdout.close()
        self.addCleanup(cleanup)
        return p

    def test_start_and_stop(self):
        p=self.start()
        end=time.monotonic()+15
        while len(list(self.root.glob("*.started")))<5 and time.monotonic()<end:
            if p.poll() is not None:
                self.fail(p.stdout.read().decode())
            time.sleep(.1)
        self.assertEqual(len(list(self.root.glob("*.started"))),5)
        self.assertEqual((self.root/"scanner.started").read_text(),"--interval 60 --limit 60")
        for name in ("news","collector","fundamentals","social"):
            self.assertEqual((self.root/(name+".started")).read_text(),"--public")
        client=http.client.HTTPConnection("127.0.0.1",self.port,timeout=3)
        client.request("GET","/health")
        self.assertEqual(json.loads(client.getresponse().read())["status"],"healthy")
        client.close()
        self.assertEqual(self.start().wait(timeout=8),1)
        self.assertIsNone(p.poll())
        p.stdin.write(b"\n")
        p.stdin.flush()
        self.assertEqual(p.wait(timeout=25),0)
        self.assertEqual(len(list(self.root.glob("*.stopped"))),5)
        self.assertNotIn(b"Forcing exit",p.stdout.read())

    def test_worker_failure_rolls_back(self):
        (self.root/"news.fail").touch()
        p=self.start()
        self.assertEqual(p.wait(timeout=35),1)
        self.assertIn(b"News stopped unexpectedly",p.stdout.read())
        self.assertEqual(len(list(self.root.glob("*.stopped"))),4)
