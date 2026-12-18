"""Public CoinGecko market snapshots, optional owner-sourced vesting schedule."""
import argparse
from contextlib import closing, contextmanager
from datetime import datetime
from decimal import Decimal, InvalidOperation
import http.client
import json
from pathlib import Path
import re
import signal
import sqlite3
import stat
import threading
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]/".fundamentals"
APP = 0x53424632
DAY = 86400000
FIELDS = ("market_cap","fully_diluted_valuation","total_volume","circulating_supply","total_supply","max_supply")
CATEGORIES = {"bitcoin":"Bitcoin","ethereum":"Ethereum","solana":"Solana","cardano":"Cardano",
              "avalanche-2":"Avalanche","chainlink":"Oracles","uniswap":"DEX","aave":"Lending",
              "tether":"Stablecoin","usd-coin":"Stablecoin","arbitrum":"Ethereum L2","optimism":"Ethereum L2"}


def now_ms():
    return time.time_ns()//1000000


def check(root):
    paths = [root]
    for path in paths:
        try:
            info = path.lstat()
        except FileNotFoundError:
            if path==root:
                raise
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info,"st_file_attributes",0)&1024:
            raise PermissionError
        if path==root:
            paths.extend(root.iterdir())
        elif path.name not in ("collector.lock","assets.db","assets.db-journal") or info.st_nlink!=1 or not stat.S_ISREG(info.st_mode):
            raise PermissionError


