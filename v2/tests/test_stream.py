import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch,Mock,MagicMock
from test_scanner import T, STEP, MarketStore, quote, seed, Research
from signalbridge_v2 import stream, collector, scanner, telemetry, benchmark, public_http

TOPIC = "kline.5.ETHUSDT"


def event(**changes):
    row = dict(start=T-STEP,end=T-1,interval="5",confirm=True,open="100",
               high="110",low="90",close="103",volume="20",turnover="2040")
    row.update(changes)
    return dict(topic=TOPIC,type="snapshot",ts=T,data=[row])


class Pipe(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = MarketStore(self.root/"market")
        seed(self.store,[quote()],bars=False)
        scanner.request_history(self.store,{1:None},T)
        self.topics = stream.targets(self.store,"perp",T)
        self.stop = threading.Event()

    def test_strict_public_scope(self):
        self.assertEqual(set(self.topics),{TOPIC,"kline.60.ETHUSDT"})
        self.assertFalse(stream.targets(self.store,"spot",T))
        with self.assertRaises(PermissionError):
            public_http.connect(("stream.bybit.com.example.org",443),1,None)

    def test_unconfirmed(self):
        for flag in (False,1,"true",None):
            self.assertIsNone(stream.closed(event(confirm=flag),self.topics,T))
        self.assertIsNone(stream.closed(event(),{},T))

    def test_malformed(self):
        for data in (event(start=T),event(end=T),event(low="105"),event(close="NaN"),
                     event(volume="-1"),event(turnover=None),event(interval="60")):
            with self.assertRaises(ValueError):
                stream.closed(data,self.topics,T)

    def test_old_and_future(self):
        for now in (T-1,T+STEP):
            with self.assertRaises(ValueError):
                stream.closed(event(),self.topics,now)

    def test_hour(self):
        msg = event(start=T-3600000,interval="60")
        msg["topic"]="kline.60.ETHUSDT"
        self.assertEqual(stream.closed(msg,self.topics,T)[1],"1h")

    def test_duplicate_restart_and_conflict(self):
        entry = stream.closed(event(),self.topics,T)
        stream.persist(self.store,entry,T)
        second = MarketStore(self.store.root)
        stream.persist(second,entry,T+900)
        with self.assertRaises(ValueError):
            stream.persist(second,stream.closed(event(close="107"),self.topics,T),T+1000)
        with second.db() as db:
            self.assertEqual(tuple(db.execute("SELECT c,available FROM candles").fetchone()),("103",T))
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0],"ok")
        self.assertIn("Conflicting completed candle",scanner.universe(second,T+1000,scanner.ds.Policy())[1]["invalid"])

    def test_subscriptions(self):
        sock=Mock()
        stream.subscribe(sock,{"stale":1},{str(i):1 for i in range(23)})
        ops = [json.loads(call.args[0]) for call in sock.send.call_args_list]
        self.assertEqual(ops[0]["op"],"unsubscribe")
        self.assertEqual([len(x["args"]) for x in ops],[1,10,10,3])

    def test_socket_recovery(self):
        ws = Mock()
        results = iter([event(confirm=False),event(high="0"),event()])
        def receive(timeout):
            msg = next(results)
            if msg["data"][0]["high"]=="110" and msg["data"][0]["confirm"]:
                self.stop.set()
            return json.dumps(msg)
        ws.recv.side_effect = receive
        with patch.object(stream,"clock",return_value=T):
            stream.session(ws,self.store,"perp",self.stop)
        with self.store.db() as db:
            state = telemetry.health(db,T)["streams"]["perp"]
            self.assertEqual((state["closed"],state["rejected"]),(T,T))
            self.assertEqual(db.execute("SELECT count(*) FROM candles").fetchone()[0],1)

    def test_disconnect_then_reconnect(self):
        from websockets.sync import client
        stop = Mock()
        stop.is_set.return_value=False
        def finish(*args):
            stop.is_set.return_value=True
        with patch.object(stream,"clock",return_value=T),patch.object(
                public_http,"connect",side_effect=[ConnectionError,MagicMock()]),patch.object(
                client,"connect",return_value=MagicMock()) as connect,patch.object(
                stream,"session",side_effect=finish):
            stream.run(self.store,"perp",stop)
        stop.wait.assert_called_once()
        self.assertIsNone(connect.call_args.kwargs["proxy"])
        self.assertEqual(connect.call_args.args[0],"wss://stream.bybit.com/v5/public/linear")

    def test_rate_limit_blocks_next_request(self):
        worker = collector.Worker("Bybit",self.store,self.stop)
        action = Mock(side_effect=public_http.Rejected(429))
        with patch.object(collector.time,"monotonic",return_value=10):
            worker.execute("spot","ticks",20,action)
            worker.execute("perp","ticks",20,action)
        self.assertEqual(action.call_count,1)
        self.assertGreaterEqual(worker.blocked,130)

    def test_dropped_close_rest_repair(self):
        seed(self.store,[quote()])
        with self.store.db(True) as db:
            db.execute("DELETE FROM candles WHERE t=? AND frame='5m'",(T-STEP,))
        worker = collector.Worker("Bybit",self.store,self.stop)
        with patch("signalbridge_v2.market_store.clock",return_value=T),patch.object(collector,"clock",return_value=T),patch.object(
                collector.feeds,"history",return_value=[stream.closed(event(),self.topics,T)[2]]) as fetch:
            self.assertTrue(worker.detail(1,quote(),"5m",True))
            self.assertTrue(worker.detail(1,quote(),"5m",True))
            fetch.assert_called_once()

    def test_failure_and_staleness(self):
        self.store.record("Bybit","perp","stream",T,0)
        with self.store.db() as db:
            self.assertEqual(telemetry.health(db,T+46000)["streams"]["perp"]["status"],"No heartbeat")
        r = scanner.scan(self.store,Research(self.root/"research"),now=T+90000)
        self.assertEqual((r["active"],r["critical"]),(0,0))

    def test_optional_gaps(self):
        report=dict(metrics=dict.fromkeys(telemetry.CORE,0),missing=["funding_gap"],
                    technical=dict(frames={f:dict(state="Ready") for f in ("5m","1h")}))
        self.assertEqual(telemetry.evidence(report),dict(core=[],additional=["funding_gap"]))
        report["metrics"]["return_1h"]=None
        self.assertEqual(telemetry.evidence(report)["core"],["return_1h"])


