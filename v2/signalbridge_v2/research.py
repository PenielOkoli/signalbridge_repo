"""Research-only SQLite repository. It never opens the identity database."""
from contextlib import closing, contextmanager
from pathlib import Path
import json
import sqlite3
import stat
import uuid
from decimal import Decimal as D

from .discovery import DAY, HOUR, MINUTE, STEP, VERSION, change
from .market_store import dump
from .assessment import assess

ROOT = Path(__file__).resolve().parents[1] / ".research"
APP = 0x53425233
HORIZONS = (15,60,240,1440,4320)
ACTIVE = ("Newly detected","Strengthening","Weakening")
SCHEMA = (
    """CREATE TABLE samples(id INTEGER, bucket INTEGER, observed INTEGER, available INTEGER,
       price TEXT, turnover TEXT, spread TEXT, oi TEXT, rate TEXT, multiplier TEXT,
       PRIMARY KEY(id,bucket)) WITHOUT ROWID""",
    "CREATE INDEX samples_age ON samples(bucket)",
    """CREATE TABLE depth(id INTEGER, available INTEGER, observed INTEGER, value TEXT,
       PRIMARY KEY(id,available)) WITHOUT ROWID""",
    "CREATE INDEX depth_age ON depth(available)",
    """CREATE TABLE instruments(id INTEGER PRIMARY KEY,venue TEXT,kind TEXT,symbol TEXT,
       seen INTEGER, inactive INTEGER, UNIQUE(venue,kind,symbol))""",
    """CREATE TABLE runs(t INTEGER PRIMARY KEY,summary TEXT)""",
    """CREATE TABLE delistings(id INTEGER,t INTEGER, PRIMARY KEY(id,t)) WITHOUT ROWID""",
    """CREATE TRIGGER delisted AFTER UPDATE OF inactive ON instruments
       WHEN OLD.inactive IS NULL AND NEW.inactive IS NOT NULL
       BEGIN INSERT OR IGNORE INTO delistings VALUES(NEW.id,NEW.inactive); END""",
    """CREATE TABLE events(uid TEXT PRIMARY KEY,id INTEGER REFERENCES instruments,first INTEGER,
       latest INTEGER,expires INTEGER,status TEXT,direction TEXT,score INTEGER,risk INTEGER,
       config TEXT,version TEXT,report TEXT,changed INTEGER)""",
    "CREATE INDEX lifecycle ON events(id,latest DESC)",
    "CREATE INDEX current ON events(status,expires)",
    """CREATE TABLE snapshots(uid TEXT PRIMARY KEY,event TEXT,id INTEGER REFERENCES instruments,
       t INTEGER,price TEXT,cohort TEXT,body TEXT)""",
    "CREATE INDEX chronology ON snapshots(t DESC)",
    "CREATE INDEX cohorts ON snapshots(id,cohort,t DESC)",
    """CREATE TRIGGER freeze BEFORE UPDATE ON snapshots
       BEGIN SELECT RAISE(ABORT,'Immutable discovery'); END""",
    """CREATE TABLE outcomes(snapshot TEXT REFERENCES snapshots ON DELETE CASCADE,
       minutes INTEGER,due INTEGER,state TEXT,observed INTEGER,available INTEGER,
       movement TEXT,up TEXT,down TEXT,PRIMARY KEY(snapshot,minutes)) WITHOUT ROWID""",
    "CREATE INDEX pending ON outcomes(state,due)",
)


