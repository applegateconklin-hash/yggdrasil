"""Versioned SQLite storage and explicit world snapshots."""

import json
import math
import os
import re
import sqlite3
import threading
import uuid
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1
DEFAULTS = {
    "model": "qwen3.8:27b", "interval": 11, "timeout": 120, "retries": 1,
    "context": 4096, "tokens": 640, "paused": False,
}
REQUIRED_TABLES = {"world", "events", "memories", "artifacts", "messages", "decisions"}
COMMON_WORDS = set(("about after again and are before but can could did does from have here how "
                    "into its just may more not now one only out said see she some than that the their "
                    "them then there these they this those through told too use very was were what "
                    "when where which who will with would you your").split())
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
        "visitor": {"id": "rigr", "name": "Rigr", "active": False, "x": 578, "y": 704},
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
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.backups = self.path.parent / "backups"
        self.lock = threading.RLock()
        try:
            self.lease = FileLease(self.path.with_suffix(self.path.suffix + ".lock"))
        except OSError as exc:
            raise RuntimeError("The world is in use or its lock file cannot be opened.") from exc
        self.db = None
        try:
            existed = self.path.exists()
            self.db = sqlite3.connect(self.path, check_same_thread=False)
            self.db.row_factory = sqlite3.Row
            if existed:
                self.verify(self.db)
            else:
                self.db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA)
                self.save(self.db, seed())
                self.db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                self.db.commit()
            self.db.execute("PRAGMA foreign_keys = ON")
            self.db.execute("PRAGMA journal_mode = WAL")
            self.db.execute("PRAGMA synchronous = FULL")
        except (OSError, ValueError, RuntimeError, sqlite3.DatabaseError):
            self.close()
            raise

    @staticmethod
    def verify(db):
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version != SCHEMA_VERSION:
            raise RuntimeError(f"Unsupported world schema {version}. Expected {SCHEMA_VERSION}.")
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        world = db.execute("SELECT state FROM world WHERE id=1").fetchone() if "world" in tables else None
        if (not REQUIRED_TABLES <= tables or not world or not isinstance(json.loads(world[0]), dict)
                or not seed().keys() <= json.loads(world[0]).keys()
                or db.execute("PRAGMA quick_check").fetchone()[0] != "ok"
                or db.execute("PRAGMA foreign_key_check").fetchone()):
            raise RuntimeError("World snapshot failed integrity checks.")

    @contextmanager
    def transaction(self):
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            with self.db:
                yield self.db

    def state(self, db):
        return json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])

    def save(self, db, state):
        db.execute("INSERT INTO world VALUES(1, ?) ON CONFLICT(id) DO UPDATE SET state=excluded.state",
                   (json.dumps(state, ensure_ascii=False),))

    def event(self, db, state, origin, kind, summary, **details):
        return db.execute("INSERT INTO events(tick, utc, origin, kind, summary, details) VALUES(?,?,?,?,?,?)",
                          (state["tick"], utc(), origin, kind, summary, json.dumps(details, ensure_ascii=False))).lastrowid

    def events(self, db, limit=50, before=None):
        rows = db.execute("SELECT * FROM events WHERE (? IS NULL OR id < ?) ORDER BY id DESC LIMIT ?",
                          (before, before, limit))
        return [dict(row) | {"details": json.loads(row["details"])} for row in rows]

    def remember(self, db, event, kind, content):
        db.execute("INSERT INTO memories(event_id, kind, content) VALUES(?,?,?)", (event, kind, content))

    def recall(self, db, topic, cue=""):
        candidates = list(db.execute("SELECT * FROM memories ORDER BY id DESC LIMIT 128"))
        def keywords(value):
            return set(re.findall(r"\w{3,}", value.casefold())) - COMMON_WORDS

        primary = keywords(cue)
        secondary = keywords(topic) - primary
        indexed = [(row, keywords(row["content"])) for row in candidates]
        frequencies = Counter(term for _, words in indexed for term in words)

        def score(item):
            _, words = item
            signal = sum(math.log1p(len(indexed) / frequencies[word]) for word in words & primary)
            context = sum(math.log1p(len(indexed) / frequencies[word]) for word in words & secondary)
            return (bool(signal), signal, context)

        relevant = sorted(indexed[4:], key=score, reverse=True)[:4]
        recent = candidates[:4]
        result = [row for row, _ in relevant] + recent if primary else recent + [row for row, _ in relevant]
        return [{"event_id": row["event_id"], "kind": row["kind"], "content": row["content"][:420]}
                for row in result]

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

    def backup(self):
        identifier = "snapshot-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
        with self.lock:
            self.backups.mkdir(exist_ok=True)
            pending = self.backups / (identifier + ".pending")
            snapshot = sqlite3.connect(pending)
            try:
                self.db.backup(snapshot)
                self.verify(snapshot)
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