class Benchmark(unittest.TestCase):
    def test_missing_and_duplicates(self):
        def row(t,lag):
            return dict(completed=t,scanned=2,inactive=1,active_invalid=0,shortlisted=1,
                        ready_5m=1,hourly=1,critical=1,tickers=4,streams={},close_lags={"BTC":lag})
        rows = [row(T+60000,50),row(T+120000,50),row(T+STEP+60000,None)]
        rates = benchmark.report(rows,T,T+2*STEP)["metrics"]
        self.assertEqual(rates["closed_within_60s"]["percent"],50)
        self.assertEqual(rates["feed_minute_coverage"]["percent"],30)

    def test_no_scans_cannot_pass(self):
        out=benchmark.report([],T,T+3600000)
        self.assertTrue(all(not x["met"] for x in out["metrics"].values()))


class LocalTransport(unittest.TestCase):
    def test_loopback_handshake_and_snapshot(self):
        from websockets.sync.client import connect
        from websockets.sync.server import serve
        def reply(socket):
            request = json.loads(socket.recv(timeout=5))
            if request==dict(op="subscribe",args=[TOPIC]):
                socket.send(json.dumps(event()))
        with serve(reply,"127.0.0.1",0) as server:
            thread = threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                port = server.socket.getsockname()[1]
                with connect(f"ws://127.0.0.1:{port}",proxy=None,open_timeout=5) as ws:
                    requested = {TOPIC:(1,quote(),"5m")}
                    stream.subscribe(ws,{},requested)
                    msg = json.loads(ws.recv(timeout=5))
                    self.assertEqual(stream.closed(msg,requested,T)[2][4],103)
            finally:
                server.shutdown()
                thread.join(5)
