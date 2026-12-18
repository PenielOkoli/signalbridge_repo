"""Bybit public Klines. Only closed candles can enter the shared market cache."""
import json
import random
import threading
import time
from decimal import Decimal

from . import feeds, public_http
from .market_store import clock

HOST = "stream.bybit.com"
PATH = {"spot":"spot","perp":"linear"}


def targets(store,kind,now):
    result = {}
    for ident,meta,mode in store.scanner_jobs("Bybit",now):
        symbol = meta["symbol"]
        if meta["kind"]==kind and public_http.valid_symbol("Bybit",kind,symbol):
            for frame in ("5m","1h"):
                interval = public_http.FRAMES[frame][1]
                result[f"kline.{interval}.{symbol}"] = ident,meta,frame
    return result


def closed(message,topics,now):
    topic = message.get("topic")
    if topic not in topics:
        return None
    ident,meta,frame = topics[topic]
    step,interval = public_http.FRAMES[frame][:2]
    if message.get("type")!="snapshot" or not isinstance(message.get("data"),list):
        raise ValueError
    row, = message["data"]
    if row.get("confirm") is not True:
        return None
    start = row["start"]
    ts = message["ts"]
    if (type(start)!=int or type(ts)!=int or row["interval"]!=interval or
            row["end"]!=start+step-1 or not start+step<=now<start+2*step
            or not start+step-1<=ts<=now+5000):
        raise ValueError
    raw = [start]+[row[k] for k in ("open","high","low","close","volume","turnover")]
    if any(not isinstance(v,str) for v in raw[1:]):
        raise ValueError
    bar = feeds.candles(meta,[raw],step,start,start,now).get(start)
    if not bar or None in bar or not bar[-1]:
        raise ValueError
    return ident,frame,bar


def persist(store,entry,now):
    ident,frame,bar = entry
    store.bars(ident,frame,[bar],now)
    check_saved(store,ident,frame,[bar],now)


def check_saved(store,ident,frame,rows,now):
    # First complete observation wins, including concurrent REST recovery.
    with store.db() as db:
        for bar in rows:
            if not bar[-1]:
                continue
            row = db.execute("""SELECT o,h,l,c,v,turnover FROM candles
                              WHERE id=? AND frame=? AND t=? AND complete""",
                             (ident,frame,bar[0])).fetchone()
            if not row or tuple(feeds.number(v) for v in row)!=bar[1:-1]:
                kind = db.execute("SELECT kind FROM instruments WHERE id=?",(ident,)).fetchone()[0]
                break
        else:
            return
    store.record("Bybit",kind,f"conflict-{ident}-{frame}",now,0,"Conflicting completed candle")
    raise ValueError("Conflicting close")


def subscribe(ws,previous,current):
    for op,keys in (("unsubscribe",previous.keys()-current.keys()),
                    ("subscribe",current.keys()-previous.keys())):
        args = sorted(keys)
        for i in range(0,len(args),10):
            ws.send(json.dumps(dict(op=op,args=args[i:i+10])))


def session(ws,store,kind,stop):
    topics = {}
    refresh = ping = report = 0
    last = time.monotonic()
    confirmed = False
    while not stop.is_set():
        tick = time.monotonic()
        if tick-last>45:
            raise TimeoutError
        if tick>=refresh:
            current = targets(store,kind,clock())
            if not current:
                return
            subscribe(ws,topics,current)
            topics = current
            refresh = tick+10
        if tick>=ping:
            ws.send('{"op":"ping"}')
            ping = tick+18
        if tick>=report:
            store.record("Bybit",kind,"stream",clock(),0,None if confirmed else "Connecting")
            report = tick+10
        try:
            raw = ws.recv(timeout=1)
        except TimeoutError:
            continue
        data = json.loads(raw)
        if not isinstance(data,dict) or data.get("success") is False:
            raise ValueError
        last = time.monotonic()
        if data.get("op")=="subscribe" and data.get("success") is True:
            confirmed = True
        now = clock()
        try:
            entry = closed(data,topics,now)
            if entry:
                persist(store,entry,now)
                confirmed = True
                store.record("Bybit",kind,"stream_close",now,0)
        except (ValueError,KeyError,TypeError,AttributeError,ArithmeticError):
            store.record("Bybit",kind,"stream_reject",now,0,"Invalid or conflicting candle")


def run(store,kind,stop):
    delay = 3
    while not stop.is_set():
        start = time.monotonic()
        try:
            if not targets(store,kind,clock()):
                store.record("Bybit",kind,"stream",clock(),0,"Idle")
                stop.wait(5)
                continue
            from websockets.sync.client import connect
            with public_http.connect((HOST,443),4,None) as sock:
                with connect(f"wss://{HOST}/v5/public/{PATH[kind]}",sock=sock,proxy=None,
                             compression=None,max_size=65536,max_queue=32,
                             open_timeout=6,close_timeout=2) as ws:
                    session(ws,store,kind,stop)
            delay = 3
        except Exception as exc:
            if stop.is_set():
                break
            reason = "REST fallback · "+type(exc).__name__
            print("Bybit",kind,reason,flush=True)
            try:
                store.record("Bybit",kind,"stream",clock(),0,reason)
            except Exception:
                print("Stream health write failed",flush=True)
            if time.monotonic()-start>120:
                delay = 3
            stop.wait(delay+random.uniform(0,2))
            delay = min(120,2*delay)


def threads(store,stop):
    return [threading.Thread(target=run,args=(store,k,stop),daemon=True) for k in PATH]
