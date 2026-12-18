"""Local public discussion observations. No raw text or account handles are persisted."""
from contextlib import closing, contextmanager
from collections import defaultdict
from pathlib import Path
import json
import re
import sqlite3
import stat

ROOT = Path(__file__).resolve().parents[1]/".social"
APP = 0x53425353
HOUR = 3600000
FEEDS = {"Mastodon":"mastodon.social", "Hacker News":"hn.algolia.com"}


def check(root):
    info = root.lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info,"st_file_attributes",0)&1024:
        raise PermissionError
    for p in root.iterdir():
        try:
            info = p.lstat()
        except FileNotFoundError:
            continue
        if (p.name not in ("collector.lock","pulse.db","pulse.db-journal") or
                not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or getattr(info,"st_file_attributes",0)&1024):
            raise PermissionError


@contextmanager
def database(root,write=False):
    path = root/"pulse.db"
    if write:
        root.mkdir(mode=0o700,exist_ok=True)
    elif not path.exists():
        yield None
        return
    check(root)
    uri = path.absolute().as_uri()+("?mode=rwc" if write else "?mode=ro")
    with closing(sqlite3.connect(uri,uri=True,timeout=2)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        marker = db.execute("PRAGMA application_id").fetchone()[0]
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if write and not marker and not version and not db.execute("SELECT 1 FROM sqlite_master").fetchone():
            db.execute("""CREATE TABLE posts(source TEXT,key TEXT,created INTEGER,seen INTEGER,
                author TEXT,fingerprint TEXT,tone INTEGER,labels TEXT,PRIMARY KEY(source,key))""")
            db.execute("CREATE INDEX published ON posts(created)")
            db.execute("""CREATE TABLE checks(source TEXT,t INTEGER,state TEXT,added INTEGER,
                         skipped INTEGER,PRIMARY KEY(source,t))""")
            db.execute(f"PRAGMA application_id={APP}")
            db.execute("PRAGMA user_version=1")
        elif (marker,version)!=(APP,1):
            raise ValueError
        yield db


def record(root,source,now,rows,state,skipped):
    with database(root,True) as db:
        if (db.execute("SELECT max(t) FROM checks").fetchone()[0] or 0)>now:
            raise ValueError
        for table,col in (("posts","seen"),("checks","t")):
            db.execute(f"DELETE FROM {table} WHERE {col}<?",(now-7*24*HOUR,))
        before = db.total_changes
        db.executemany("INSERT OR IGNORE INTO posts VALUES(?,?,?,?,?,?,?,?)",
                       [(source,key,created,now,*fields) for key,created,*fields in rows])
        added = db.total_changes-before
        db.execute("INSERT OR REPLACE INTO checks VALUES(?,?,?,?,?)",(source,now,state,added,skipped))
        return added


def summarize(rows,now,comparable):
    groups = defaultdict(list)
    for r in rows:
        for label in json.loads(r["labels"]):
            groups[label].append(r)
    result = []
    for label,items in groups.items():
        recent = [r for r in items if r["created"]>now-HOUR]
        previous = len(items)-len(recent)
        if not recent:
            continue
        authors = set()
        texts = set()
        shared = defaultdict(set)
        votes = []
        # First unique contribution per source account and normalized text.
        for r in recent:
            if r["author"] not in authors and r["fingerprint"] not in texts:
                votes.append(r["tone"])
            authors.add(r["author"])
            texts.add(r["fingerprint"])
            shared[r["fingerprint"]].add(r["author"])
        pos,neg = votes.count(1),votes.count(-1)
        tone = "Limited"
        if len(votes)>=5 and pos+neg>=3:
            tone = "Positive" if pos>=2*neg else "Negative" if neg>=2*pos else "Mixed"
        repeated = len(recent)-len(texts)
        concentrated = len(recent)>=5 and (repeated*3>=len(recent) or len(authors)*2<=len(recent))
        rising = (comparable and not concentrated and len(votes)>=5 and
                  len(recent)>=max(5,previous*2) and len(recent)-previous>=4)
        result.append(dict(label=label,count=len(recent),prior=previous if comparable else None,
                           authors=len(authors),repeated=repeated,shared=max(map(len,shared.values())),positive=pos,negative=neg,
                           votes=len(votes),tone=tone,rising=rising,concentrated=concentrated))
    return sorted(result,key=lambda x:(not x["rising"],-x["count"],x["label"]))


def context(params,now,root=ROOT):
    source = params.get("source","")
    if source not in ("",*FEEDS):
        raise ValueError
    result = dict(source=source,feeds=FEEDS,health={},discussion=[],comparable=False,
                  unavailable=False,now=now,cutoff=now-HOUR)
    selected = [source] if source else list(FEEDS)
    try:
        with database(root) as db:
            if db is None:
                return result
            complete = True
            for name in selected:
                checks = db.execute("""SELECT * FROM checks WHERE source=? AND t<=?
                    ORDER BY t DESC LIMIT 30""",(name,now)).fetchall()
                if not checks:
                    complete = False
                    continue
                latest = dict(checks[0])
                latest["stale"] = now-latest["t"]>900000
                result["health"][name] = latest
                times = [r["t"] for r in checks if r["state"]=="OK"]
                if (latest["stale"] or latest["state"]!="OK" or not times or
                    times[-1]>now-2*HOUR or any(a-b>900000 for a,b in zip(times,times[1:]) if a>now-2*HOUR)):
                    complete = False
            rows = db.execute("""SELECT * FROM posts WHERE created>? AND created<=? AND seen<=?
                       AND (?='' OR source=?) ORDER BY created,source,key""",
                       (now-2*HOUR,now,now,source,source))
            result.update(comparable=complete,discussion=summarize(rows,now,complete))
    except (OSError,sqlite3.Error,ValueError,TypeError):
        result["unavailable"] = True
    return result


def related(symbol,at,change,root=ROOT):
    match = re.fullmatch(r"([A-Z0-9]{2,16})_?USDT",symbol)
    if not match:
        return None
    snapshot = context({},at,root)
    item = next((x for x in snapshot["discussion"] if x["label"]=="$"+match[1]),None)
    if item:
        item["opposed"] = bool(snapshot["comparable"] and change is not None and not item["concentrated"] and
                              ((float(change)>0 and item["tone"]=="Negative") or
                               (float(change)<0 and item["tone"]=="Positive")))
    return item