class Research:
    def __init__(self, root=ROOT):
        self.root = root
        self.path = root / "research.sqlite3"
        root.mkdir(mode=0o700, exist_ok=True)
        self.check(root)
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            app = db.execute("PRAGMA application_id").fetchone()[0]
            if not app and not version and not db.execute("SELECT 1 FROM sqlite_master").fetchone():
                for stmt in SCHEMA:
                    db.execute(stmt)
                db.execute(f"PRAGMA application_id={APP}")
                db.execute("PRAGMA user_version=1")
            elif app!=APP or version!=1:
                raise sqlite3.DatabaseError("Unexpected research schema")
            db.commit()
            db.execute("PRAGMA journal_mode=WAL")

    @staticmethod
    def check(root):
        names = {"research.sqlite3"+suffix for suffix in ("","-journal","-wal","-shm")}
        names.add("scanner.lock")
        for p in (root,*(root/name for name in names)):
            try:
                s = p.lstat()
            except FileNotFoundError:
                continue
            if (stat.S_ISLNK(s.st_mode) or getattr(s,"st_file_attributes",0)&1024
                    or (p!=root and (not stat.S_ISREG(s.st_mode) or s.st_nlink!=1))):
                raise PermissionError("Unsafe research storage")

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path,timeout=4)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA max_page_count=524288")
            with db:
                yield db

    @staticmethod
    @contextmanager
    def reader(root=ROOT):
        Research.check(root)
        path = (root/"research.sqlite3").absolute()
        if not path.exists():
            yield None
            return
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=2)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA trusted_schema=OFF")
            if (db.execute("PRAGMA application_id").fetchone()[0]!=APP or
                    db.execute("PRAGMA user_version").fetchone()[0]!=1):
                raise sqlite3.DatabaseError
            yield db


def textval(value):
    return None if value is None else str(value)


def snapshot(db,x,now,cohort,body,event=None):
    uid = uuid.uuid4().hex
    db.execute("INSERT INTO snapshots VALUES(?,?,?,?,?,?,?)",
               (uid,event,x["rid"],now,x.get("last"),cohort,dump(body)))
    db.executemany("INSERT INTO outcomes(snapshot,minutes,due,state) VALUES(?,?,?,'pending')",
                   [(uid,m,now+m*MINUTE) for m in HORIZONS])
    return uid


def record(db,x,report,now,policy):
    """Update current state. Freeze only material changes, retaining the first detection."""
    ident = x["rid"]
    prior = db.execute("SELECT * FROM events WHERE id=? ORDER BY latest DESC,rowid DESC LIMIT 1",
                       (ident,)).fetchone()
    status = report["status"]
    score = round(report["score"]*100)
    direction = report["direction"]
    same = (prior and prior["config"]==policy.version and prior["version"]==VERSION
            and prior["expires"]>now and prior["status"]!="Expired")
    # Carry only a historical reference. Never copy its score into current evidence.
    pending = None
    if same and prior["status"] in (*ACTIVE,"Pending close"):
        if prior["status"]=="Pending close":
            pending = json.loads(prior["report"])["pending"]
        elif now-prior["latest"]<=STEP:
            pending = dict(since=now,as_of=prior["latest"],score=prior["score"]/100,
                           direction=prior["direction"],until=min(prior["expires"],now+STEP))
        frame = report.get("technical",{}).get("frames",{}).get("5m",{})
        if pending and pending["until"]>now:
            if status=="Warming up" and frame.get("latest_missing"):
                report.update(pending=pending,priority="Await latest close")
                status = "Pending close"
            elif prior["status"]=="Pending close" and frame.get("state")=="Ready":
                report["recovery_ms"] = now-pending["since"]
    if same and prior["status"] in ACTIVE and status in ACTIVE and prior["direction"]==direction:
        delta = score-prior["score"]
        status = "Strengthening" if delta>=500 else "Weakening" if delta<=-500 else prior["status"]
    if (prior and status in ACTIVE and prior["status"] not in ACTIVE
            and prior["config"]==policy.version and db.execute("""
                SELECT 1 FROM snapshots WHERE id=? AND cohort='discovery' AND t>?""",
                (ident,now-policy.cooldown*MINUTE)).fetchone()):
        status = "Watching"
        report["priority"] = "Cooldown"
    new = not same or prior["direction"]!=direction or ((status in ACTIVE)!=(prior["status"] in ACTIVE))
    if new and prior and prior["status"]!="Expired":
        db.execute("UPDATE events SET status='Expired',expires=min(expires,?) WHERE uid=?",
                   (now,prior["uid"]))
    uid = uuid.uuid4().hex if new else prior["uid"]
    material = (new or prior["status"]!=status or
                (now-prior["changed"]>=policy.cooldown*MINUTE and
                 (abs(prior["score"]-score)>=500 or abs(prior["risk"]-report["risk"])>=20)))
    report.update(status=status,event=uid,version=VERSION,config=policy.version,as_of=now)
    if "technical" in report:
        report["assessment"] = assess(report, ACTIVE)
    expires = pending["until"] if status=="Pending close" else now+policy.expiry*MINUTE
    if new:
        db.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (uid,ident,now,now,expires,status,direction,score,report["risk"],
                    policy.version,VERSION,dump(report),now))
    else:
        db.execute("""UPDATE events SET latest=?,expires=?,status=?,score=?,risk=?,
                      report=?,changed=? WHERE uid=?""",
                   (now,expires,status,score,report["risk"],dump(report),
                    now if material else prior["changed"],uid))
    if material:
        cohort = "discovery" if status in ACTIVE else "rejected" if status=="Rejected" else "screen"
        snapshot(db,x,now,"pending" if status=="Pending close" else cohort,report,uid)
    return status


