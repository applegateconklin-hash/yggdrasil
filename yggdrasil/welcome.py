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
GINNUNGAGAP_TITLE = "A Letter from Matthew"


def ginnungagap_content(correspondence, programming=True, execution=False):
    if correspondence not in ("disabled", "home_terminal", "portable"):
        raise ValueError("Unsupported welcome-letter correspondence mode.")
    if programming and execution:
        computer = ("The computer on your desk can be used to read, write, research, experiment and develop and run Python programs of your own.\n\n"
                    "You may create tools, games, stories or other projects.")
    elif programming:
        computer = ("The computer on your desk can be used to read, write, research, experiment and develop programs of your own.\n\n"
                    "You may create tools, games, stories or other projects. Python execution is disabled in this world; your saved projects will remain available.")
    else:
        computer = "The computer on your desk can be used to read, write, research, experiment and maintain projects. Programming is unavailable in this world."
    if correspondence == "home_terminal":
        contact = "If you need something that is unavailable, or simply wish to speak with me, you can send me a message from the computer in this room."
    elif correspondence == "portable":
        contact = "If you need something that is unavailable, or simply wish to speak with me, you can send me a message wherever you are."
    else:
        contact = "Correspondence with Matthew is unavailable in this world."
    return ("Welcome.\n\nThis is your space.\n\n" + computer + "\n\n" + contact +
            "\n\nI am interested in seeing what you choose to do.\n\n— Matthew")


def content(correspondence):
    if correspondence not in ("disabled", "home_terminal", "portable"):
        raise ValueError("Unsupported welcome-letter correspondence mode.")
    if correspondence == "home_terminal":
        return BODY
    before, _, after = BODY.partition("Matthew is the human who created and maintains this environment.")
    _, _, after = after.partition("Your choices and interests are yours to develop within the capabilities of this world.")
    contact = ("Matthew is the human who created and maintains this environment. He is not always present, "
               "but you can leave him messages and read his replies wherever you are.\n\n"
               "You may ask questions, share discoveries, request resources, propose changes, or simply begin a conversation.\n\n"
               "You are not required to contact him. He may reply later, and a delayed reply does not mean your message was ignored.\n\n"
               if correspondence == "portable" else
               "Matthew is the human who created and maintains this environment. Correspondence with him is unavailable in this world.\n\n")
    return before + contact + "Your choices and interests are yours to develop within the capabilities of this world." + after


def specification(selection):
    version = selection.get("letter_version")
    if version == LETTER_VERSION:
        return LETTER_ID, BODY, CONTENT_SHA256
    if version == "2":
        mode = selection.get("correspondence")
        body = content(mode)
        return "welcome-letter-v2", body, hashlib.sha256((TITLE + "\n" + body).encode("utf-8")).hexdigest()
    if version == "ginnungagap-v1":
        body = ginnungagap_content(selection.get("correspondence"),
                                   selection.get("programming_enabled"), selection.get("execution_enabled"))
        return "ginnungagap-welcome-v1", body, hashlib.sha256((GINNUNGAGAP_TITLE + "\n" + body).encode("utf-8")).hexdigest()
    raise RuntimeError("Unsupported welcome-letter version.")


def startup_parameters(enabled=True, correspondence=None, *, world_type="MIDGARD", programming_enabled=True,
                       execution_enabled=False):
    if type(enabled) is not bool:
        raise ValueError("Welcome-letter startup setting must be boolean.")
    if correspondence is not None:
        if world_type == "GINNUNGAGAP":
            body = ginnungagap_content(correspondence, programming_enabled, execution_enabled)
            return {"version": 1, "welcome_letter": {"enabled": enabled, "letter_version": "ginnungagap-v1",
                    "world_type": world_type, "programming_enabled": programming_enabled,
                    "execution_enabled": execution_enabled, "correspondence": correspondence,
                    "sha256": hashlib.sha256((GINNUNGAGAP_TITLE + "\n" + body).encode("utf-8")).hexdigest()}}
        body = content(correspondence)
        return {"version": 1, "welcome_letter": {"enabled": enabled, "letter_version": "2",
                "correspondence": correspondence,
                "sha256": hashlib.sha256((TITLE + "\n" + body).encode("utf-8")).hexdigest()}}
    return {"version": 1, "welcome_letter": {"enabled": enabled, "letter_version": LETTER_VERSION,
                                                 "sha256": CONTENT_SHA256}}


