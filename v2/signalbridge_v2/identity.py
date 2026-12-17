"""Local single-owner identity. Secrets are generated or hashed here only."""
import hashlib
import hmac
import secrets
import time

from cryptography.exceptions import InvalidKey
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

from .config import ConfigurationError
from .storage import audit


SESSION_LIFETIME = 12 * 3600
IDLE_TIMEOUT = 30 * 60
CODE_LIFETIME = 10 * 60
WINDOW = 300
ATTEMPTS = 5


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def hash_password(password):
    kdf = Argon2id(salt=secrets.token_bytes(16), length=32, memory_cost=65536,
                   iterations=3, lanes=2)
    return kdf.derive_phc_encoded(password.encode("utf-8"))


def owner(db):
    return db.execute("SELECT * FROM owner WHERE id=1").fetchone()


def issue_ticket(db, purpose):
    if (owner(db) is None) != (purpose == "bootstrap"):
        raise ConfigurationError("This owner operation is unavailable.")
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM tickets")
    db.execute("INSERT INTO tickets VALUES (?,?,?)",
               (purpose, digest(token), int(time.time()) + CODE_LIFETIME))
    audit(db, "Setup code issued" if purpose == "bootstrap" else "Recovery code issued")
    return token


def session(db, token, *, touch=True):
    if not token or len(token) != 43:
        return None
    record = db.execute("""SELECT s.* FROM sessions s JOIN owner o ON s.owner_id=o.id
        WHERE o.id=1 AND o.password_hash IS NOT NULL AND s.digest=?""", (digest(token),)).fetchone()
    now = int(time.time())
    if record and (now >= record["expires"] or now - record["last_seen"] >= IDLE_TIMEOUT):
        revoke(db, record["id"])
        audit(db, "Session expired")
        return None
    if record and touch:
        db.execute("UPDATE sessions SET last_seen=? WHERE id=?", (now, record["id"]))
    return record


def revoke(db, session_id):
    return db.execute("DELETE FROM sessions WHERE owner_id=1 AND id=?", (session_id,)).rowcount


def _begin_session(db, now):
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE expires<=? OR last_seen<=?", (now, now - IDLE_TIMEOUT))
    db.execute("""INSERT INTO sessions(owner_id,digest,created,last_seen,expires)
                  VALUES (1,?,?,?,?)""", (digest(token), now, now, now + SESSION_LIFETIME))
    audit(db, "Login succeeded")
    return token


def authenticate(db, action, form):
    """Return (status, safe message, optional new session). Commit refusals for throttling."""
    now = int(time.time())
    account = owner(db)
    if action == "login":
        audit(db, "Login attempt")
    if action == "setup" and account:
        audit(db, "Setup rejected")
        return 409, "An owner already exists. Sign in instead.", None
    db.execute("DELETE FROM failures WHERE occurred<=?", (now - WINDOW,))
    failed = db.execute("SELECT COUNT(*) FROM failures WHERE purpose=?", (action,)).fetchone()[0]
    if failed >= ATTEMPTS:
        audit(db, "Authentication throttled")
        return 429, "Too many attempts. Wait five minutes before trying again.", None
    password = form.get("password", "")
    if action == "login":
        verified = False
        if account and account["password_hash"] and 1 <= len(password) <= 256:
            try:
                Argon2id.verify_phc_encoded(password.encode("utf-8"), account["password_hash"])
                verified = True
            except (ValueError, InvalidKey):
                pass
        if not verified:
            db.execute("INSERT INTO failures VALUES (?,?)", (action, now))
            audit(db, "Login failed")
            return 401, "Sign-in failed. Check the owner password.", None
    else:
        purpose = "bootstrap" if action == "setup" else "recover"
        ticket = db.execute("SELECT * FROM tickets WHERE purpose=?", (purpose,)).fetchone()
        if (not ticket or ticket["expires"] <= now or (action == "recover" and not account)
                or not hmac.compare_digest(ticket["digest"], digest(form.get("code", "").strip()))):
            db.execute("INSERT INTO failures VALUES (?,?)", (action, now))
            audit(db, "Setup rejected" if action == "setup" else "Recovery rejected")
            return 403, "The local code is invalid or expired. Generate a new code in Git Bash.", None
        if not 15 <= len(password) <= 256 or not password.strip() or password != form.get("confirm"):
            audit(db, "Request rejected")
            return 422, "Use 15–256 characters and enter the same password twice.", None
        hashed = hash_password(password)
        db.execute("DELETE FROM tickets")
        db.execute("DELETE FROM failures")
        if action == "recover":
            db.execute("UPDATE owner SET password_hash=? WHERE id=1", (hashed,))
            db.execute("DELETE FROM sessions")
            audit(db, "Account recovered")
            return 303, "", None
        db.execute("INSERT INTO owner VALUES (1,?,?,?)", (secrets.token_hex(16), hashed, now))
        audit(db, "Owner created")
    db.execute("DELETE FROM failures WHERE purpose=?", (action,))
    return 303, "", _begin_session(db, now)
