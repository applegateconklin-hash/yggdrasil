"""Source-linked progress and compact facts for autonomous decisions."""

import json
from collections import Counter


INTENTION_STATUSES = ("active", "paused", "completed", "abandoned")
INTENTION_PAGE = 4
LOCAL_READS = {"read", "read_unread", "next_page", "previous_page", "open_bookmark"}


def initialize(db):
    db.execute("""CREATE TABLE local_passages (
        actor TEXT NOT NULL REFERENCES actors(id), resource TEXT NOT NULL, page INTEGER NOT NULL,
        first_event INTEGER NOT NULL REFERENCES events(id), PRIMARY KEY(actor, resource, page)
    )""")
    db.execute("""CREATE TABLE intentions (
        id INTEGER PRIMARY KEY REFERENCES events(id), actor TEXT NOT NULL REFERENCES actors(id),
        title TEXT NOT NULL, note TEXT NOT NULL, status TEXT NOT NULL
            CHECK(status IN ('active','paused','completed','abandoned')),
        link TEXT NOT NULL, updated_event INTEGER NOT NULL REFERENCES events(id)
    )""")
    db.execute("CREATE INDEX intentions_by_actor ON intentions(actor, updated_event DESC)")
    db.execute("CREATE INDEX ia_history_by_passage ON ia_history(book, page)")


def first_unlogged(pages, recorded):
    return next((page for page in range(pages) if page not in recorded), None)


def local_progress(db, actor, resource, sections):
    resume = db.execute("SELECT page FROM reading_progress WHERE actor=? AND resource=?",
                        (actor, resource)).fetchone()
    logged = {row[0] for row in db.execute("SELECT page FROM local_passages WHERE actor=? AND resource=?",
                                          (actor, resource))}
    return resume[0] if resume else None, first_unlogged(sections, logged)


def intention_page(db, actor, offset):
    return db.execute(
        "SELECT id,title,note,status,link,updated_event FROM intentions WHERE actor=? "
        "ORDER BY updated_event DESC LIMIT ? OFFSET ?", (actor, INTENTION_PAGE, offset)).fetchall()


def project_progress(db, actor, link):
    source, _, key = link.partition(":")
    if source == "artifact":
        row = db.execute("SELECT kind,updated_event FROM artifacts WHERE id=?", (key,)).fetchone()
        return {"kind": row[0], "event_id": row[1]} if row else None
    if source == "book":
        row = db.execute("SELECT page,updated_event FROM reading_progress WHERE actor=? AND resource=?",
                         (actor, key)).fetchone()
        return {"saved_page": row[0] + 1, "event_id": row[1]} if row else None
    if source == "archive":
        row = db.execute("SELECT page,event FROM ia_history WHERE book=? ORDER BY event DESC LIMIT 1",
                         (key,)).fetchone()
        return {"last_read_page": row[0] + 1, "event_id": row[1]} if row else None
    return None


def intentions(db, actor, offset):
    return [{"id": row["id"], "title": row["title"][:100], "note": row["note"][:200],
             "status": row["status"], "link": row["link"], "event_id": row["updated_event"],
             "progress": project_progress(db, actor, row["link"])}
            for row in intention_page(db, actor, offset)]


def action_category(choice):
    kind = choice.partition(":")[0]
    if kind.startswith("ia_") or kind in LOCAL_READS | {"browse", "search", "catalog_next", "bookmark"}:
        return "knowledge"
    if kind.startswith("intent_") or kind in {"profile", "remember", "awaken"}:
        return "continuity"
    if kind in {"reflect", "write", "draft", "revise", "finish_draft", "reading_note", "craft", "make", "proposal"}:
        return "creation"
    if kind in {"move", "inspect", "observe", "observe_wildlife", "collect", "plant", "tend", "place_piece", "read_note"}:
        return "environment"
    if kind.startswith("mail_") or kind in {"speak", "reply", "farewell", "adopt", "meet_companion", "name_companion",
                                           "gift_piece", "accept_gift"}:
        return "company"
    if kind in {"idle", "rest"}:
        return "rest"
    return "tools"


