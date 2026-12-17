"""SQLite-specific migrations and transaction boundary for a single local owner."""
from contextlib import contextmanager
import secrets
import sqlite3
import time

from .config import (DATABASE, RISK_LIMITS, ConfigurationError, defaults,
                     reserve_storage, validate_preferences)


APPLICATION_ID = 0x53425632
MIGRATIONS = (
    (
        """CREATE TABLE owner (
            id INTEGER PRIMARY KEY CHECK(id=1), identity TEXT UNIQUE NOT NULL,
            password_hash TEXT, created INTEGER NOT NULL)""",
        """CREATE TABLE sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id INTEGER NOT NULL REFERENCES owner(id),
            digest TEXT UNIQUE NOT NULL, created INTEGER NOT NULL, last_seen INTEGER NOT NULL,
            expires INTEGER NOT NULL)""",
        """CREATE TABLE tickets (
            purpose TEXT PRIMARY KEY CHECK(purpose IN ('bootstrap','recover')),
            digest TEXT NOT NULL, expires INTEGER NOT NULL)""",
        """CREATE TABLE failures (purpose TEXT NOT NULL, occurred INTEGER NOT NULL)""",
        """CREATE TABLE activity (
            event_id TEXT PRIMARY KEY, occurred INTEGER NOT NULL, event TEXT NOT NULL)""",
        "CREATE INDEX activity_time ON activity(occurred DESC)",
    ),
    (
        """CREATE TABLE preferences (
            id INTEGER PRIMARY KEY CHECK(id=1), paper_capital_usd TEXT NOT NULL,
            core_asset TEXT NOT NULL, small_cap TEXT NOT NULL, combined_open TEXT NOT NULL,
            daily_loss TEXT NOT NULL, weekly_loss TEXT NOT NULL, review_drawdown TEXT NOT NULL,
            suspension_drawdown TEXT NOT NULL,
            currency TEXT NOT NULL DEFAULT 'USD' CHECK(currency='USD'),
            display_timezone TEXT NOT NULL DEFAULT 'Africa/Lagos' CHECK(display_timezone='Africa/Lagos'),
            execution_mode TEXT NOT NULL DEFAULT 'paper' CHECK(execution_mode='paper'),
            ai_enabled INTEGER NOT NULL DEFAULT 0 CHECK(ai_enabled=0))""",
    ),
)

CHANGE_EVENTS = {"paper_capital_usd": "Starting capital changed",
                 **{key: f"{label} changed" for key, label, _ in RISK_LIMITS}}
EVENTS = {
    *CHANGE_EVENTS.values(),
    "Setup code issued", "Recovery code issued", "Owner created", "Account recovered",
    "Setup rejected", "Recovery rejected", "Login attempt", "Login failed", "Login succeeded",
    "Authentication throttled", "Signed out", "Session revoked", "Session expired",
    "Settings updated", "Settings rejected", "Backup created", "Backup restored",
    "Backup rejected", "Restore rejected", "Request rejected", "CSRF rejected", "Access denied",
}


def audit(db, event):
    if event not in EVENTS:
        raise ValueError("Unknown security event")
    db.execute("INSERT INTO activity VALUES (?,?,?)",
               (secrets.token_hex(16), int(time.time()), event))


def preferences(db):
    row = dict(db.execute("SELECT * FROM preferences WHERE id=1").fetchone())
    for key in ("id", "currency", "display_timezone", "execution_mode", "ai_enabled"):
        del row[key]
    return validate_preferences(row)


def save_preferences(db, data):
    data = validate_preferences(data)
    previous = preferences(db)
    db.execute("""UPDATE preferences SET paper_capital_usd=:paper_capital_usd,
        core_asset=:core_asset, small_cap=:small_cap, combined_open=:combined_open,
        daily_loss=:daily_loss, weekly_loss=:weekly_loss, review_drawdown=:review_drawdown,
        suspension_drawdown=:suspension_drawdown WHERE id=1""", data)
    for key, event in CHANGE_EVENTS.items():
        if previous[key] != data[key]:
            audit(db, event)


class Store:
    def __init__(self):
        self.root = reserve_storage()
        self.path = self.root / DATABASE
        with self.transaction() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            marker = db.execute("PRAGMA application_id").fetchone()[0]
            if version == 0 and not marker and not db.execute("SELECT 1 FROM sqlite_master").fetchone():
                db.execute(f"PRAGMA application_id={APPLICATION_ID}")
            elif marker != APPLICATION_ID or not 1 <= version <= len(MIGRATIONS):
                raise ConfigurationError("Unknown database or unsupported schema version.")
            for index in range(version, len(MIGRATIONS)):
                for statement in MIGRATIONS[index]:
                    db.execute(statement)
                if index == 1:
                    db.execute("""INSERT INTO preferences
                        (id,paper_capital_usd,core_asset,small_cap,combined_open,daily_loss,
                         weekly_loss,review_drawdown,suspension_drawdown)
                        VALUES(1,:paper_capital_usd,:core_asset,:small_cap,:combined_open,
                         :daily_loss,:weekly_loss,:review_drawdown,:suspension_drawdown)""", defaults())
                db.execute(f"PRAGMA user_version={index + 1}")
            if (db.execute("PRAGMA foreign_key_check").fetchone()
                    or db.execute("PRAGMA quick_check").fetchone()[0] != "ok"
                    or not db.execute("""SELECT 1 FROM preferences WHERE id=1 AND currency='USD'
                        AND display_timezone='Africa/Lagos' AND execution_mode='paper'
                        AND ai_enabled=0""").fetchone()):
                raise ConfigurationError("Invalid V2 database.")
            preferences(db)

    @contextmanager
    def transaction(self):
        reserve_storage()
        db = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()
