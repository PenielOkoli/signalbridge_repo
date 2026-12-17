"""Credential-free logical snapshots. Only generated filenames inside the local vault."""
import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path

from .config import ConfigurationError, check_path, validate_preferences
from .identity import owner
from .storage import EVENTS, audit, preferences, save_preferences


NAME = re.compile(r"sbv2-[0-9]{10}-(?P<checksum>[0-9a-f]{64})\.json")
IDENTIFIER = re.compile(r"[0-9a-f]{32}")
MAX_BYTES = 32 * 1024 * 1024


def vault(root: Path):
    path = root / "backups"
    path.mkdir(mode=0o700, exist_ok=True)
    check_path(path, directory=True)
    return path


def inventory(root):
    items = []
    for path in vault(root).iterdir():
        if NAME.fullmatch(path.name):
            check_path(path)
            items.append(path.name)
    return sorted(items, reverse=True)


def create_backup(db, root):
    account = owner(db)
    if account is None:
        raise ConfigurationError("Set up the owner before creating a backup.")
    audit(db, "Backup created")
    payload = {
        "format": "signalbridge-v2/1",
        "identity": account["identity"],
        "created": account["created"],
        "preferences": preferences(db),
        "activity": [dict(row) for row in db.execute(
            "SELECT event_id,occurred,event FROM activity ORDER BY rowid")],
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    if len(raw) > MAX_BYTES:
        raise ConfigurationError("Backup size limit exceeded.")
    folder = vault(root)
    name = f"sbv2-{int(time.time())}-{hashlib.sha256(raw).hexdigest()}.json"
    temporary = folder / (secrets.token_hex(16) + ".tmp")
    with temporary.open("xb") as output:
        output.write(raw)
        output.flush()
        os.fsync(output.fileno())
    temporary.replace(folder / name)
    return name


def read_snapshot(root, name):
    match = NAME.fullmatch(name)
    if not match:
        raise ConfigurationError("Invalid backup name.")
    path = vault(root) / name
    check_path(path)
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != match["checksum"]:
        raise ConfigurationError("Backup checksum or size is invalid.")
    data = json.loads(raw)
    if (not isinstance(data, dict)
            or set(data) != {"format", "identity", "created", "preferences", "activity"}
            or data["format"] != "signalbridge-v2/1" or not IDENTIFIER.fullmatch(data["identity"])
            or type(data["created"]) is not int or not 0 <= data["created"] <= 253402214399
            or not isinstance(data["activity"], list) or not isinstance(data["preferences"], dict)):
        raise ConfigurationError("Invalid backup format.")
    validate_preferences(data["preferences"])
    for row in data["activity"]:
        if (not isinstance(row, dict) or set(row) != {"event_id", "occurred", "event"}
                or not IDENTIFIER.fullmatch(row["event_id"]) or row["event"] not in EVENTS
                or type(row["occurred"]) is not int or not 0 <= row["occurred"] <= 253402214399):
            raise ConfigurationError("Invalid backup history.")
    return data


def restore(db, root, name):
    data = read_snapshot(root, name)
    current = owner(db)
    if current and current["identity"] != data["identity"]:
        raise ConfigurationError("This backup belongs to another owner.")
    if not current:
        db.execute("INSERT INTO owner VALUES(1,?,NULL,?)", (data["identity"], data["created"]))
    save_preferences(db, data["preferences"])
    db.executemany("""INSERT INTO activity(event_id,occurred,event)
        VALUES(:event_id,:occurred,:event) ON CONFLICT(event_id) DO NOTHING""", data["activity"])
    db.execute("DELETE FROM sessions")
    db.execute("DELETE FROM tickets")
    audit(db, "Backup restored")
    return "Restored. Sign in again." if current and current["password_hash"] else (
        "Restored. Run the recover command to set a new password.")