def recent_outcomes(db, actor):
    rows = db.execute(
        "SELECT e.id,e.kind,e.summary,e.details FROM events e "
        "JOIN event_witnesses w ON w.event_id=e.id WHERE w.actor=? AND "
        "(e.origin='inhabitant' OR (e.origin='world' AND e.kind='resident_arrived')) ORDER BY e.id DESC LIMIT 12",
        (actor,)).fetchall()
    groups, repeated = {}, Counter()
    for row in rows:
        details = json.loads(row["details"])
        choice = details.get("choice", row["kind"])
        # Historical local reads lack page receipts. Do not infer a duplicate passage.
        key = (choice, details.get("page")) if choice.partition(":")[0] not in LOCAL_READS or "page" in details else (
            choice, row["id"])
        repeated[key] += 1
        if key not in groups:
            summary = "A private journal entry was saved." if row["kind"] == "reflect" else row["summary"][:130]
            groups[key] = {"event_id": row["id"], "action": choice, "outcome": summary}
            for field in ("page", "place", "new_passage", "intent_status", "catalog_result"):
                if field in details:
                    groups[key][field] = details[field]
            if row["kind"] in {"ia_search", "ia_more", "ia_inspect", "ia_fetch"}:
                receipt = db.execute(
                    "SELECT id,kind,json_extract(details,'$.changed') FROM events "
                    "WHERE id>? AND kind IN ('archive_result','archive_unavailable') "
                    "AND json_extract(details,'$.request_event')=? ORDER BY id DESC LIMIT 1",
                    (row["id"], row["id"])).fetchone()
                if receipt:
                    groups[key]["receipt"] = {"event_id": receipt[0], "status": receipt[1],
                                               "results_changed": None if receipt[2] is None else bool(receipt[2])}
    result = [value | {"recent_count": repeated[key]} for key, value in list(groups.items())[:8]]
    if rows and rows[0]["kind"] == "reflect":
        streak, _ = reflection_run(db, actor)
        for item in result:
            if item["action"] == "reflect":
                item["recent_count"] = streak
                break
    return result


def reflection_run(db, actor):
    """Count the actual uninterrupted resident journal run, not a recent-page sample."""
    previous = db.execute(
        "SELECT e.id,e.kind,e.summary FROM events e JOIN event_witnesses w ON w.event_id=e.id "
        "WHERE w.actor=? AND e.origin='inhabitant' AND e.kind!='reflect' ORDER BY e.id DESC LIMIT 1",
        (actor,)).fetchone()
    after = previous["id"] if previous else 0
    count = db.execute(
        "SELECT count(*) FROM events e JOIN event_witnesses w ON w.event_id=e.id "
        "WHERE w.actor=? AND e.origin='inhabitant' AND e.kind='reflect' AND e.id>?",
        (actor, after)).fetchone()[0]
    return count, ({"event_id": previous["id"], "action": previous["kind"],
                    "outcome": previous["summary"][:110]} if previous else None)


def activity_summary(db, actor, archive, plans, scene_changed):
    """Bounded facts about committed activity; this never writes identity or preferences."""
    streak, different = reflection_run(db, actor)
    rows = db.execute(
        "SELECT e.id,e.kind,e.details FROM events e JOIN event_witnesses w ON w.event_id=e.id "
        "WHERE w.actor=? AND e.origin='inhabitant' ORDER BY e.id DESC LIMIT 64", (actor,)).fetchall()
    readings = {}
    for row in rows:
        details = json.loads(row["details"])
        if details.get("new_passage") is not True:
            continue
        choice = details.get("choice", "")
        kind, _, key = choice.partition(":")
        if kind not in LOCAL_READS or not key:
            continue
        book = archive.read(key)
        if not book:
            continue
        subject = book.get("subject", "")
        if not subject:
            continue
        item = readings.setdefault(subject, {"subject": subject[:60], "new_pages": 0,
                                             "last_event": row["id"]})
        item["new_pages"] += 1
    active = [plan for plan in plans if plan["status"] == "active"]
    return {
        "consecutive_reflections": streak,
        "last_different_action": different,
        "local_scene_changed": bool(scene_changed),
        "recent_subject_engagement": sorted(readings.values(), key=lambda item: (-item["new_pages"], item["subject"]))[:3],
        "active_intentions": len(active),
        "latest_intention_progress_event": max((plan["progress"]["event_id"] for plan in active
                                                  if plan["progress"]), default=None),
    }
