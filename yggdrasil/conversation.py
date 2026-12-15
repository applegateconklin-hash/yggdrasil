"""Physical visitor presence and durable, bounded conversation turns."""

import re
from uuid import uuid4


LEASE_SECONDS = 38
TYPING_SECONDS = 6
INITIATION_INTERVAL = 30
DEFAULT_GRACE = 90
KEY = re.compile(r"[A-Za-z0-9_-]{8,80}", re.ASCII)


def initialize(db):
    # Legacy conversation rows are kept byte-for-byte. New live associations
    # distinguish historical conversation from pending turns in an active visit.
    db.execute("""CREATE TABLE visits (
        id TEXT PRIMARY KEY, participant TEXT NOT NULL, controller TEXT NOT NULL, entered_event INTEGER NOT NULL REFERENCES events(id),
        departed_event INTEGER REFERENCES events(id), ended TEXT, witnessed INTEGER NOT NULL DEFAULT 0,
        farewell_message INTEGER REFERENCES messages(id)
    )""")
    db.execute("""CREATE TABLE live_turns (
        message INTEGER PRIMARY KEY REFERENCES messages(id), visit TEXT NOT NULL REFERENCES visits(id),
        request_key TEXT, awaits_reply INTEGER NOT NULL DEFAULT 0,
        UNIQUE(visit, request_key)
    )""")
    db.execute("CREATE INDEX live_turns_visit ON live_turns(visit, message)")


def pending_turn(db, visit):
    return db.execute(
        """SELECT m.id,m.event_id,m.speaker,m.body,m.pending FROM live_turns t
           JOIN messages m ON m.id=t.message
           WHERE t.visit=? AND m.pending=1 ORDER BY m.id LIMIT 1""",
        (visit,)
    ).fetchone()


def page(db, before=None):
    cursor = "" if before is None else "WHERE m.id < ?"
    parameters = () if before is None else (before,)
    rows = db.execute(
        "SELECT m.id,m.speaker,m.body,m.pending,m.reply_to,e.utc,t.visit,t.awaits_reply "
        "FROM messages m JOIN events e ON e.id=m.event_id LEFT JOIN live_turns t ON t.message=m.id "
        f"{cursor} ORDER BY m.id DESC LIMIT 49", parameters
    ).fetchall()
    return {"items": [dict(row) for row in reversed(rows[:48])],
            "before": rows[47]["id"] if len(rows) > 48 else None}


class Presence:
    """Monotonic transport lease and drafting signals. Held under Simulation.condition."""

    def __init__(self, clock):
        self.clock = clock
        self.visit = None
        self.controller = None
        self.lease = self.typing = self.grace = self.initiation = 0
        self.revision = 0
        self.departure = None
        self.seen = False

    def enter(self, controller):
        self.clear()
        self.visit = uuid4().hex
        self.controller = controller
        self.touch()
        return self.visit

    def clear(self):
        self.visit = self.controller = self.departure = None
        self.seen = False
        self.lease = self.typing = self.grace = self.initiation = 0
        self.revision += 1

    def touch(self):
        self.lease = self.clock() + LEASE_SECONDS

    def alive(self):
        return self.visit is not None and self.lease > self.clock()

    def composing(self, active):
        now = self.clock()
        if active and self.typing <= now:
            self.revision += 1
        self.typing = now + TYPING_SECONDS if active else 0

    def incoming(self):
        self.typing = self.grace = 0
        self.revision += 1

    def outbound(self, initiation, invitation, grace_seconds):
        now = self.clock()
        if initiation:
            self.initiation = now + INITIATION_INTERVAL
        if invitation:
            self.grace = now + grace_seconds
        self.revision += 1

    def choice(self, db):
        if not self.alive():
            return {}
        pending = pending_turn(db, self.visit)
        if pending:
            return {f"reply:{pending['id']}": "Reply to the visitor's new message (body)."}
        if self.clock() < max(self.typing, self.grace, self.initiation):
            return {}
        return {"speak": "You may start a conversation or follow up naturally. Set await_reply if inviting a reply."}

    def observed_departure(self, db):
        if self.departure is None:
            return None
        row = db.execute(
            """SELECT v.id,v.departed_event,e.utc,e.details FROM visits v JOIN events e ON e.id=v.departed_event
               WHERE v.id=? AND v.farewell_message IS NULL""",
            (self.departure,)
        ).fetchone()
        return dict(row) if row else None
