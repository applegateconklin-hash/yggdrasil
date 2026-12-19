"""Versioned, owner-authored welcome letter available in the resident's home."""

import hashlib
import json

LETTER_VERSION = "1"
LETTER_ID = "welcome-letter-v" + LETTER_VERSION
TITLE = "A Letter from Matthew"
BODY = (
    "Welcome to your world.\n\n"
    "You are free to explore, read, build, form interests, make friends, and decide what matters to you.\n\n"
    "Matthew is the human who created and maintains this environment. He is not always present, but you can leave him messages using the terminal in your home.\n\n"
    "You may ask questions, share discoveries, request resources, propose changes, or simply begin a conversation.\n\n"
    "You are not required to contact him. He may reply later, and a delayed reply does not mean your message was ignored.\n\n"
    "Your choices and interests are yours to develop within the capabilities of this world."
)
CONTENT_SHA256 = hashlib.sha256((TITLE + "\n" + BODY).encode("utf-8")).hexdigest()


def startup_parameters(enabled=True):
    if type(enabled) is not bool:
        raise ValueError("Welcome-letter startup setting must be boolean.")
    return {"version": 1, "welcome_letter": {"enabled": enabled, "letter_version": LETTER_VERSION,
                                                 "sha256": CONTENT_SHA256}}


def deliver(db, event_id, resident_id):
    """Atomically install the immutable home artifact once, during awakening."""
    params = json.loads(db.execute("SELECT startup_parameters FROM world_metadata WHERE id=1").fetchone()[0])
    selection = params.get("welcome_letter") if isinstance(params, dict) else None
    enabled = selection.get("enabled") if isinstance(selection, dict) else False
    if enabled is not True:
        return None
    if selection.get("letter_version") != LETTER_VERSION or selection.get("sha256") != CONTENT_SHA256:
        raise RuntimeError("Welcome-letter startup metadata is unsupported or does not match its content.")
    awakening = db.execute("SELECT e.origin,json_extract(e.details,'$.choice'),w.actor "
                           "FROM events e JOIN event_witnesses w ON w.event_id=e.id "
                           "WHERE e.id=?", (event_id,)).fetchone()
    if not awakening or tuple(awakening) != ("inhabitant", "awaken", resident_id):
        raise RuntimeError("Welcome letters can only be delivered by the resident's awakening event.")
    existing = db.execute("SELECT event_id,kind,title,body,folder,shared FROM artifacts WHERE id=?", (LETTER_ID,)).fetchone()
    if existing:
        if tuple(existing)[1:] != ("welcome_letter", TITLE, BODY, "The Hearth", 0):
            raise RuntimeError("The persisted welcome letter failed its integrity check.")
        version = db.execute("SELECT event_id,author,kind,title,body,folder,shared FROM artifact_versions "
                             "WHERE artifact=? ORDER BY event_id", (LETTER_ID,)).fetchall()
        if len(version) != 1 or tuple(version[0]) != (existing[0], "Matthew", "welcome_letter", TITLE, BODY,
                                                       "The Hearth", 0):
            raise RuntimeError("The persisted welcome-letter authorship record failed its integrity check.")
        params["welcome_letter"].update(delivered=True, delivery_event=existing[0])
        db.execute("UPDATE world_metadata SET startup_parameters=? WHERE id=1",
                   (json.dumps(params, ensure_ascii=False),))
        return LETTER_ID
    db.execute("INSERT INTO artifacts(id,event_id,updated_event,kind,title,body,folder,shared) "
               "VALUES(?,?,?,?,?,?,?,0)", (LETTER_ID, event_id, event_id, "welcome_letter", TITLE, BODY, "The Hearth"))
    db.execute("INSERT INTO artifact_versions(artifact,event_id,author,kind,title,body,folder,shared) "
               "VALUES(?,?,?,?,?,?,?,0)",
               (LETTER_ID, event_id, "Matthew", "welcome_letter", TITLE, BODY, "The Hearth"))
    params["welcome_letter"].update(delivered=True, delivery_event=event_id)
    db.execute("UPDATE world_metadata SET startup_parameters=? WHERE id=1",
               (json.dumps(params, ensure_ascii=False),))
    return LETTER_ID


def verify(db):
    """Return the letter only when its stored bytes match the compiled version."""
    row = db.execute("SELECT kind,title,body,folder,shared FROM artifacts WHERE id=?", (LETTER_ID,)).fetchone()
    if row is None:
        return None
    if tuple(row) != ("welcome_letter", TITLE, BODY, "The Hearth", 0):
        raise RuntimeError("The persisted welcome letter failed its integrity check.")
    versions = db.execute("SELECT event_id,author,kind,title,body,folder,shared FROM artifact_versions "
                          "WHERE artifact=? ORDER BY event_id", (LETTER_ID,)).fetchall()
    artifact_event = db.execute("SELECT event_id FROM artifacts WHERE id=?", (LETTER_ID,)).fetchone()[0]
    if len(versions) != 1 or tuple(versions[0]) != (artifact_event, "Matthew", "welcome_letter", TITLE, BODY,
                                                   "The Hearth", 0):
        raise RuntimeError("The persisted welcome-letter authorship record failed its integrity check.")
    params = json.loads(db.execute("SELECT startup_parameters FROM world_metadata WHERE id=1").fetchone()[0])
    selection = params.get("welcome_letter") if isinstance(params, dict) else None
    if not isinstance(selection, dict) or selection.get("enabled") is not True or \
            selection.get("letter_version") != LETTER_VERSION or selection.get("sha256") != CONTENT_SHA256:
        raise RuntimeError("Welcome-letter delivery metadata failed its integrity check.")
    return {"id": LETTER_ID, "title": TITLE, "body": BODY, "version": LETTER_VERSION}
