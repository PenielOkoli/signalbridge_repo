"""Independent market cache. No identity or application configuration dependency."""
from contextlib import contextmanager, closing
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
import stat
import time

from .intervals import FRAMES

ROOT = Path(__file__).resolve().parents[1] / ".market"
APP_ID = 0x53424D32
HOUR = 3600000
MIGRATIONS = (
    (
        """CREATE TABLE instruments(id INTEGER PRIMARY KEY, venue TEXT, kind TEXT,
           symbol TEXT, active INTEGER, meta TEXT, updated INTEGER, UNIQUE(venue,kind,symbol))""",
        """CREATE TABLE latest(id INTEGER PRIMARY KEY REFERENCES instruments,
           payload TEXT, source INTEGER, received INTEGER, latency INTEGER, error TEXT)""",
        """CREATE TABLE candles(id INTEGER REFERENCES instruments, frame TEXT, t INTEGER,
           o TEXT,h TEXT,l TEXT,c TEXT,v TEXT,complete INTEGER, PRIMARY KEY(id,frame,t)) WITHOUT ROWID""",
        "CREATE INDEX aligned ON candles(frame,t,complete)",
        *[f"""CREATE TABLE {table}(id INTEGER REFERENCES instruments, t INTEGER,
            value TEXT, extra TEXT, PRIMARY KEY(id,t)) WITHOUT ROWID"""
          for table in ("funding","open_interest")],
        "CREATE INDEX funding_age ON funding(t)",
        "CREATE INDEX interest_age ON open_interest(t)",
        """CREATE TABLE health(venue TEXT,kind TEXT,job TEXT,attempt INTEGER,success INTEGER,
           latency INTEGER,error TEXT,PRIMARY KEY(venue,kind,job)) WITHOUT ROWID""",
    ),
    (
        "CREATE TABLE watchlist(id INTEGER PRIMARY KEY REFERENCES instruments)",
        """CREATE TABLE demand(id INTEGER REFERENCES instruments,frame TEXT,until INTEGER,
           PRIMARY KEY(id,frame)) WITHOUT ROWID""",
        """CREATE TABLE details(id INTEGER REFERENCES instruments,job TEXT,payload TEXT,
           received INTEGER,PRIMARY KEY(id,job)) WITHOUT ROWID""",
    ),
    (
        "ALTER TABLE candles ADD COLUMN available INTEGER",
        "ALTER TABLE candles ADD COLUMN turnover TEXT",
        "ALTER TABLE instruments ADD COLUMN first_seen INTEGER",
        "UPDATE instruments SET first_seen=updated",
        """CREATE TABLE scanner_demand(id INTEGER PRIMARY KEY REFERENCES instruments,
           until INTEGER NOT NULL, depth INTEGER NOT NULL)""",
    ),
)


def clock():
    return time.time_ns() // 1000000


def dump(value):
    return json.dumps(value, default=str, separators=(",",":"))


def quality(item, now):
    if not item.get("last"):
        return "unavailable"
    if any(t and (now-t > 75000 or t-now > 10000) for t in (item["received"],item["source"])):
        return "stale"
    return "partial" if item["missing"] or item.get("error") else "fresh"


def compare(a,b):
    flags = []
    if not a["source"] or not b["source"]:
        flags.append("time unknown")
    elif abs(a["source"]-b["source"]) > 30000:
        flags.append("time skew")
    if a["last"] and b["last"]:
        if abs(Decimal(a["last"])/Decimal(b["last"])-1)>Decimal(".01"):
            flags.append("price gap")
        elif (a["native_pct"] is not None and b["native_pct"] is not None and
              abs(Decimal(a["native_pct"])-Decimal(b["native_pct"]))>=1):
            flags.append("divergence")
    return flags


