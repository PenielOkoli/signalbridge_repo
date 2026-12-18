"""Opt-in public announcements. No credentials, redirects, proxies or article downloads."""
import argparse
from datetime import datetime
import http.client
import json
import re
import signal
import sqlite3
import threading
import time
from urllib.parse import urlsplit

from .collector import exclusive
from .news_store import ROOT, SOURCES, check, save

ROUTES = {"Bybit":("api.bybit.com","/v5/announcements/index?locale=en-US&limit=20"),
          "Coinbase":("status.coinbase.com","/api/v2/incidents.json")}
LIMIT = 2*1024*1024


def fetch(source):
    host,path = ROUTES[source]
    conn = http.client.HTTPSConnection(host,timeout=10)
    try:
        conn.request("GET",path,headers={"Accept":"application/json","User-Agent":"SignalBridge/5.1"})
        response = conn.getresponse()
        if response.status!=200:
            raise OSError("HTTP",response.status)
        data = response.read(LIMIT+1)
        if len(data)>LIMIT:
            raise ValueError
        return json.loads(data.decode("utf-8"))
    finally:
        conn.close()


def classify(title):
    for label,pattern in (("Delisting",r"\bdelist|\bremoval of"),
                          ("Security",r"\b(security|exploit|hack|phishing)"),
                          ("Maintenance",r"\b(maintenance|suspend|suspension|upgrade)"),
                          ("Listing",r"\b(new listing|will list|now live|launch of)"),
                          ("Trading rules",r"\b(margin|leverage|tick size|funding rate|risk limit)")):
        if re.search(pattern,title,re.I):
            return label
    return "Announcement"


def parse(source,row,now):
    by = source=="Bybit"
    title = row["title" if by else "name"]
    if isinstance(title,str):
        title = " ".join(title.split())
    if not isinstance(title,str) or not title or len(title)>400 or not title.isprintable():
        raise ValueError
    if by:
        url = row["url"]
        if not isinstance(url,str) or len(url)>1200 or not url.isprintable() or "\\" in url:
            raise ValueError
        link = urlsplit(url)
        if link.scheme!="https" or link.netloc not in ("announcements.bybit.com","www.bybit.com") or not link.path.strip("/"):
            raise ValueError
        key = url = link._replace(query="",fragment="").geturl()
        stamp = row.get("publishTime") or None
        if isinstance(stamp,str) and stamp.isdecimal():
            stamp = int(stamp)
        kind,state = classify(title),""
    else:
        key = row["id"]
        if not re.fullmatch("[a-z0-9]{5,40}",key):
            raise ValueError
        url = "https://status.coinbase.com/incidents/"+key
        dt = datetime.fromisoformat(row["created_at"])
        if not dt.tzinfo:
            raise ValueError
        stamp = int(dt.timestamp()*1000)
        kind,state = "Incident",row["status"]
        if state not in ("investigating","identified","monitoring","resolved","postmortem"):
            raise ValueError
    if stamp is not None and (type(stamp)!=int or not 1000000000000<=stamp<=now):
        raise ValueError
    return key,(stamp,title,kind,state,url)


def poll(source,root=ROOT,transport=fetch):
    try:
        data = transport(source)
        now = time.time_ns()//1000000
        if source=="Bybit" and data["retCode"]!=0:
            raise ValueError
        rows = data["result"]["list"] if source=="Bybit" else data["incidents"]
        if not isinstance(rows,list) or len(rows)>100 or (source=="Bybit" and not rows):
            raise ValueError
        entries = {}
        skipped = 0
        for row in rows:
            try:
                key,fields = parse(source,row,now)
                entries.setdefault(key,fields)
            except (ValueError,KeyError,TypeError,OverflowError,OSError):
                skipped += 1
        if rows and not entries:
            raise ValueError
    except (OSError,http.client.HTTPException,ValueError,TypeError,KeyError,RecursionError) as exc:
        message = "HTTP "+str(exc.args[1]) if exc.args[:1]==("HTTP",) and len(exc.args)==2 else type(exc).__name__
        save(root,source,time.time_ns()//1000000,{},message,False)
        print(source,message,flush=True)
        return False
    save(root,source,now,entries,f"Skipped {skipped}" if skipped else "OK")
    print(source,len(entries),"accepted,",skipped,"skipped",flush=True)
    return True


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--public",required=True,action="store_true")
    parser.add_argument("--once",action="store_true")
    args = parser.parse_args()
    stop = threading.Event()
    for sig in (signal.SIGINT,signal.SIGTERM):
        signal.signal(sig,lambda *_:stop.set())
    try:
        ROOT.mkdir(mode=0o700,exist_ok=True)
        check(ROOT)
        with exclusive(ROOT):
            while not stop.is_set():
                success = True
                for source in SOURCES:
                    if stop.is_set():
                        break
                    success = poll(source) and success
                if args.once:
                    return 0 if success else 1
                stop.wait(300)
    except (OSError,sqlite3.Error,ValueError):
        print("News unavailable. Check the lock, clock and news storage.")
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
