"""Read-only, evidence-linked WATCHTOWER projections; never opens a Store writer."""

from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
import json
import sqlite3

from . import mail, reading_events, world_manager
from .actions import Rejected
from .migrations import valid_world_id
from .research import cached_summary, PAPER_ID


PERIODS = {"hour": 1, "four_hours": 4, "overnight": 12, "day": 24}
ARCHIVE_READS = {"ia_open", "ia_unread", "ia_next", "ia_previous", "ia_resume_mark"}
DIGEST_KINDS = {
    "objects_created": {"craft", "make"},
    "correspondence": {"mail_send", "mail_reply", "mail_read"},
    "discoveries": {"observe", "observe_wildlife", "inspect", "archive_result"},
    "waiting": {"idle", "wait", "rest"},
    "operational_failures": {"inference_error", "rejected", "error", "archive_unavailable"},
}


def instant(value):
    """Unmarked historical timestamps are unknown, never assumed to be UTC."""
    try:
        result = datetime.fromisoformat(value)
        return result.astimezone(timezone.utc) if result.utcoffset() is not None else None
    except (TypeError, ValueError):
        return None


def event(row):
    item = dict(row)
    item["details"] = json.loads(item["details"])
    item["display"] = reading_events.display(item["kind"], item["summary"], item["details"])
    return item


def activity_progress(activity, tick):
    start, until = activity.get("start"), activity.get("until")
    numeric = lambda value: type(value) in (int, float)
    if not numeric(start) or not numeric(tick):
        return {"elapsed_world_seconds": None, "duration_elapsed": None}
    return {"elapsed_world_seconds": max(0, round(tick-start, 3)),
            "duration_elapsed": tick >= until if numeric(until) else None}


def current_reading(db, state, latest):
    activity = state.get("activity", {})
    if activity.get("kind") != "reading":
        return None
    if activity.get("resource") == PAPER_ID:
        row = db.execute("SELECT b.* FROM ia_books b JOIN ia_runtime r ON b.id=r.active WHERE r.id=1").fetchone()
        info = cached_summary(row["id"], row["info"]) if row else None
        if not info:
            return None
        total = db.execute("SELECT count(*) FROM ia_text WHERE book=?", (row["id"],)).fetchone()[0]
        read = db.execute("SELECT count(DISTINCT page) FROM ia_history WHERE book=?", (row["id"],)).fetchone()[0]
        match = latest and latest["details"].get("book") == row["id"] and latest["details"].get("page") == row["page"]+1
        return {"title": info["title"], "passage": row["page"]+1, "total_passages": total or None,
                "percent_encountered": round(read/total*100,1) if total else None,
                "new_material": latest["details"].get("new_passage") if match else None,
                "source": "Current cached Archive reading state", "event": latest["id"] if match else None}
    details = latest["details"] if latest else {}
    choice = details.get("choice", "")
    if (not isinstance(choice, str) or choice.partition(":")[2] != activity.get("resource")
            or details.get("page") != activity.get("page", -2)+1):
        return None
    return {"title": details.get("book_title"), "passage": details.get("page"),
            "total_passages": details.get("total_passages"), "percent_encountered": details.get("reading_percent"),
            "new_material": details.get("new_passage"), "source": "Committed reading event", "event": latest["id"]}


