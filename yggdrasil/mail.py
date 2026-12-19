"""Durable correspondence, separate from physical visits and conversation."""

from datetime import datetime, timedelta, timezone
import re


KINDS = ("note", "question", "share", "request", "suggestion", "invitation")
SEND_LIMIT = 8
RATE_WINDOW = timedelta(hours=1)
KEY = re.compile(r"[A-Za-z0-9_-]{8,80}", re.ASCII)


class MailRejected(ValueError):
    pass


MODES = ("disabled", "home_terminal", "portable")


def mode(state):
    value = state["config"].get("correspondence", "home_terminal")
    if value not in MODES:
        raise MailRejected("Unsupported correspondence availability setting.")
    return value


def available(state):
    value = mode(state)
    return value == "portable" or (value == "home_terminal" and state["place"] == "home")


def initialize(db):
    db.execute("""CREATE TABLE mail (
        id INTEGER PRIMARY KEY, event_id INTEGER NOT NULL REFERENCES events(id), sender TEXT NOT NULL,
        recipient TEXT NOT NULL, thread INTEGER REFERENCES mail(id), reply_to INTEGER REFERENCES mail(id),
        kind TEXT NOT NULL, body TEXT NOT NULL, artifact TEXT REFERENCES artifacts(id),
        sent TEXT NOT NULL, received TEXT, request_key TEXT NOT NULL, notified TEXT,
        UNIQUE(sender, request_key)
    )""")
    db.execute("CREATE INDEX mail_rate ON mail(sender,sent)")
    db.execute("CREATE INDEX mail_inbox ON mail(recipient,received,id)")
    db.execute("""CREATE TABLE mail_preferences (
        id INTEGER PRIMARY KEY CHECK(id=1), notices INTEGER NOT NULL, quiet_start INTEGER NOT NULL,
        quiet_end INTEGER NOT NULL
    )""")
    db.execute("INSERT INTO mail_preferences VALUES (1,0,1320,420)")


def normalize(body, kind, request_key, reply=None, artifact=None):
    if (not isinstance(body, str) or not body.strip() or len(body) > 1800
            or "\x00" in body or any(0xD800 <= ord(char) <= 0xDFFF for char in body)):
        raise MailRejected("Write a message between 1 and 1,800 characters.")
    if kind not in KINDS:
        raise MailRejected("Choose a supported correspondence category.")
    if not isinstance(request_key, str) or not KEY.fullmatch(request_key):
        raise MailRejected("Invalid message request identifier.")
    if reply is not None and (type(reply) is not int or not 1 <= reply < 2**63):
        raise MailRejected("Invalid reply identifier.")
    if artifact is not None and (
        kind != "share" or not isinstance(artifact, str) or len(artifact) > 80
    ):
        raise MailRejected("Only a share message can carry a shared artifact reference.")
    return body.strip()


def prepared(db, *, sender, recipient, body, kind, key, reply=None, artifact=None, now=None):
    body = normalize(body, kind, key, reply, artifact)
    previous = db.execute("SELECT id, recipient, thread, reply_to, kind, body, artifact FROM mail "
                          "WHERE sender=? AND request_key=?", (sender, key)).fetchone()
    if previous:
        if tuple(previous)[3:] != (reply, kind, body, artifact) or previous["recipient"] != recipient:
            raise MailRejected("This request identifier already belongs to another message.")
        return previous["id"], body, None

    now = now or datetime.now(timezone.utc)
    cutoff = (now - RATE_WINDOW).isoformat(timespec="milliseconds")
    if db.execute("SELECT count(*) FROM mail WHERE sender=? AND sent>=?", (sender, cutoff)).fetchone()[0] >= SEND_LIMIT:
        raise MailRejected("The hourly mail limit was reached. Try again later.")
    if artifact is not None and not db.execute("SELECT 1 FROM artifacts WHERE id=? AND shared=1", (artifact,)).fetchone():
        raise MailRejected("Only a currently shared artifact can be attached.")
    thread = None
    if reply is not None:
        parent = db.execute("SELECT sender,recipient,thread FROM mail WHERE id=?", (reply,)).fetchone()
        if not parent or {parent["sender"], parent["recipient"]} != {sender, recipient}:
            raise MailRejected("The message cannot be used in this thread.")
        thread = parent["thread"]
    return None, body, thread


def insert(db, *, event, sender, recipient, body, kind, key, sent, reply=None, thread=None, artifact=None):
    record = db.execute(
        "INSERT INTO mail(event_id,sender,recipient,thread,reply_to,kind,body,artifact,sent,request_key) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)", (event, sender, recipient, thread, reply, kind, body, artifact, sent, key)
    ).lastrowid
    if thread is None:
        db.execute("UPDATE mail SET thread=? WHERE id=?", (record, record))
    return record


def inbox(db, participant, before=None):
    cursor = "AND m.id<?" if before is not None else ""
    parameters = (participant, participant) if before is None else (participant, participant, before)
    records = db.execute(
        """SELECT m.id,m.sender,m.recipient,m.thread,m.reply_to,m.kind,m.body,m.sent,m.received,
           CASE WHEN a.shared=1 THEN a.id END AS artifact,
           CASE WHEN a.shared=1 THEN a.title END AS artifact_title
           FROM mail m LEFT JOIN artifacts a ON a.id=m.artifact
           WHERE (m.sender=? OR m.recipient=?) """ + cursor + " ORDER BY m.id DESC LIMIT 49",
        parameters
    ).fetchall()
    return {
        "items": [dict(row) for row in reversed(records[:48])],
        "before": records[47]["id"] if len(records) > 48 else None,
        "unread": unread(db, participant), "preferences": preferences(db),
    }


def unread(db, participant):
    return db.execute("SELECT count(*) FROM mail WHERE recipient=? AND received IS NULL", (participant,)).fetchone()[0]


def preferences(db):
    return dict(db.execute("SELECT notices,quiet_start,quiet_end FROM mail_preferences WHERE id=1").fetchone())


def change_preferences(db, values):
    if set(values) != {"notices", "quiet_start", "quiet_end"} or type(values["notices"]) is not bool or any(
        type(values[field]) is not int or not 0 <= values[field] <= 1439 for field in ("quiet_start", "quiet_end")
    ):
        raise MailRejected("Choose valid foreground notice settings and quiet hours.")
    db.execute("UPDATE mail_preferences SET notices=?,quiet_start=?,quiet_end=? WHERE id=1",
               (values["notices"], values["quiet_start"], values["quiet_end"]))


def read(db, participant, record, time):
    if type(record) is not int or not 1 <= record < 2**63:
        raise MailRejected("Invalid message identifier.")
    return db.execute(
        "UPDATE mail SET received=COALESCE(received,?) WHERE id=? AND recipient=? RETURNING id",
        (time, record, participant)
    ).fetchone()


def claim_notice(db, participant, *, now=None):
    now = now or datetime.now().astimezone()
    ltime = now.hour * 60 + now.minute
    settings = preferences(db)
    start, end = settings["quiet_start"], settings["quiet_end"]
    quiet = start <= ltime < end if start <= end else ltime >= start or ltime < end
    if not settings["notices"] or quiet:
        return None
    item = db.execute(
        "SELECT id FROM mail WHERE recipient=? AND received IS NULL AND notified IS NULL ORDER BY id DESC LIMIT 1",
        (participant,)
    ).fetchone()
    if item is None:
        return None
    db.execute("UPDATE mail SET notified=? WHERE recipient=? AND received IS NULL AND id<=?",
               (now.isoformat(), participant, item[0]))
    return {"id": item[0], "unread": unread(db, participant)}
