"""Local, revisioned public evidence. All times in epoch milliseconds."""
from contextlib import closing, contextmanager
from pathlib import Path
import re
import sqlite3
import stat

ROOT = Path(__file__).resolve().parents[1]/".news"
APP = 0x53424e31
SOURCES = ("Bybit","Coinbase")
KINDS = ("Delisting","Listing","Maintenance","Security","Trading rules","Incident","Announcement")
DAY = 86400000


def check(root):
    for path in (root,*root.iterdir()):
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info,"st_file_attributes",0)&1024:
            raise PermissionError
        if path!=root and (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or
                path.name not in {"collector.lock","news.db","news.db-journal"}):
            raise PermissionError


@contextmanager
def database(root,write=False):
    if write:
        root.mkdir(mode=0o700,exist_ok=True)
    path = root/"news.db"
    if not write and not path.exists():
        yield None
        return
    check(root)
    uri = path.absolute().as_uri()+("?mode=rwc" if write else "?mode=ro")
    with closing(sqlite3.connect(uri,uri=True,timeout=2)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        app = db.execute("PRAGMA application_id").fetchone()[0]
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if write and not app and not version and not db.execute("SELECT 1 FROM sqlite_master").fetchone():
            db.execute("""CREATE TABLE items(source TEXT,key TEXT,seen INTEGER,published INTEGER,
                        title TEXT,kind TEXT,state TEXT,url TEXT,last_seen INTEGER,PRIMARY KEY(source,key,seen))""")
            db.execute("CREATE INDEX chronology ON items(seen)")
            db.execute("CREATE TABLE health(source TEXT PRIMARY KEY,attempt INTEGER,success INTEGER,message TEXT)")
            db.execute(f"PRAGMA application_id={APP}")
            db.execute("PRAGMA user_version=1")
        elif (app,version)!=(APP,1):
            raise ValueError("Unexpected news database")
        yield db


def save(root,source,now,entries,message="OK",success=True):
    with database(root,True) as db:
        last = db.execute("SELECT max(attempt) FROM health").fetchone()[0]
        if last and last>now:
            raise ValueError("Local clock moved backwards")
        db.execute("DELETE FROM items WHERE last_seen<?",(now-30*DAY,))
        for key,fields in entries.items():
            prior = db.execute("""SELECT published,title,kind,state,url FROM items
                WHERE source=? AND key=? ORDER BY seen DESC LIMIT 1""",(source,key)).fetchone()
            if prior is None or tuple(prior)!=fields:
                db.execute("INSERT INTO items VALUES(?,?,?,?,?,?,?,?,?)",(source,key,now,*fields,now))
            else:
                db.execute("""UPDATE items SET last_seen=? WHERE source=? AND key=? AND seen=(
                    SELECT max(seen) FROM items WHERE source=? AND key=?)""",(now,source,key,source,key))
        db.execute("""INSERT INTO health VALUES(?,?,?,?) ON CONFLICT(source) DO UPDATE SET
            attempt=excluded.attempt,success=coalesce(excluded.success,health.success),
            message=excluded.message""",(source,now,now if success else None,message))


def context(params,now,root=ROOT):
    source,kind = params.get("source",""),params.get("kind","")
    q = params.get("q","").strip().upper()
    if source not in ("",*SOURCES) or kind not in ("",*KINDS) or not re.fullmatch("[A-Z0-9 ._-]{0,48}",q):
        raise ValueError
    result = dict(sources=SOURCES,kinds=KINDS,source=source,kind=kind,q=q,now=now,
                  health={},events=[],unavailable=False)
    try:
        with database(root) as db:
            if db is None:
                return result
            result["health"] = {r["source"]:r for r in db.execute("SELECT * FROM health WHERE attempt<=?",(now,))}
            result["events"] = db.execute("""WITH current AS (
                SELECT *,row_number() OVER (PARTITION BY source,key ORDER BY seen DESC) AS pos
                FROM items WHERE seen BETWEEN ? AND ?)
                SELECT * FROM current WHERE pos=1 AND (?='' OR source=?) AND (?='' OR kind=?)
                AND instr(upper(title),?)>0 ORDER BY seen DESC,published DESC,key LIMIT 100""",
                (now-30*DAY,now,source,source,kind,kind,q)).fetchall()
    except (sqlite3.Error,OSError,ValueError):
        result["unavailable"] = True
    return result


def related(symbol,at,root=ROOT):
    match = re.fullmatch(r"([A-Z0-9]{2,25})_?USDT",symbol)
    if not match:
        return []
    base = re.escape(match[1])
    pattern = re.compile(r"(?:\$"+base+r"\b|\("+base+r"\)|\b"+base+r"[/_-]?USDT\b)")
    try:
        with database(root) as db:
            if db is None:
                return []
            results = []
            for row in db.execute("""SELECT * FROM items a WHERE seen BETWEEN ? AND ?
                AND NOT EXISTS (SELECT 1 FROM items b WHERE b.source=a.source AND b.key=a.key
                AND b.seen>a.seen AND b.seen<=?) ORDER BY seen DESC,key""",(at-7*DAY,at,at)):
                if pattern.search(row["title"]) and (row["published"] or row["seen"])>=at-7*DAY:
                    results.append(row)
                    if len(results)==5:
                        break
            return results
    except (OSError,sqlite3.Error,ValueError):
        return []