@contextmanager
def connect(root,write=False):
    path = root/"assets.db"
    if write:
        root.mkdir(mode=0o700,exist_ok=True)
    elif not path.exists():
        yield None
        return
    check(root)
    with closing(sqlite3.connect(path.absolute().as_uri()+("?mode=rwc" if write else "?mode=ro"),
                                 uri=True,timeout=3)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        app = db.execute("PRAGMA application_id").fetchone()[0]
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if write and not app and not version and not db.execute("SELECT 1 FROM sqlite_master").fetchone():
            db.execute("""CREATE TABLE assets(seen INTEGER,id TEXT,symbol TEXT,name TEXT,updated INTEGER,
                       cap TEXT,fdv TEXT,volume TEXT,circ TEXT,supply TEXT,maximum TEXT,PRIMARY KEY(seen,id))""")
            db.execute("CREATE INDEX history ON assets(id,seen)")
            db.execute("CREATE TABLE runs(t INTEGER PRIMARY KEY,accepted INTEGER,skipped INTEGER,message TEXT)")
            db.execute("CREATE TABLE unlocks(id TEXT,due INTEGER,amount TEXT,url TEXT,added INTEGER,PRIMARY KEY(id,due))")
            db.execute(f"PRAGMA application_id={APP}")
            db.execute("PRAGMA user_version=1")
        elif (app,version)!=(APP,1):
            raise ValueError
        yield db


def number(v):
    if isinstance(v,bool) or len(str(v))>64:
        raise ValueError
    try:
        d = Decimal(str(v))
    except InvalidOperation:
        raise ValueError from None
    if not d.is_finite() or d<0 or abs(d.as_tuple().exponent)>40 or d>Decimal("1e40"):
        raise ValueError
    return d


def stamp(s):
    dt = datetime.fromisoformat(s)
    if not dt.tzinfo:
        raise ValueError
    return int(dt.timestamp()*1000)


def identifier(s):
    if not isinstance(s,str) or not re.fullmatch("[a-z0-9][a-z0-9._-]{0,99}",s):
        raise ValueError
    return s


def normalize(row,now):
    key = identifier(row["id"])
    name,symbol = row["name"],row["symbol"]
    if not all(isinstance(x,str) and x.strip() and x.isprintable() and len(x)<=100 for x in (name,symbol)):
        raise ValueError
    updated = stamp(row["last_updated"])
    if not now-DAY<=updated<=now:
        raise ValueError
    values = [number(row[k]) if row.get(k) is not None else None for k in FIELDS]
    if not values[0]:
        raise ValueError
    return (key,symbol.upper(),name,updated,*(str(v) if v is not None else None for v in values))


def fetch(page):
    if page not in (1,2,3,4):
        raise ValueError
    conn = http.client.HTTPSConnection("api.coingecko.com",timeout=15)
    try:
        conn.request("GET","/api/v3/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=250"
                     f"&page={page}&sparkline=false",headers={"Accept":"application/json","User-Agent":"SignalBridge/5.2"})
        res = conn.getresponse()
        if res.status!=200:
            raise OSError("HTTP",res.status)
        data = res.read(4000001)
        if len(data)>4000000:
            raise ValueError
        return json.loads(data.decode(),parse_float=Decimal)
    finally:
        conn.close()


def poll(root,stop,transport=fetch):
    assets = {}
    skipped = 0
    message = "OK"
    for page in range(1,5):
        if stop.is_set() or (page>1 and stop.wait(6)):
            return False
        try:
            rows = transport(page)
            if not isinstance(rows,list) or not 1<=len(rows)<=250:
                raise ValueError
            now = now_ms()
            for row in rows:
                try:
                    item = normalize(row,now)
                    if item[0] in assets:
                        skipped += 1
                    else:
                        assets[item[0]] = item
                except (ValueError,KeyError,TypeError,OverflowError,OSError):
                    skipped += 1
            if len(rows)<250:
                break
        except (OSError,http.client.HTTPException,ValueError,RecursionError) as exc:
            message = f"HTTP {exc.args[1]}" if exc.args[:1]==("HTTP",) and len(exc.args)==2 else type(exc).__name__
            break
    if message=="OK" and not assets:
        message="No valid assets"
    now = now_ms()
    with connect(root,True) as db:
        if (db.execute("SELECT max(t) FROM runs").fetchone()[0] or 0)>=now:
            raise ValueError
        # A failed page cannot replace a complete collection with a truncated one.
        saved = len(assets) if message=="OK" else 0
        if saved:
            db.executemany("INSERT INTO assets VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                           [(now,*item) for item in assets.values()])
        db.execute("INSERT INTO runs VALUES(?,?,?,?)",(now,saved,skipped,message))
        db.execute("DELETE FROM assets WHERE seen<?",(now-30*DAY,))
        db.execute("DELETE FROM runs WHERE t<?",(now-30*DAY,))
    print("CoinGecko",saved,"saved,",skipped,"skipped,",message,flush=True)
    return bool(saved)


def schedule(root,key,due,amount,url):
    key = identifier(key)
    due,amount,now = stamp(due),number(amount),now_ms()
    link = urlsplit(url)
    if (not amount or due<=now or due>now+3650*DAY or not url.isprintable() or len(url)>500
            or link.scheme!="https" or not link.hostname or link.username is not None or "\\" in url):
        raise ValueError
    with connect(root,True) as db:
        if not db.execute("SELECT 1 FROM assets WHERE id=?",(key,)).fetchone():
            raise ValueError
        db.execute("INSERT OR REPLACE INTO unlocks VALUES(?,?,?,?,?)",(key,due,str(amount),url,now))


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--public",action="store_true")
    group.add_argument("--unlock",nargs=4,metavar=("ID","ISO_TIME","UNITS","SOURCE_URL"))
    parser.add_argument("--once",action="store_true")
    args = parser.parse_args()
    try:
        if args.unlock:
            schedule(ROOT,*args.unlock)
            print("Local unlock saved.")
            return 0
        from .collector import exclusive
        stop = threading.Event()
        for sig in (signal.SIGINT,signal.SIGTERM):
            signal.signal(sig,lambda *_:stop.set())
        ROOT.mkdir(mode=0o700,exist_ok=True)
        check(ROOT)
        with exclusive(ROOT):
            while not stop.is_set():
                ok = poll(ROOT,stop)
                if args.once:
                    return 0 if ok else 1
                stop.wait(3600)
    except (ValueError,OSError,sqlite3.Error,OverflowError):
        print("Check asset ID, time, lock and fundamentals storage.")
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