def settle(db,now):
    """Uses only samples already available. Late or sparse paths stay explicitly incomplete."""
    pending = db.execute("""SELECT o.*,s.id,s.t,s.price,
                (SELECT min(d.t) FROM delistings d WHERE d.id=s.id AND d.t>s.t AND d.t<=?) AS inactive
                FROM outcomes o JOIN snapshots s ON s.uid=o.snapshot
                WHERE state='pending' AND due<=? ORDER BY due LIMIT 2000""",(now,now)).fetchall()
    for o in pending:
        due = o["due"]
        end = db.execute("""SELECT observed,available,price FROM samples WHERE id=? AND bucket BETWEEN ? AND ?
            AND observed BETWEEN ? AND ? AND available<=? ORDER BY observed LIMIT 1""",
            (o["id"],due//STEP,due//STEP+2,due,due+6*MINUTE,min(now,due+10*MINUTE))).fetchone()
        state,observed,available,move,up,down = "missing",None,None,None,None,None
        if end and o["price"] and (not o["inactive"] or end["observed"]<o["inactive"]):
            observed,available,price = end
            state = "observed" if observed-due<=STEP else "delayed"
            base = D(o["price"])
            move = change(D(price),base)
            path = db.execute("""SELECT observed,price FROM samples WHERE id=? AND bucket BETWEEN ? AND ?
                AND observed>? AND observed<=? AND available<=? ORDER BY bucket""",
                (o["id"],o["t"]//STEP,observed//STEP,o["t"],observed,available))
            last = o["t"]
            high = low = base
            for t,p in path:
                if t-last>7*MINUTE:
                    break
                high,low,last = max(high,D(p)),min(low,D(p)),t
            else:
                if last==observed:
                    up,down = change(high,base),change(low,base)
        elif o["inactive"] and o["inactive"]<=due:
            state = "delisted"
        elif now<due+10*MINUTE:
            continue
        db.execute("""UPDATE outcomes SET state=?,observed=?,available=?,movement=?,up=?,down=?
                      WHERE snapshot=? AND minutes=?""",
                   (state,observed,available,textval(move),textval(up),textval(down),o["snapshot"],o["minutes"]))


def prune(db,now):
    db.execute("DELETE FROM samples WHERE bucket<?",((now-4*DAY)//STEP,))
    db.execute("DELETE FROM depth WHERE available<?",(now-4*DAY,))
    db.execute("DELETE FROM runs WHERE t<?",(now-7*DAY,))
    db.execute("""DELETE FROM snapshots WHERE t<? AND NOT EXISTS
                  (SELECT 1 FROM outcomes WHERE snapshot=uid AND state='pending')""",(now-30*DAY,))
    db.execute("DELETE FROM events WHERE expires<?",(now-30*DAY,))
    db.execute("DELETE FROM delistings WHERE t<?",(now-30*DAY,))
