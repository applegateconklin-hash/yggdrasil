"""Read-only Personal Archive projections over authored and historical records."""

from contextlib import closing
import re
import sqlite3

from .actions import Rejected


SECTIONS = {
    "writings": """
        SELECT a.updated_event AS cursor, a.id, a.kind, a.title, a.body,
            e.utc AS recorded_at, a.event_id, a.folder AS note
        FROM artifacts a JOIN events e ON e.id=a.updated_event
    """,
    "versions": """
        SELECT v.event_id AS cursor, CAST(v.event_id AS TEXT) AS id, v.kind, v.title, v.body,
            e.utc AS recorded_at, v.event_id, v.artifact AS note
        FROM artifact_versions v JOIN events e ON e.id=v.event_id
    """,
    "memories": """
        SELECT m.id AS cursor, CAST(m.id AS TEXT) AS id, m.kind,
            COALESCE(e.summary, m.kind) AS title, m.content AS body,
            e.utc AS recorded_at, e.id AS event_id, e.origin AS note
        FROM memories m JOIN events e ON e.id=m.event_id
    """,
    "profile": """
        SELECT p.event_id AS cursor, CAST(p.event_id AS TEXT) AS id,
            p.category AS kind, p.title, p.body, e.utc AS recorded_at,
            p.event_id, CAST(p.evidence AS TEXT) AS note
        FROM profile_history p JOIN events e ON e.id=p.event_id
    """,
    "life": """
        SELECT e.id AS cursor, CAST(e.id AS TEXT) AS id, e.kind, e.summary AS title,
            e.summary AS body, e.utc AS recorded_at, e.id AS event_id, e.origin AS note
        FROM events e WHERE e.origin IN ('inhabitant','world','visitor')
    """,
}

MAX_PAGE = 24


def archive_connection(store):
    db = sqlite3.connect(store.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.25)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    db.create_function("fold", 1, lambda value: value.casefold() if isinstance(value, str) else "")
    return db


def browse(store, section, *, query="", before=None, category="", after_utc="", before_utc=""):
    if section not in SECTIONS:
        raise Rejected("Unknown archive section.")
    if not isinstance(query, str) or len(query) > 140 or "\x00" in query:
        raise Rejected("Search text must fit within 140 characters.")
    if not isinstance(category, str) or (category and not re.fullmatch(r"[a-z_-]{1,32}", category)):
        raise Rejected("Invalid archive category.")
    if before is not None and (type(before) is not int or not 0 < before < 2**63):
        raise Rejected("Invalid archive cursor.")
    for date in (after_utc, before_utc):
        if date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            raise Rejected("Use calendar dates in YYYY-MM-DD format.")
    filters = []
    values = []
    for predicate, value in (("cursor < ?", before), ("kind = ?", category), ("recorded_at >= ?", after_utc),
                             ("substr(recorded_at, 1, 10) <= ?", before_utc)):
        if value:
            filters.append(predicate)
            values.append(value)
    if query.strip():
        filters.append("(instr(fold(title), ?) > 0 OR instr(fold(body), ?) > 0)")
        values.extend([query.strip().casefold()] * 2)
    where = " WHERE " + " AND ".join(filters) if filters else ""
    sql = ("SELECT cursor, id, kind, title, substr(body, 1, 240) AS excerpt, recorded_at, event_id, note "
           f"FROM ({SECTIONS[section]}){where} ORDER BY cursor DESC LIMIT ?")
    with closing(archive_connection(store)) as db:
        rows = [dict(row) for row in db.execute(sql, (*values, MAX_PAGE + 1))]
    return {"items": rows[:MAX_PAGE], "next": rows[MAX_PAGE - 1]["cursor"] if len(rows) > MAX_PAGE else None}


def detail(store, section, identifier):
    if section not in SECTIONS:
        raise Rejected("Unknown archive section.")
    pattern = r"(?:creation-|draft-)[0-9]{1,18}" if section == "writings" else r"[0-9]{1,18}"
    if not isinstance(identifier, str) or not re.fullmatch(pattern, identifier):
        raise Rejected("Invalid archive record identifier.")
    with closing(archive_connection(store)) as db:
        row = db.execute(f"SELECT * FROM ({SECTIONS[section]}) WHERE id=? LIMIT 1", (identifier,)).fetchone()
    return dict(row) if row else None
