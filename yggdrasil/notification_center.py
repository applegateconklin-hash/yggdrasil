"""Private, persistent WATCHTOWER notifications derived only from saved records."""
from contextlib import closing
from datetime import datetime, timezone
import json
import sqlite3


CATEGORIES = (
    "resident_message", "assistance_request", "new_creation", "project_milestone",
    "book_completion", "experiment_complete", "experiment_failed", "world_stopped",
    "runtime_stalled", "resource_refused", "owner_intervention",
)
SCHEMA = """
CREATE TABLE IF NOT EXISTS prefs(
 world TEXT NOT NULL, resident TEXT NOT NULL DEFAULT '', category TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
 quiet_start TEXT, quiet_end TEXT, priority TEXT NOT NULL DEFAULT 'normal', private_content INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(world,resident,category));
CREATE TABLE IF NOT EXISTS source_cursor(world TEXT PRIMARY KEY,event INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS notifications(
 id INTEGER PRIMARY KEY AUTOINCREMENT, source_key TEXT NOT NULL UNIQUE, world TEXT NOT NULL,
 resident TEXT, category TEXT NOT NULL, title TEXT NOT NULL, summary TEXT NOT NULL,
 source_event INTEGER, created_utc TEXT NOT NULL, unread INTEGER NOT NULL DEFAULT 1,
 priority TEXT NOT NULL, delivery TEXT NOT NULL DEFAULT 'internal');
CREATE TABLE IF NOT EXISTS runtime_state(world TEXT PRIMARY KEY,state TEXT NOT NULL,updated_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runtime_stall_watch(
 world TEXT PRIMARY KEY, instance TEXT NOT NULL, busy_since REAL NOT NULL, notified INTEGER NOT NULL DEFAULT 0);
"""

EVENT_CATEGORY = {
    "mail_reply": "resident_message", "write": "new_creation", "craft": "new_creation",
    "make": "new_creation", "plant": "new_creation", "collect": "new_creation",
}


def event_category(event):
    details = json.loads(event["details"])
    kind = event["kind"]
    if kind == "mail_send" and event.get("origin") == "inhabitant":
        return "assistance_request" if details.get("mail_kind") == "request" else "resident_message"
    if kind == "mail_reply" and event.get("origin") == "inhabitant":
        return "resident_message"
    if kind == "intent_update" and details.get("intent_status") in {"complete", "completed", "done"}:
        return "project_milestone"
    if kind in {"inference_error", "internal_error", "observation_overflow"}:
        return "owner_intervention"
    if details.get("completed_book") is True:
        return "book_completion"
    return EVENT_CATEGORY.get(kind)