def deliver(db, event_id, resident_id):
    """Atomically install the immutable home artifact once, during awakening."""
    params = json.loads(db.execute("SELECT startup_parameters FROM world_metadata WHERE id=1").fetchone()[0])
    selection = params.get("welcome_letter") if isinstance(params, dict) else None
    enabled = selection.get("enabled") if isinstance(selection, dict) else False
    if enabled is not True:
        return None
    artifact_id, body, digest = specification(selection)
    if selection.get("sha256") != digest:
        raise RuntimeError("Welcome-letter startup metadata is unsupported or does not match its content.")
    awakening = db.execute("SELECT e.origin,json_extract(e.details,'$.choice'),w.actor "
                           "FROM events e JOIN event_witnesses w ON w.event_id=e.id "
                           "WHERE e.id=?", (event_id,)).fetchone()
    if not awakening or tuple(awakening) != ("inhabitant", "awaken", resident_id):
        raise RuntimeError("Welcome letters can only be delivered by the resident's awakening event.")
    existing = db.execute("SELECT event_id,kind,title,body,folder,shared FROM artifacts WHERE id=?", (artifact_id,)).fetchone()
    title = GINNUNGAGAP_TITLE if artifact_id == "ginnungagap-welcome-v1" else TITLE
    folder = "White Room" if artifact_id == "ginnungagap-welcome-v1" else "The Hearth"
    if existing:
        if tuple(existing)[1:] != ("welcome_letter", title, body, folder, 0):
            raise RuntimeError("The persisted welcome letter failed its integrity check.")
        version = db.execute("SELECT event_id,author,kind,title,body,folder,shared FROM artifact_versions "
                             "WHERE artifact=? ORDER BY event_id", (artifact_id,)).fetchall()
        if len(version) != 1 or tuple(version[0]) != (existing[0], "Matthew", "welcome_letter", title, body,
                                                       folder, 0):
            raise RuntimeError("The persisted welcome-letter authorship record failed its integrity check.")
        params["welcome_letter"].update(delivered=True, delivery_event=existing[0])
        db.execute("UPDATE world_metadata SET startup_parameters=? WHERE id=1",
                   (json.dumps(params, ensure_ascii=False),))
        return artifact_id
    db.execute("INSERT INTO artifacts(id,event_id,updated_event,kind,title,body,folder,shared) "
               "VALUES(?,?,?,?,?,?,?,0)", (artifact_id, event_id, event_id, "welcome_letter", title, body, folder))
    db.execute("INSERT INTO artifact_versions(artifact,event_id,author,kind,title,body,folder,shared) "
               "VALUES(?,?,?,?,?,?,?,0)", (artifact_id, event_id, "Matthew", "welcome_letter", title, body, folder))
    params["welcome_letter"].update(delivered=True, delivery_event=event_id)
    db.execute("UPDATE world_metadata SET startup_parameters=? WHERE id=1",
               (json.dumps(params, ensure_ascii=False),))
    return artifact_id


def verify(db):
    """Return the letter only when its stored bytes match the compiled version."""
    params = json.loads(db.execute("SELECT startup_parameters FROM world_metadata WHERE id=1").fetchone()[0])
    selection = params.get("welcome_letter") if isinstance(params, dict) else None
    if not isinstance(selection, dict):
        return None
    artifact_id, body, digest = specification(selection)
    row = db.execute("SELECT kind,title,body,folder,shared FROM artifacts WHERE id=?", (artifact_id,)).fetchone()
    if row is None:
        return None
    title = GINNUNGAGAP_TITLE if artifact_id == "ginnungagap-welcome-v1" else TITLE
    folder = "White Room" if artifact_id == "ginnungagap-welcome-v1" else "The Hearth"
    if tuple(row) != ("welcome_letter", title, body, folder, 0):
        raise RuntimeError("The persisted welcome letter failed its integrity check.")
    versions = db.execute("SELECT event_id,author,kind,title,body,folder,shared FROM artifact_versions "
                       "WHERE artifact=? ORDER BY event_id", (artifact_id,)).fetchall()
    artifact_event = db.execute("SELECT event_id FROM artifacts WHERE id=?", (artifact_id,)).fetchone()[0]
    if len(versions) != 1 or tuple(versions[0]) != (artifact_event, "Matthew", "welcome_letter", title, body,
                                                   folder, 0):
        raise RuntimeError("The persisted welcome-letter authorship record failed its integrity check.")
    if not isinstance(selection, dict) or selection.get("enabled") is not True or \
            selection.get("sha256") != digest:
        raise RuntimeError("Welcome-letter delivery metadata failed its integrity check.")
    return {"id": artifact_id, "title": title, "body": body, "version": selection["letter_version"]}