class MarketStore:
    def __init__(self, root=ROOT, mib=512):
        self.root = root
        self.path = root / "markets.sqlite3"
        self.mib = mib
        root.mkdir(mode=0o700,exist_ok=True)
        self.check(root)
        # Established readers need no schema write lock or journal mode change.
        if self.path.exists():
            with self.db() as db:
                if (db.execute("PRAGMA application_id").fetchone()[0] == APP_ID
                        and db.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
                        and db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"):
                    return
        with self.db(write=True) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            app = db.execute("PRAGMA application_id").fetchone()[0]
            if version == app == 0 and not db.execute("SELECT 1 FROM sqlite_master").fetchone():
                db.execute(f"PRAGMA application_id={APP_ID}")
            elif app != APP_ID or not 1 <= version <= len(MIGRATIONS):
                raise sqlite3.DatabaseError("Wrong market database")
            for n in range(version,len(MIGRATIONS)):
                for statement in MIGRATIONS[n]:
                    db.execute(statement)
                db.execute(f"PRAGMA user_version={n+1}")
        with self.db() as db:
            db.execute("PRAGMA journal_mode=WAL")

    @staticmethod
    def check(root):
        if root.is_symlink() or getattr(root.lstat(),"st_file_attributes",0) & 1024:
            raise PermissionError("Unsafe market root")
        for path in root.iterdir():
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue  # SQLite may have just removed a WAL sidecar
            if (path.is_symlink() or getattr(info,"st_file_attributes",0) & 1024 or
                    (info.st_nlink!=1 or not stat.S_ISREG(info.st_mode) or
                    path.name not in {"markets.sqlite3","markets.sqlite3-shm","markets.sqlite3-wal",
                                       "markets.sqlite3-journal","collector.lock"})):
                raise PermissionError("Unsafe market storage")

    @contextmanager
    def db(self, write=False):
        with closing(sqlite3.connect(self.path, timeout=4, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA foreign_keys=ON")
            pages = self.mib*1048576 // db.execute("PRAGMA page_size").fetchone()[0]
            db.execute(f"PRAGMA max_page_count={pages}")
            db.execute("PRAGMA journal_size_limit=8388608")
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db

    def catalog(self, venue, kind, items, now):
        with self.db(True) as db:
            old = db.execute("SELECT count(*) FROM instruments WHERE venue=? AND kind=? AND active",
                             (venue,kind)).fetchone()[0]
            if sum(x["active"] for x in items.values()) < max(1,old//2):
                raise ValueError
            db.execute("UPDATE instruments SET active=0 WHERE venue=? AND kind=?",(venue,kind))
            db.executemany("""INSERT INTO instruments(venue,kind,symbol,active,meta,updated)
                VALUES(?,?,?,?,?,?) ON CONFLICT(venue,kind,symbol) DO UPDATE SET
                active=excluded.active,meta=excluded.meta,updated=excluded.updated""",
                [(venue,kind,s,x["active"],dump(x),now) for s,x in items.items()])
            db.execute("UPDATE instruments SET first_seen=updated WHERE first_seen IS NULL")

    def universe(self, venue, kind):
        with self.db() as db:
            return {r["symbol"]:json.loads(r["meta"]) for r in db.execute(
                "SELECT symbol,meta FROM instruments WHERE venue=? AND kind=? AND active",(venue,kind))}

    def ticks(self, venue, kind, items, now, latency):
        with self.db(True) as db:
            rows, errors, funding, interest = [], [], [], []
            previous = db.execute("""SELECT i.id,symbol,source,received FROM instruments i
                LEFT JOIN latest USING(id) WHERE active AND venue=? AND kind=?""",(venue,kind))
            for ident,symbol,source,received in previous:
                data = items.get(symbol)
                if not data or not data["last"]:
                    errors.append(("missing ticker",ident))
                    continue
                ts = data["source"]
                if ts and (ts > now+10000 or (source and ts < source)):
                    errors.append(("invalid source time",ident))
                    continue
                rows.append((ident,dump(data),ts,now,latency))
                if kind == "perp" and (received is None or now // 120000 != received // 120000):
                    if data["funding"] is not None:
                        funding.append((ident,ts or now,str(data["funding"]),data["next_funding"]))
                    if data["oi"] is not None:
                        value = data["oi_value"]
                        interest.append((ident,ts or now,str(data["oi"]),str(value) if value is not None else None))
            if not rows:
                raise ValueError
            db.executemany("""INSERT OR REPLACE INTO latest(id,payload,source,received,latency)
                           VALUES(?,?,?,?,?)""",rows)
            db.executemany("""INSERT INTO latest(error,id) VALUES(?,?) ON CONFLICT(id)
                           DO UPDATE SET error=excluded.error""",errors)
            db.executemany("INSERT OR IGNORE INTO funding VALUES(?,?,?,?)",funding)
            db.executemany("INSERT OR IGNORE INTO open_interest VALUES(?,?,?,?)",interest)
            return len(errors)

    def bars(self, ident, frame, rows, available=None):
        available = clock() if available is None else available
        batch = []
        for t,*values,done in rows:
            if len(values)==5:
                values.append(None)
            batch.append((ident,frame,t,*[str(x) if x is not None else None for x in values],
                          done,available))
        with self.db(True) as db:
            db.executemany("""INSERT INTO candles(id,frame,t,o,h,l,c,v,turnover,complete,available)
                 VALUES(?,?,?,?,?,?,?,?,?,?,?)
                 ON CONFLICT(id,frame,t) DO UPDATE SET o=excluded.o,h=excluded.h,l=excluded.l,
                 c=excluded.c,v=excluded.v,complete=excluded.complete,turnover=excluded.turnover,
                 available=excluded.available WHERE excluded.complete>=complete
                 AND (complete=0 OR available IS NULL)""",batch)

    def scanner_jobs(self, venue, now):
        with self.db() as db:
            for ident, meta, depth in db.execute("""SELECT id,meta,depth FROM scanner_demand
                    JOIN instruments USING(id) WHERE active AND venue=? AND until>?""",(venue,now)):
                yield ident,json.loads(meta),depth

    @staticmethod
    def rolling(db, now):
        start = now//HOUR*HOUR - HOUR
        return {i:(Decimal(c)/Decimal(old)-1)*100 for i,c,old in db.execute("""
                SELECT a.id,a.c,b.c FROM candles a JOIN candles b ON a.id=b.id AND a.frame=b.frame
                WHERE a.frame='1h' AND a.complete AND b.complete AND a.t=? AND b.t=?""",
                (start,start-24*HOUR))}

    def action(self, ident, action, frame, now):
        with self.db(True) as db:
            row = db.execute("SELECT active FROM instruments WHERE id=?",(ident,)).fetchone()
            if not row or frame not in FRAMES or (not row[0] and action!="remove"):
                raise ValueError
            if action == "watch":
                db.execute("INSERT OR IGNORE INTO watchlist VALUES(?)",(ident,))
            elif action == "remove":
                db.execute("DELETE FROM watchlist WHERE id=?",(ident,))
            elif action in ("history","book"):
                db.execute("INSERT OR REPLACE INTO demand VALUES(?,?,?)",
                           (ident,frame if action=="history" else "book",now+1800000))
            else:
                raise ValueError

    def demand(self, venue, kind, now):
        with self.db() as db:
            rows = db.execute("""SELECT id,meta,frame FROM instruments JOIN (
                    SELECT id,'1h' AS frame FROM watchlist
                    UNION SELECT id,frame FROM demand WHERE until>?
                    UNION SELECT id,'1h' FROM demand WHERE until>? AND frame!='book'
                ) USING(id) WHERE active AND venue=? AND kind=?""",(now,now,venue,kind))
            return [(i,json.loads(meta),frame) for i,meta,frame in rows]

    def record(self, venue, kind, job, now, latency, error=None):
        with self.db(True) as db:
            db.execute("""INSERT INTO health VALUES(?,?,?,?,?,?,?)
                ON CONFLICT(venue,kind,job) DO UPDATE SET attempt=excluded.attempt,
                latency=excluded.latency,error=excluded.error,success=coalesce(excluded.success,success)""",
                (venue,kind,job,now,None if error else now,latency,error))

    def prune(self, now, hours, keep):
        with self.db(True) as db:
            for table in ("funding","open_interest"):
                db.execute(f"DELETE FROM {table} WHERE t<?",(now-hours*HOUR,))
            db.execute("DELETE FROM demand WHERE until<=?",(now,))
            db.execute("DELETE FROM details WHERE received<?",(now-hours*HOUR,))
            db.execute("DELETE FROM health WHERE job LIKE '%:%' AND attempt<?",(now-hours*HOUR,))
            for i,frame in db.execute("SELECT DISTINCT id,frame FROM candles").fetchall():
                db.execute("DELETE FROM candles WHERE id=? AND frame=? AND t<=?",
                           (i,frame,(now//FRAMES[frame][0]-keep)*FRAMES[frame][0]))