class NotificationCenter:
    def __init__(self, path, clock=None):
        self.path = path
        self.clock = clock or (lambda: datetime.now(timezone.utc).isoformat())
        with closing(self.connect()) as db, db:
            db.executescript(SCHEMA)

    def connect(self):
        if self.path.resolve() != self.path:
            raise RuntimeError("Notification data path is redirected.")
        db = sqlite3.connect(self.path, timeout=4)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def _valid_scope(world, resident, category):
        if not isinstance(world, str) or not world:
            raise ValueError("Choose a registered world.")
        if resident is not None and (not isinstance(resident, str) or not resident):
            raise ValueError("Resident identity is invalid.")
        if category not in CATEGORIES:
            raise ValueError("Notification category is unsupported.")

    def preferences(self, worlds):
        result = []
        with closing(self.connect()) as db:
            rows = [dict(row) for row in db.execute("SELECT * FROM prefs ORDER BY world,resident,category")]
        for world in worlds:
            present = {row["category"] for row in rows if row["world"] == world and not row["resident"]}
            result.extend({"world": world, "resident": None, "category": category, "enabled": True,
                           "quiet_start": None, "quiet_end": None, "priority": "normal",
                           "private_content": False} for category in CATEGORIES if category not in present)
        return rows + result

    def configure(self, data):
        if not isinstance(data, dict) or set(data) != {"world", "resident", "category", "enabled",
                "quiet_start", "quiet_end", "priority", "private_content"}:
            raise ValueError("Notification preferences are incomplete.")
        world, resident, category = data["world"], data["resident"], data["category"]
        self._valid_scope(world, resident, category)
        resident = resident or ""
        if type(data["enabled"]) is not bool or type(data["private_content"]) is not bool:
            raise ValueError("Notification preferences must use explicit boolean values.")
        if data["priority"] not in {"low", "normal", "high"}:
            raise ValueError("Notification priority must be low, normal, or high.")
        for field in ("quiet_start", "quiet_end"):
            value = data[field]
            if value is not None and (not isinstance(value, str) or len(value) != 5 or value[2] != ":"
                    or not value[:2].isdigit() or not value[3:].isdigit()
                    or int(value[:2]) > 23 or int(value[3:]) > 59):
                raise ValueError("Quiet hours use local host time as HH:MM or null.")
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO prefs VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(world,resident,category) DO UPDATE SET "
                       "enabled=excluded.enabled,quiet_start=excluded.quiet_start,quiet_end=excluded.quiet_end,"
                       "priority=excluded.priority,private_content=excluded.private_content",
                       (world, resident, category, int(data["enabled"]), data["quiet_start"], data["quiet_end"],
                        data["priority"], int(data["private_content"])))
        return data

    def _preference(self, db, world, resident, category):
        row = db.execute("SELECT * FROM prefs WHERE world=? AND resident=? AND category=?",
                         (world, resident or "", category)).fetchone()
        if row is None and resident:
            row = db.execute("SELECT * FROM prefs WHERE world=? AND resident='' AND category=?",
                             (world, category)).fetchone()
        return dict(row) if row else {"enabled": 1, "priority": "normal", "private_content": 0}

    def emit(self, source_key, world, resident, category, title, summary):
        if category not in CATEGORIES:
            raise ValueError("Notification category is unsupported.")
        with closing(self.connect()) as db, db:
            pref = self._preference(db, world, resident, category)
            if not pref["enabled"]:
                return False
            text = summary if pref["private_content"] else "A new recorded YGGDRASIL event is available."
            cursor = db.execute("INSERT OR IGNORE INTO notifications(source_key,world,resident,category,title,summary,created_utc,priority) "
                                "VALUES(?,?,?,?,?,?,?,?)", (source_key, world, resident, category, title,
                                    text, self.clock(), pref["priority"]))
            return cursor.rowcount == 1

    def ingest(self, catalog, worlds, runtime=None):
        """Add idempotent notifications from already committed world and runtime state."""
        created = 0
        with closing(self.connect()) as db:
            for world in worlds:
                config = {}
                try:
                    with catalog.open(world) as (source, _item, resident):
                        stored = source.execute("SELECT state FROM world WHERE id=1").fetchone()
                        world_state = json.loads(stored[0]) if stored else {}
                        config = world_state.get("config", {})
                        row = db.execute("SELECT event FROM source_cursor WHERE world=?", (world,)).fetchone()
                        cursor = row[0] if row else 0
                        for raw in source.execute("SELECT id,utc,kind,summary,details,origin FROM events WHERE id>? ORDER BY id", (cursor,)):
                            event = dict(raw)
                            category = event_category(event)
                            if category:
                                pref = self._preference(db, world, resident, category)
                                if pref["enabled"]:
                                    title = ("Resident decision blocked by observation overflow"
                                             if event["kind"] == "observation_overflow" else
                                             category.replace("_", " ").title())
                                    summary = ("The resident could not receive a decision prompt. Inspect the world "
                                               "and apply a verified update before resuming."
                                               if event["kind"] == "observation_overflow" else
                                               event["summary"] if pref["private_content"] else
                                               "A new recorded world event is available.")
                                    source_key = f"event:{world}:{event['id']}:{category}"
                                    cur = db.execute("INSERT OR IGNORE INTO notifications(source_key,world,resident,category,title,summary,source_event,created_utc,priority) "
                                                     "VALUES(?,?,?,?,?,?,?,?,?)", (source_key, world, resident, category, title,
                                                         summary, event["id"], event["utc"] or self.clock(), pref["priority"]))
                                    created += cur.rowcount
                            db.execute("INSERT INTO source_cursor(world,event) VALUES(?,?) ON CONFLICT(world) DO UPDATE SET event=max(event,excluded.event)",
                                       (world, event["id"]))
                except (OSError, RuntimeError, ValueError, sqlite3.Error):
                    continue
                if runtime is not None:
                    sample = runtime(world)
                    state = sample.get("state", "unknown") if isinstance(sample, dict) else "unknown"
                    created += self._observe_busy_runtime(db, world, sample, config)
                    old = db.execute("SELECT state FROM runtime_state WHERE world=?", (world,)).fetchone()
                    if old and old[0] not in {"stopped", "failure"} and state in {"stopped", "failure"}:
                        category = "world_stopped"
                        pref = self._preference(db, world, None, category)
                        if pref["enabled"]:
                            cur = db.execute("INSERT OR IGNORE INTO notifications(source_key,world,category,title,summary,created_utc,priority) "
                                             "VALUES(?,?,?,?,?,?,?)", (f"runtime:{world}:{state}:{self.clock()[:16]}", world, category,
                                                 "World stopped unexpectedly", "A registered world runtime is no longer running.", self.clock(), pref["priority"]))
                            created += cur.rowcount
                    if state in {"running", "paused", "waiting", "stopped", "failure"}:
                        db.execute("INSERT INTO runtime_state VALUES(?,?,?) ON CONFLICT(world) DO UPDATE SET state=excluded.state,updated_utc=excluded.updated_utc",
                                   (world, state, self.clock()))
            db.commit()
        return created

    def list(self, *, unread_only=False, limit=200):
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("Notification page size must be from 1 through 500.")
        query = "SELECT * FROM notifications" + (" WHERE unread=1" if unread_only else "") + " ORDER BY id DESC LIMIT ?"
        with closing(self.connect()) as db:
            return [dict(row) for row in db.execute(query, (limit,))]

    def acknowledge(self, identifiers):
        if not isinstance(identifiers, list) or not identifiers or len(identifiers) > 500 or any(type(i) is not int or i < 1 for i in identifiers):
            raise ValueError("Choose one or more notification IDs from the current list.")
        with closing(self.connect()) as db, db:
            db.executemany("UPDATE notifications SET unread=0 WHERE id=?", ((i,) for i in set(identifiers)))
        return {"marked_read": len(set(identifiers))}

    @staticmethod
    def _clock_seconds(value):
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
        if not isinstance(value, str):
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.timestamp()
        except ValueError:
            return None

    def _observe_busy_runtime(self, db, world, sample, config):
        """Notify only after an authoritative busy inference exceeds its configured retry window."""
        status = sample.get("status") if isinstance(sample, dict) else None
        instance = sample.get("instance") if isinstance(sample, dict) else None
        if (not isinstance(status, dict) or status.get("busy") is not True
                or status.get("paused") is True or status.get("worker_alive") is False
                or not isinstance(instance, str) or not instance):
            db.execute("DELETE FROM runtime_stall_watch WHERE world=?", (world,))
            return 0
        now = self._clock_seconds(self.clock())
        if now is None:
            return 0
        row = db.execute("SELECT instance,busy_since,notified FROM runtime_stall_watch WHERE world=?",
                         (world,)).fetchone()
        if row is None or row["instance"] != instance:
            db.execute("INSERT INTO runtime_stall_watch VALUES(?,?,?,0) ON CONFLICT(world) DO UPDATE SET "
                       "instance=excluded.instance,busy_since=excluded.busy_since,notified=0",
                       (world, instance, now))
            return 0
        timeout = config.get("timeout", 120) if isinstance(config, dict) else 120
        retries = config.get("retries", 1) if isinstance(config, dict) else 1
        if (type(timeout) is not int or not 1 <= timeout <= 86400
                or type(retries) is not int or not 0 <= retries <= 10):
            return 0
        threshold = timeout * (retries + 1) + 30  # allow a bounded worker scheduling margin
        if now - row["busy_since"] < threshold or row["notified"]:
            return 0
        source_key = f"runtime-stalled:{world}:{instance}:{row['busy_since']:.6f}"
        pref = self._preference(db, world, None, "runtime_stalled")
        created = 0
        if pref["enabled"]:
            cursor = db.execute("INSERT OR IGNORE INTO notifications(source_key,world,category,title,summary,created_utc,priority) "
                                "VALUES(?,?,?,?,?,?,?)", (source_key, world, "runtime_stalled", "Resident runtime may be stalled",
                           "The resident inference worker remained busy beyond its configured timeout and retry window. "
                           "Check the local model service and host diagnostics.", self.clock(), pref["priority"]))
            created = cursor.rowcount
        db.execute("UPDATE runtime_stall_watch SET notified=1 WHERE world=?", (world,))
        return created
