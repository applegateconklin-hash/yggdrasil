"""Explicit SQLite schema upgrades. Startup verifies instead of upgrading."""

import json
import sqlite3
import uuid
from datetime import datetime, timezone


CURRENT_VERSION = 2
LEGACY_TABLES = ("world", "events", "memories", "artifacts", "messages", "decisions")
LEGACY_FIELDS = {"tick", "config", "identity", "place", "activity", "visitor", "relationship", "recent_readings"}


def version(db):
    return db.execute("PRAGMA user_version").fetchone()[0]


def require_integrity(db, *, full=False):
    pragma = "integrity_check" if full else "quick_check"
    if list(db.execute(f"PRAGMA {pragma}").fetchone()) != ["ok"] or db.execute("PRAGMA foreign_key_check").fetchone():
        raise RuntimeError("World snapshot failed integrity checks.")


def verify(db, *, expected=CURRENT_VERSION, full=False):
    actual = version(db)
    if actual != expected:
        hint = " Prepare a verified staged migration with tools.preserve." if actual == 1 else ""
        raise RuntimeError(f"Unsupported world schema {actual}. Expected {expected}.{hint}")
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not set(LEGACY_TABLES) <= tables:
        raise RuntimeError("World snapshot is missing required tables.")
    rows = db.execute("SELECT id, state FROM world").fetchall()
    if len(rows) != 1 or rows[0][0] != 1:
        raise RuntimeError("Expected exactly one world state row.")
    state = json.loads(rows[0][1])
    if (not isinstance(state, dict) or not LEGACY_FIELDS <= state.keys()
            or not isinstance(state["config"], dict) or not isinstance(state["activity"], dict)):
        raise RuntimeError("World snapshot failed state validation.")
    resident = state["identity"]
    if resident is not None and (
        not isinstance(resident, dict) or not isinstance(resident.get("id"), str) or not resident["id"]
        or not isinstance(resident.get("name"), str) or not resident["name"]
    ):
        raise RuntimeError("World snapshot has an invalid resident identity.")
    if actual >= 2:
        if not {"world_metadata", "schema_migrations"} <= tables:
            raise RuntimeError("World snapshot is missing its lineage or migration history.")
        metadata = db.execute("SELECT id, world_id, resident_id FROM world_metadata").fetchall()
        ledger = {row[0] for row in db.execute("SELECT version FROM schema_migrations")}
        if (len(metadata) != 1 or metadata[0][0] != 1
                or not valid_world_id(metadata[0][1]) or not metadata[0][2]
                or (resident and metadata[0][2] != resident["id"])
                or ledger != set(range(2, actual + 1))):
            raise RuntimeError("World snapshot has inconsistent lineage or migration history.")
    require_integrity(db, full=full)
    return state


def valid_world_id(value):
    return isinstance(value, str) and len(value) == 32 and all(digit in "0123456789abcdef" for digit in value)


def initialize_lineage(db):
    state = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])
    resident = state["identity"]
    db.execute("CREATE TABLE world_metadata (id INTEGER PRIMARY KEY CHECK(id=1), "
               "world_id TEXT NOT NULL UNIQUE, resident_id TEXT NOT NULL)")
    db.execute("INSERT INTO world_metadata VALUES (1, ?, ?)",
               (uuid.uuid4().hex, resident["id"] if resident else "inhabitant-1"))
    db.execute("CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_utc TEXT NOT NULL)")


def record_step(db, target):
    db.execute("INSERT INTO schema_migrations VALUES (?, ?)",
               (target, datetime.now(timezone.utc).isoformat(timespec="milliseconds")))
    db.execute(f"PRAGMA user_version = {target}")


STEPS = {2: initialize_lineage}


def upgrade(db):
    """Upgrade an existing staging database. All steps commit together."""
    if db.in_transaction:
        raise RuntimeError("Finish the existing transaction before upgrading.")
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("BEGIN IMMEDIATE")
    with db:
        previous = version(db)
        if not 1 <= previous <= CURRENT_VERSION:
            raise RuntimeError(f"Cannot upgrade world schema {previous}.")
        verify(db, expected=previous, full=True)
        for target in range(previous + 1, CURRENT_VERSION + 1):
            STEPS[target](db)
            record_step(db, target)
        verify(db, full=True)
    return previous
