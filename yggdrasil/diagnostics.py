"""Optional owner telemetry. The cognition pipeline never reads these records."""

import json
import logging
import sqlite3
import time
from collections import Counter
from contextlib import closing
from queue import Empty, Full, Queue
from threading import Event, Thread

from .mimir import action_category
from .store import utc


LIMIT = 2_000
AGE = 7 * 86_400
LOG = logging.getLogger(__name__)


def context_summary(observation, choices, place):
    visible = json.loads(observation)
    memory = visible.get("recalled_memory", ())
    workspace = visible.get("cognitive", {})
    indexed = [*workspace.get("episodic_memory", ()), *workspace.get("semantic_memory", ())]
    memory_categories = Counter(item["category"] for item in (*memory, *indexed))
    direct = visible.get("direct", {})
    return {
        "place": place,
        "offered_categories": dict(Counter(action_category(choice) for choice in choices)),
        "memory_categories": dict(memory_categories),
        "memory_count": len(memory) + len(indexed),
        "cognitive_sections": {key: len(value) if isinstance(value, list) else 1
                               for key, value in workspace.items()},
        "section_estimated_tokens": {
            key: (len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()) + 2) // 3
            for key, value in visible.items()
        },
        "opportunities": {
            "environment": [choice for choice in choices if action_category(choice) == "environment"][:24],
            "visible_counts": {key: len(direct[key]) for key in ("objects", "wildlife", "plants_and_landscape")
                               if key in direct},
        },
        "intentions": [{"id": item["id"], "status": item["status"], "progress": item["progress"]}
                       for item in visible.get("intentions", ())],
        "recent_repeats": [{"action": item["action"], "count": item["recent_count"]}
                           for item in visible.get("recent_outcomes", ()) if item["recent_count"] > 1],
    }


class DecisionDiagnostics:
    def __init__(self, world_path, world_id):
        self.path = world_path.resolve().parent / ".mimir" / (world_id + ".sqlite3")
        self.queue = Queue(maxsize=64)
        self.done = Event()
        self.worker = None
        self.dropped = 0
        self.enabled = False
        try:
            if self.path.is_file():
                with closing(self.connect(readonly=True)) as db:
                    self.enabled = bool(db.execute("SELECT enabled FROM settings WHERE id=1").fetchone()[0])
        except (OSError, RuntimeError, sqlite3.Error, TypeError):
            LOG.warning("Optional MIMIR diagnostics are unavailable.")
        if self.enabled:
            self.start()

    def connect(self, *, readonly=False):
        if self.path.resolve() != self.path:
            raise RuntimeError("The diagnostics directory was redirected.")
        uri = self.path.as_uri() + ("?mode=ro" if readonly else "?mode=rwc")
        return sqlite3.connect(uri, uri=True, timeout=.25)

    def start(self):
        if self.worker is None:
            self.worker = Thread(target=self.run, name="mimir-diagnostics", daemon=True)
            self.worker.start()

    def configure(self, enabled):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL)")
            db.execute("""CREATE TABLE IF NOT EXISTS records (
                id INTEGER PRIMARY KEY AUTOINCREMENT, collected REAL NOT NULL, payload TEXT NOT NULL
            )""")
            db.execute("INSERT INTO settings VALUES (1,?) ON CONFLICT(id) DO UPDATE SET enabled=excluded.enabled",
                       (int(enabled),))
            self.prune(db, time.time())
        self.enabled = enabled
        if enabled:
            self.start()
        return {"enabled": enabled}

    @staticmethod
    def prune(db, now):
        db.execute("DELETE FROM records WHERE collected<? OR id <= COALESCE("
                   "(SELECT id FROM records ORDER BY id DESC LIMIT 1 OFFSET ?),0)", (now - AGE, LIMIT))

    def enqueue(self, record):
        if self.enabled:
            try:
                self.queue.put_nowait((time.time(), record))
            except Full:
                self.dropped += 1

    def run(self):
        while not self.done.is_set() or not self.queue.empty():
            try:
                collected, record = self.queue.get(timeout=.25)
            except Empty:
                continue
            try:
                with closing(self.connect()) as db, db:
                    db.execute("INSERT INTO records(collected,payload) VALUES (?,?)",
                               (collected, json.dumps(record, ensure_ascii=False, separators=(",", ":"))))
                    self.prune(db, time.time())
            except (OSError, RuntimeError, sqlite3.Error, ValueError):
                self.dropped += 1
                LOG.debug("An optional MIMIR record could not be stored.", exc_info=True)

    def records(self, before=None, limit=50):
        if not self.path.is_file():
            return []
        with closing(self.connect(readonly=True)) as db:
            rows = db.execute("SELECT id,payload FROM records WHERE collected>=? AND (? IS NULL OR id<?) "
                              "ORDER BY id DESC LIMIT ?", (time.time() - AGE, before, before, limit))
            return [json.loads(payload) | {"cursor": key} for key, payload in rows]

    def close(self):
        self.done.set()
        if self.worker:
            self.worker.join(timeout=1)


def record_for(decision, model, context):
    return {"decision": decision, "utc": utc(), "model": model, **context, "attempts": [], "fallback": None}
