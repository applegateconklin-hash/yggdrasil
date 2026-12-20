"""Versioned SQLite storage and explicit world snapshots."""

import csv
import json
import os
import re
import sqlite3
import threading
import uuid
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .memory import index_memory, recall
from .cognitive import index_one, record_exposure
from .migrations import CURRENT_VERSION, STEPS, record_step, verify
from . import welcome

SCHEMA_VERSION = CURRENT_VERSION
DEFAULTS = {
    "model": "qwen3.8:27b", "interval": 11, "timeout": 120, "retries": 1,
    "context": 4096, "tokens": 640, "temperature": 0.65, "inference_priority": 0,
    "paused": False, "welcome_letter": True,
}
SCHEMA = """
CREATE TABLE world (id INTEGER PRIMARY KEY CHECK(id = 1), state TEXT NOT NULL CHECK(json_valid(state)));
CREATE TABLE events (
  id INTEGER PRIMARY KEY, tick REAL NOT NULL, utc TEXT NOT NULL, origin TEXT NOT NULL,
  kind TEXT NOT NULL, summary TEXT NOT NULL, details TEXT NOT NULL CHECK(json_valid(details))
);
CREATE TABLE memories (
  id INTEGER PRIMARY KEY, event_id INTEGER NOT NULL REFERENCES events(id),
  kind TEXT NOT NULL, content TEXT NOT NULL, UNIQUE(event_id, kind)
);
CREATE TABLE artifacts (
  id TEXT PRIMARY KEY, event_id INTEGER NOT NULL REFERENCES events(id), updated_event INTEGER NOT NULL REFERENCES events(id),
  kind TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL, folder TEXT NOT NULL, shared INTEGER NOT NULL
);
CREATE TABLE messages (
  id INTEGER PRIMARY KEY, event_id INTEGER NOT NULL REFERENCES events(id), speaker TEXT NOT NULL,
  body TEXT NOT NULL, pending INTEGER NOT NULL DEFAULT 0, reply_to INTEGER REFERENCES messages(id)
);
CREATE INDEX messages_pending ON messages(pending, id);
CREATE TABLE decisions (
  id TEXT PRIMARY KEY, event_id INTEGER NOT NULL REFERENCES events(id), model TEXT NOT NULL
);
"""


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def seed():
    return {
        "tick": 0, "config": DEFAULTS.copy(), "identity": None, "place": "home",
        "activity": {"kind": "waiting", "label": "Awaiting awakening", "until": 0},
        "visitor": {"id": "rigr", "name": "Matthew", "active": False, "x": 578, "y": 704},
        "relationship": {"encounters": 0, "exchanges": 0}, "recent_readings": [],
    }


class FileLease:
    """An OS-released process lock. The file remains in place after release."""

    def __init__(self, path):
        self.handle = path.open("a+b")
        try:
            if os.name == "nt":
                import msvcrt
                if self.handle.seek(0, os.SEEK_END) == 0:
                    self.handle.write(b"0")
                    self.handle.flush()
                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.handle.close()
            raise

    def close(self):
        self.handle.close()