class Catalog:
    """Registration is the existing World Manager catalog, not a second registry."""

    def __init__(self, base, expected_base=None):
        self.base = base.resolve()
        self.expected_base = expected_base

    def registered(self):
        path = world_manager.registry_path(self.base)
        if path.resolve() != path:
            raise RuntimeError("World registry is redirected.")
        if not path.exists():
            raise RuntimeError("Initialize the World Manager registry explicitly before enrolling this installation.")
        with closing(world_manager.readonly(path)) as db:
            selected = world_manager.registered_selection(db, self.expected_base)
            items = [world_manager.SavedWorld(*row) for row in db.execute(
                "SELECT id,label,managed,created,archived,forked_from FROM saved_worlds ORDER BY created,id")]
            if items and selected is None:
                raise RuntimeError("Registered worlds have no authoritative selection.")
        return items, selected.id if selected else None

    @contextmanager
    def open(self, world):
        if not valid_world_id(world):
            raise Rejected("Choose a registered world identity.")
        items, _ = self.registered()
        item = next((item for item in items if item.id == world), None)
        if item is None:
            raise Rejected("World is not registered with this installation.")
        with closing(world_manager.readonly(world_manager.checked_path(self.base, item))) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")  # coherent WAL snapshot across all projected records
            identity = db.execute("SELECT world_id,resident_id FROM world_metadata WHERE id=1").fetchone()
            if identity is None or identity["world_id"] != world:
                raise RuntimeError("World database identity does not match its registration.")
            yield db, item, identity["resident_id"]

    def observe(self, world, *, before=None, now=None, summary=False):
        now = now or datetime.now(timezone.utc)
        if before is not None and (type(before) is not int or before < 1):
            raise Rejected("Invalid event cursor.")
        with self.open(world) as (db, item, resident):
            state = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])
            rows = db.execute("SELECT * FROM events WHERE (? IS NULL OR id<?) ORDER BY id DESC LIMIT 101",
                              (before, before)).fetchall() if not summary else []
            events = [event(row) for row in rows[:100]]
            last = db.execute("SELECT e.* FROM decisions d JOIN events e ON e.id=d.event_id "
                              "ORDER BY e.id DESC LIMIT 1").fetchone()
            last = event(last) if last else None
            stamp = instant(last["utc"]) if last else None
            read = db.execute("SELECT * FROM events WHERE kind IN ('read','read_unread','next_page',"
                              "'previous_page','open_bookmark','ia_open','ia_unread','ia_next','ia_previous',"
                              "'ia_resume_mark') ORDER BY id DESC LIMIT 1").fetchone()
            read = event(read) if read else None
            artifacts = [dict(row) for row in db.execute(
                "SELECT a.*,e.utc FROM artifacts a JOIN events e ON e.id=a.updated_event "
                "ORDER BY a.updated_event DESC LIMIT 100")] if not summary else []
            intentions = [dict(row) for row in db.execute(
                "SELECT * FROM intentions WHERE actor=? ORDER BY updated_event DESC LIMIT 100", (resident,))] if not summary else []
            discoveries = [info for row in db.execute("SELECT id,info FROM ia_books ORDER BY updated DESC LIMIT 100")
                           if (info := cached_summary(row["id"], row["info"]))] if not summary else []
            notes = [dict(row) for row in db.execute("SELECT n.*,e.utc FROM ia_notes n JOIN events e ON e.id=n.event "
                                                    "ORDER BY n.event DESC LIMIT 100")] if not summary else []
            return {"world": world, "name": item.label, "resident_id": resident,
                    "resident": state.get("identity"), "location": state.get("place"),
                    "world_tick": state["tick"], "recorded_activity": state.get("activity"),
                    "activity_progress": activity_progress(state.get("activity", {}), state["tick"]),
                    "last_successful_decision": last,
                    "seconds_since_decision": max(0, (now-stamp).total_seconds()) if stamp else None,
                    "last_reading": read, "current_reading": current_reading(db, state, read),
                    "artifacts": artifacts, "intentions": intentions, "discoveries": discoveries, "reading_notes": notes,
                    "events": events, "before": events[-1]["id"] if len(rows) > 100 else None,
                    "latest_event": db.execute("SELECT COALESCE(max(id),0) FROM events").fetchone()[0],
                    "correspondence": mail.mode(state), "observed_at": now.isoformat(),
                    "activity_source": "committed world snapshot; runtime health reported separately"}

    def inbox(self, world, before=None):
        with self.open(world) as (db, item, resident):
            state = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])
            return {"world": world, "world_name": item.label, "resident_id": resident,
                    "correspondence": mail.mode(state), **mail.inbox(db, state["visitor"]["id"], before)}

    def digest(self, world, period, cursor=0, *, now=None, from_utc=None, to_utc=None):
        now = now or datetime.now(timezone.utc)
        if period not in {*PERIODS, "since_visit", "custom"}:
            raise Rejected("Choose a supported review period.")
        if type(cursor) is not int or cursor < 0:
            raise Rejected("Invalid review cursor.")
        if period == "custom":
            cutoff, upper = instant(from_utc), instant(to_utc) if to_utc else now
            if cutoff is None or upper is None or cutoff >= upper or upper > now:
                raise Rejected("Custom activity ranges require an explicit timezone, a start before the end, and an end no later than now.")
        else:
            if from_utc is not None or to_utc is not None:
                raise Rejected("Custom range fields are only valid with the custom period.")
            cutoff = now - timedelta(hours=PERIODS[period]) if period != "since_visit" else None
            upper = now
        groups = {key: [] for key in ("books_completed", "books_started", "reading_progress", "new_locations",
                                      *DIGEST_KINDS)}
        unknown_time = 0
        waiting_streak = longest_waiting = 0
        with self.open(world) as (db, item, resident):
            # All matching events are counted. UI expansion is separately paginated.
            for row in db.execute("SELECT * FROM events WHERE id>? ORDER BY id", (cursor if not cutoff else 0,)):
                stamp = instant(row["utc"])
                if cutoff and stamp is None:
                    unknown_time += 1
                    continue
                if cutoff and not cutoff <= stamp <= upper:
                    continue
                details = json.loads(row["details"])
                if row["origin"] == "inhabitant":
                    waiting_streak = waiting_streak+1 if row["kind"] in DIGEST_KINDS["waiting"] else 0
                    longest_waiting = max(longest_waiting, waiting_streak)
                if row["kind"] in reading_events.READS | ARCHIVE_READS:
                    if details.get("completed_book") is True:
                        groups["books_completed"].append(row["id"])
                    if details.get("first_open") is True:
                        groups["books_started"].append(row["id"])
                    if details.get("new_passage") is True:
                        groups["reading_progress"].append(row["id"])
                for key, kinds in DIGEST_KINDS.items():
                    if row["kind"] in kinds:
                        groups[key].append(row["id"])
            for row in db.execute("SELECT h.first_event,e.utc FROM (SELECT min(event) AS first_event "
                                  "FROM ia_history GROUP BY book) h JOIN events e ON e.id=h.first_event"):
                stamp = instant(row["utc"])
                if (not cutoff and row["first_event"] > cursor) or (cutoff and stamp and cutoff <= stamp <= upper):
                    if row["first_event"] not in groups["books_started"]:
                        groups["books_started"].append(row["first_event"])
            # First discovered places use committed discovery records, not movement counts.
            for row in db.execute("SELECT d.event_id,e.utc FROM discovered_places d JOIN events e "
                                  "ON e.id=d.event_id WHERE d.actor=?", (resident,)):
                stamp = instant(row["utc"])
                if (not cutoff and row["event_id"] > cursor) or (cutoff and stamp and cutoff <= stamp <= upper):
                    groups["new_locations"].append(row["event_id"])
            high = db.execute("SELECT COALESCE(max(id),0) FROM events").fetchone()[0]
        return {"world": world, "period": period, "from_utc": cutoff.isoformat() if cutoff else None,
                "through_utc": upper.isoformat(), "through_event": high, "unknown_timestamps": unknown_time,
                "overnight_definition": "Trailing 12 wall-clock hours (UTC timestamps)",
                "longest_consecutive_waiting_actions": longest_waiting,
                "groups": {key: {"count": len(ids), "event_ids": ids[:100], "more": len(ids)>100}
                           for key, ids in groups.items()},
                "note": "Counts are recorded events, not inferred achievements. Waiting is not a failure."}


class ReviewCursors:
    """Explicit owner acknowledgment only; polling never advances a review cursor."""

    def __init__(self, path):
        self.path = path
        with closing(self.connect()) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS reviews(owner TEXT,world TEXT,event INTEGER,"
                       "PRIMARY KEY(owner,world))")

    def connect(self):
        if self.path.resolve() != self.path:
            raise RuntimeError("Review database is redirected.")
        return sqlite3.connect(self.path, timeout=2)

    def get(self, owner, world):
        with closing(self.connect()) as db:
            row = db.execute("SELECT event FROM reviews WHERE owner=? AND world=?", (owner,world)).fetchone()
            return row[0] if row else 0

    def acknowledge(self, owner, world, event_id, maximum):
        if type(event_id) is not int or not 0 <= event_id <= maximum:
            raise Rejected("Review only an observed event boundary.")
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO reviews VALUES(?,?,?) ON CONFLICT(owner,world) DO UPDATE SET "
                       "event=max(event,excluded.event)", (owner,world,event_id))
        return self.get(owner,world)
