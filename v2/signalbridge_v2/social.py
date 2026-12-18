"""Opt-in discussion sampler. No login, content downloads from posts, or scoring changes."""
import argparse
from datetime import datetime
from hashlib import sha256
from html.parser import HTMLParser
import http.client
import json
import re
import signal
import sqlite3
import threading
import time

from .social_store import FEEDS, ROOT, check, record

PATHS = {
    "Mastodon":("/api/v1/timelines/tag/crypto?limit=40","/api/v1/timelines/tag/bitcoin?limit=40"),
    "Hacker News":("/api/v1/search_by_date?query=bitcoin&hitsPerPage=50",
                   "/api/v1/search_by_date?query=ethereum&hitsPerPage=50"),
}
THEMES = {
    "Stablecoins":r"stablecoins?|usdt|usdc|depeg",
    "Decentralized finance":r"defi|uniswap|aave|yield farming",
    "Scaling":r"layer[ -]?2|rollups?|zk proofs?|lightning network",
    "Security":r"exploits?|hacked|phishing|wallet drainers?",
    "Regulation":r"regulation|regulatory|lawsuit|securities commission",
    "ETFs":r"etfs?",
    "Tokenization":r"tokenization|tokenisation|real world assets?|rwa",
    "Meme tokens":r"memecoins?|meme coins?",
    "Staking":r"staking|restaking|validators?",
}
ALIASES = {"BTC":"bitcoin","ETH":"ethereum","SOL":"solana","DOGE":"dogecoin","BNB":"binance coin"}


class Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.bits = []

    def handle_data(self,data):
        self.bits.append(data)


def digest(text):
    return sha256(text.encode()).hexdigest()


def analyze(text):
    text = re.sub(r"https?://\S+"," ",text,flags=re.I)
    tags = set(re.findall(r"(?<!\w)\$([A-Z][A-Z0-9]{1,15})\b",text))
    tags.update(re.findall(r"\b([A-Z0-9]{2,15})[/_-]?USDT\b",text))
    for key,name in ALIASES.items():
        if re.search(r"\b"+name+r"\b",text,re.I) or re.search(r"\b"+key+r"\b",text):
            tags.add(key)
    labels = ["$"+k for k in sorted(tags)] if len(tags)<=5 else []
    labels.extend(name for name,pattern in THEMES.items() if re.search(r"\b(?:"+pattern+r")\b",text,re.I))
    normalized = " ".join(re.findall(r"\w+",text.casefold()))
    words = set(normalized.split())
    positive = words & {"bullish","breakout","rally","surging","gains","optimistic","adoption","recovery"}
    negative = words & {"bearish","crash","dump","losses","plunge","exploit","scam","hacked","collapse"}
    tone = int(bool(positive))-int(bool(negative))
    if words & {"no","never","not","isn","don","wasn","won","without"}:
        tone = 0
    return digest(normalized),tone,json.dumps(labels)


def parse(source,row,now):
    if source=="Mastodon":
        if row.get("visibility")!="public" or row.get("reblog") or row.get("sensitive") or row.get("account",{}).get("bot"):
            return None
        if row.get("language") not in (None,"en"):
            return None
        key,author,body = row["id"],row["account"]["id"],row["content"]
        dt = datetime.fromisoformat(row["created_at"])
        if not dt.tzinfo:
            raise ValueError
        created = int(dt.timestamp()*1000)
    else:
        key,author = row["objectID"],row["author"]
        body = row.get("comment_text") or row.get("title")
        if type(row["created_at_i"])!=int:
            raise ValueError
        created = row["created_at_i"]*1000
    if not (isinstance(key,str) and re.fullmatch("[0-9]{1,30}",key) and
            isinstance(author,str) and 0<len(author)<=120 and isinstance(body,str) and 0<len(body)<=16000):
        raise ValueError
    if created>now or created<0:
        raise ValueError
    if created<=now-7200000:
        return None
    plain = Plain()
    plain.feed(body)
    plain.close()
    text = " ".join(plain.bits)
    if not text.strip():
        return None
    fingerprint,tone,labels = analyze(text)
    return digest(source+":"+key),created,digest(source+":"+author),fingerprint,tone,labels


def fetch(source,path):
    if path not in PATHS[source]:
        raise ValueError
    conn = http.client.HTTPSConnection(FEEDS[source],timeout=12)
    try:
        conn.request("GET",path,headers={"Accept":"application/json","User-Agent":"SignalBridge/5.3"})
        res = conn.getresponse()
        if res.status!=200:
            raise OSError("HTTP",res.status)
        data = res.read(3000001)
        if len(data)>3000000:
            raise ValueError
        return json.loads(data.decode())
    finally:
        conn.close()


def poll(source,root=ROOT,transport=fetch,stop=None):
    rows = []
    skipped = invalid = 0
    state = "OK"
    for path in PATHS[source]:
        if stop is not None and stop.is_set():
            return False
        try:
            data = transport(source,path)
            batch = data if source=="Mastodon" else data["hits"]
            if not isinstance(batch,list) or len(batch)>100:
                raise ValueError
            now = time.time_ns()//1000000
            for row in batch:
                try:
                    item = parse(source,row,now)
                except (ValueError,AttributeError,OverflowError,TypeError,KeyError,AssertionError,OSError):
                    invalid += 1
                    continue
                if item:
                    rows.append(item)
                else:
                    skipped += 1
        except (OSError,http.client.HTTPException,ValueError,TypeError,KeyError,RecursionError) as exc:
            state = f"HTTP {exc.args[1]}" if exc.args[:1]==("HTTP",) and len(exc.args)==2 else type(exc).__name__
            break
    if invalid and state=="OK":
        state = "Partial"
    added = record(root,source,time.time_ns()//1000000,rows,state,skipped+invalid)
    print(source,state,added,"new observations,",skipped,"filtered,",invalid,"invalid",flush=True)
    return state=="OK"


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--public",action="store_true",required=True)
    parser.add_argument("--once",action="store_true")
    args = parser.parse_args()
    from .collector import exclusive
    stop = threading.Event()
    for sig in (signal.SIGINT,signal.SIGTERM):
        signal.signal(sig,lambda *_:stop.set())
    try:
        ROOT.mkdir(mode=0o700,exist_ok=True)
        check(ROOT)
        with exclusive(ROOT):
            while not stop.is_set():
                ok = True
                for source in FEEDS:
                    if stop.is_set():
                        break
                    ok = poll(source,stop=stop) and ok
                if args.once:
                    return 0 if ok else 1
                stop.wait(600)
    except (OSError,sqlite3.Error,ValueError):
        print("Check social storage, clock and collector lock.")
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