class Store:
    def __init__(self, path, *, create=True, expected_world=None, terrain_seed=None,
                 world_type="MIDGARD", environment_preset=None, world_configuration=None):
        if terrain_seed is not None and (type(terrain_seed) is not int or not 0 <= terrain_seed < 2**32):
            raise ValueError("Terrain seed must be a whole number from 0 to 4,294,967,295.")
        self.path = Path(path)
        if not create and not self.path.is_file():
            raise RuntimeError("Configured world is missing. Restore its verified deployment or initialize a new world explicitly.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        try:
            self.lease = FileLease(self.path.with_suffix(self.path.suffix + ".lock"))
        except OSError as exc:
            raise RuntimeError("The world is in use or its lock file cannot be opened.") from exc
        self.db = None
        try:
            existed = self.path.exists()
            if not existed and (not create or expected_world):
                raise RuntimeError("Configured world is missing. Check the selected deployment.")
            target = self.path.resolve().as_uri() + ("?mode=rw" if existed else "?mode=rwc")
            self.db = sqlite3.connect(target, uri=True, check_same_thread=False)
            self.db.row_factory = sqlite3.Row
            if existed:
                self.verify(self.db)
            else:
                self.db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA)
                self.save(self.db, seed())
                for target, step in STEPS.items():
                    step(self.db)
                    if target == 3 and terrain_seed is not None:
                        self.db.execute("UPDATE region SET seed=? WHERE id='midgard'", (terrain_seed,))
                    record_step(self.db, target)
                from .world_types import encode, normalize_configuration
                actual_seed = self.db.execute("SELECT seed FROM region WHERE id='midgard'").fetchone()[0]
                raw_settings = ({key: value for key, value in world_configuration.items()
                                 if key not in {"world_type", "environment_preset", "world_seed"}}
                                if isinstance(world_configuration, dict) else world_configuration)
                selected = normalize_configuration(raw_settings, world_type=world_type,
                                                   preset=environment_preset, seed=actual_seed)
                self.db.execute("UPDATE world_definition SET version=1,world_type=?,environment_preset=?,seed=?,configuration=? WHERE id=1",
                                (selected["world_type"], selected["environment_preset"], actual_seed, encode(selected)))
                self.db.execute("UPDATE world_metadata SET startup_parameters=? WHERE id=1",
                                (json.dumps(welcome.startup_parameters(True)),))
                self.db.commit()
            self.world_id, self.resident_id = self.db.execute(
                "SELECT world_id, resident_id FROM world_metadata WHERE id=1").fetchone()
            if expected_world is not None and self.world_id != expected_world:
                raise RuntimeError("Configured world identity does not match the database.")
            self.backups = self.path.parent / "backups" / self.world_id
            self.db.execute("PRAGMA foreign_keys = ON")
            self.db.execute("PRAGMA journal_mode = WAL")
            self.db.execute("PRAGMA synchronous = FULL")
        except BaseException:
            self.close()
            raise

    verify = staticmethod(verify)

    @contextmanager
    def transaction(self):
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            with self.db:
                yield self.db

    def state(self, db):
        state = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])
        # The stable mailbox identity remains "rigr" for authorization and thread continuity.
        # Present the owner's explicitly requested human display name without rewriting history.
        visitor = state.get("visitor", {})
        if visitor.get("id") == "rigr" and visitor.get("name") == "Rigr":
            visitor["name"] = "Matthew"
        return state

    def save(self, db, state):
        db.execute("INSERT INTO world VALUES(1, ?) ON CONFLICT(id) DO UPDATE SET state=excluded.state",
                   (json.dumps(state, ensure_ascii=False),))

    def event(self, db, state, origin, kind, summary, *, witness=None, **details):
        event = db.execute("INSERT INTO events(tick, utc, origin, kind, summary, details) VALUES(?,?,?,?,?,?)",
                           (state["tick"], utc(), origin, kind, summary, json.dumps(details, ensure_ascii=False))).lastrowid
        viewer = witness or (self.resident_id if origin == "inhabitant" else None)
        if viewer:
            db.execute("INSERT INTO event_witnesses VALUES (?,?)", (event, viewer))
        if origin == "inhabitant":
            record_exposure(db, event, viewer, state["tick"], kind, details)
        return event

    def events(self, db, limit=50, before=None):
        from .reading_events import display
        rows = db.execute("SELECT * FROM events WHERE (? IS NULL OR id < ?) ORDER BY id DESC LIMIT ?",
                          (before, before, limit))
        return [dict(row) | {"details": details,
                "display": display(row["kind"], row["summary"], details)} for row in rows
                for details in (json.loads(row["details"]),)]

    def write_action_log(self, output):
        from .reading_events import display
        writer = csv.writer(output)
        writer.writerow(("id", "utc", "tick", "origin", "kind", "summary", "details", "display"))
        # A separate WAL reader sees one consistent history without locking
        # the simulation's connection during a potentially large export.
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            rows = db.execute("SELECT id, utc, tick, origin, kind, summary, details "
                              "FROM events WHERE origin = 'inhabitant' ORDER BY id")
            for row in rows:
                details = json.loads(row[6])
                presented = display(row[4], row[5], details)
                writer.writerow("'" + value if isinstance(value, str)
                                and (value.startswith(("\t", "\r", "\n"))
                                     or value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")))
                                else value for value in (*row, presented))

    def remember(self, db, event, kind, content, *, actor=None):
        memory_id = db.execute("INSERT INTO memories(event_id, kind, content) VALUES(?,?,?)",
                               (event, kind, content)).lastrowid
        index_memory(db, memory_id, content)
        db.execute("INSERT INTO memory_owners VALUES (?,?)", (memory_id, actor or self.resident_id))
        index_one(db, memory_id, actor or self.resident_id)

    def recall(self, db, topic, cue="", *, actor=None):
        return recall(db, topic, cue, actor=actor or self.resident_id)

    def artifacts(self, db, shared_only=False, limit=48, before=None, kind=None):
        return [dict(row) for row in db.execute(
            "SELECT id, kind, title, folder, shared, updated_event FROM artifacts "
            "WHERE shared >= ? AND (? IS NULL OR updated_event < ?) AND (? IS NULL OR kind=?) "
            "ORDER BY updated_event DESC LIMIT ?", (int(shared_only), before, before, kind, kind, limit))]

    def backup_ids(self):
        return sorted([file.stem for file in self.backups.glob("snapshot-*.sqlite3")
                       if self.valid_backup_id(file.stem)], reverse=True)

    @staticmethod
    def valid_backup_id(identifier):
        return isinstance(identifier, str) and re.fullmatch(r"snapshot-\d{8}T\d{6}-[0-9a-f]{8}", identifier)

    def backup(self, *, full=False):
        identifier = "snapshot-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
        with self.lock:
            self.backups.mkdir(parents=True, exist_ok=True)
            pending = self.backups / (identifier + ".pending")
            snapshot = sqlite3.connect(pending)
            try:
                self.db.backup(snapshot)
                self.verify(snapshot, full=full)
            finally:
                snapshot.close()
            pending.replace(self.backups / (identifier + ".sqlite3"))
        return identifier

    def restore(self, identifier):
        if not self.valid_backup_id(identifier):
            raise ValueError("Invalid snapshot identifier.")
        path = self.backups / (identifier + ".sqlite3")
        if not path.is_file() or path.is_symlink():
            raise ValueError("Snapshot does not exist.")
        with self.lock:
            snapshot = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
            try:
                self.verify(snapshot)
                lineage = snapshot.execute("SELECT world_id FROM world_metadata WHERE id=1").fetchone()[0]
                if lineage != self.world_id:
                    raise ValueError("Snapshot belongs to a different world.")
                snapshot.backup(self.db)
            finally:
                snapshot.close()

    def close(self):
        with self.lock:
            try:
                if self.db is not None:
                    self.db.close()
                    self.db = None
            finally:
                self.lease.close()
