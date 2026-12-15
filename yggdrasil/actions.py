"""Allowlisted action offers and authoritative action execution."""

import math
from dataclasses import dataclass

from .memory import known_evidence
from .perception import visible_habitat, visible_visitor
from .world import OBJECTS, PLACES, available_places, route


class Rejected(ValueError):
    pass


def text(data, key, limit, required=True):
    value = data.get(key, "")
    if (not isinstance(value, str) or len(value) > limit or (required and not value.strip())
            or "\x00" in value or any(0xD800 <= ord(char) <= 0xDFFF for char in value)):
        raise Rejected(f"Invalid {key}. Expected text up to {limit} characters.")
    return value.strip()


def finish(state, kind, label, seconds=0, **details):
    state["activity"] = {"kind": kind, "label": label, "start": state["tick"],
                         "until": state["tick"] + seconds, **details}


def close_to_resident(state):
    return state["identity"] is not None and visible_visitor(state)


def offer(state, db, store, archive, habitat=None):
    if state["identity"] is None:
        return {"awaken": "Choose your own name (title) and describe yourself as you are now (body)."}
    place = state["place"]
    choices = {f"move:{key}": f"Walk toward {PLACES[key]['name']}."
               for key in available_places(db, state)}
    choices.update({
        "idle": "Wait and do nothing for a little while.",
        "reflect": "Write a private journal entry (title, body).",
        "profile": "Update your self-description, name, interest, preference, goal, project, or relationship. "
                   "Use title for the name (or 'self'), body for the new description or status, "
                   "and evidence for an observed event ID that supports this change.",
        "remember": "Save a discovery or interpretation (body), citing a supporting observed event ID (evidence).",
    })
    if close_to_resident(state):
        pending = db.execute("SELECT id FROM messages WHERE pending=1 ORDER BY id LIMIT 1").fetchone()
        if pending:
            choices[f"reply:{pending['id']}"] = "Reply to the waiting visitor message (body)."
        else:
            choices["speak"] = "Start a conversation with nearby Rigr (body)."
    if place in {"home", "garden", "lookout"}:
        choices["rest"] = "Take a longer rest at the local resting place."
    if place in {"home", "library"}:
        choices["browse"] = "Browse the complete catalog at the terminal or archive shelves."
        choices["search"] = "Search full text and topics at the terminal or archive shelves (body is the query)."
        for book in archive.browse():
            choices[f"read:{book['id']}"] = f"Read {book['title']} ({book['subject']})."
        choices["write"] = ("Create a persistent document using the terminal (title, body, optional folder and shared)."
                            if place == "home" else
                            "Write persistent reading notes at the table (title, body, optional folder and shared).")
    if place == "workshop":
        choices["craft"] = "Create a described object at the workbench (title, body, optional folder and shared)."
    if place in {"home", "workshop"}:
        for item in store.artifacts(db, limit=8):
            choices[f"open:{item['id']}"] = f"Open your creation {item['title']}."
            choices[f"organize:{item['id']}"] = f"Move {item['title']} (folder) or change its visitor access (shared)."
    for key, obj in OBJECTS.items():
        if obj["place"] == place:
            choices[f"inspect:{key}"] = f"Look closely at the {obj['name']}."
    for item in visible_habitat(habitat, state):
        choices[f"observe:{item['id']}"] = f"Look closely at the nearby {item['asset']}."
    return choices


FIELDS = {
    "choice": {"type": "string"}, "title": {"type": "string"}, "body": {"type": "string"},
    "folder": {"type": "string"}, "shared": {"type": "boolean"},
    "category": {"enum": ["self", "name", "interest", "preference", "goal", "project", "relationship"]},
    "evidence": {"type": "integer"},
}
REQUIRED = {
    "awaken": {"title", "body"}, "search": {"body"}, "write": {"title", "body"},
    "craft": {"title", "body"}, "reflect": {"title", "body"}, "remember": {"body", "evidence"},
    "profile": {"title", "body", "category", "evidence"}, "speak": {"body"}, "reply": {"body"},
}
OPTIONAL = {"write": {"folder", "shared"}, "craft": {"folder", "shared"}, "organize": {"folder", "shared"}}


def schema(choices):
    # Group identical forms so the constrained decoder can offer both simple and authored actions.
    groups = {}
    for choice in choices:
        kind = choice.partition(":")[0]
        fields = sorted(REQUIRED.get(kind, set()))
        optional = sorted(OPTIONAL.get(kind, set()))
        groups.setdefault((tuple(fields), tuple(optional)), []).append(choice)
    return {"anyOf": [
        {"type": "object", "properties": {
            "choice": {"type": "string", "enum": options},
            **{field: FIELDS[field] for field in (*fields, *optional)},
        }, "required": ["choice", *fields], "additionalProperties": False}
        for (fields, optional), options in groups.items()
    ]}


@dataclass
class Outcome:
    event: int
    summary: str


class Actions:
    def __init__(self, store, archive, habitat=None):
        self.store = store
        self.archive = archive
        self.habitat = habitat

    def execute(self, db, state, data, decision, metrics):
        duplicate = db.execute("SELECT event_id FROM decisions WHERE id=?", (decision,)).fetchone()
        if duplicate:
            return Outcome(duplicate["event_id"], "Decision already committed.")
        if not isinstance(data, dict):
            raise Rejected("The action must be an object.")
        choice = text(data, "choice", 100)
        if choice not in offer(state, db, self.store, self.archive, self.habitat):
            raise Rejected("Action or target is no longer available.")
        kind, _, target = choice.partition(":")
        required = REQUIRED.get(kind, set())
        optional = OPTIONAL.get(kind, set())
        if not required <= data.keys() or data.keys() - {"choice"} - required - optional:
            raise Rejected("Unexpected or missing action fields.")
        if "shared" in data and type(data["shared"]) is not bool:
            raise Rejected("Shared must be a boolean.")
        name = text(data, "title", 48 if kind == "awaken" else 100, "title" in required)
        body = text(data, "body", 600 if kind in {"awaken", "profile", "remember", "speak", "reply"} else 2400,
                    "body" in required)
        folder = text(data, "folder", 50, "folder" in data)
        evidence = data.get("evidence")
        if "evidence" in required:
            if type(evidence) is not int or not 0 < evidence < 2**63:
                raise Rejected("Evidence must identify an observed event.")
            if not known_evidence(db, evidence):
                raise Rejected("Evidence must identify an observed event.")
        event_details = {"choice": choice, "decision": decision, "model": state["config"]["model"],
                         "metrics": metrics}
        result = getattr(self, f"act_{kind}")(db, state, target, name, body, folder, data)
        summary, memory = result
        if kind == "profile":
            event_details.update(evidence=evidence, category=data["category"])
        elif kind == "remember":
            event_details["evidence"] = evidence
        event = self.store.event(db, state, "inhabitant", kind, summary, **event_details)
        db.execute("INSERT INTO decisions VALUES(?,?,?)", (decision, event, state["config"]["model"]))
        if memory:
            self.store.remember(db, event, memory[0], memory[1])
        if kind == "awaken":
            state["identity"]["description_event"] = event
            db.execute("INSERT INTO profile_history VALUES (?, ?, 'self', ?, ?, NULL)",
                       (event, self.store.resident_id, name, body))
            db.execute("INSERT INTO discovered_places VALUES (?, ?, ?)", (self.store.resident_id, state["place"], event))
        elif kind in {"write", "craft", "reflect"}:
            shared = int(data.get("shared", False)) if kind != "reflect" else 0
            db.execute("INSERT INTO artifacts VALUES(?,?,?,?,?,?,?,?)",
                       ("creation-" + str(event), event, event, kind, name, body, folder or "Unfiled", shared))
        elif kind == "organize":
            db.execute("UPDATE artifacts SET folder=COALESCE(?,folder), shared=COALESCE(?,shared), updated_event=? "
                       "WHERE id=?", (folder or None, data.get("shared"), event, target))
        elif kind in {"speak", "reply"}:
            reply = int(target) if target else None
            db.execute("INSERT INTO messages(event_id,speaker,body,reply_to) VALUES(?,?,?,?)",
                       (event, "inhabitant", body, reply))
            if reply is not None:
                db.execute("UPDATE messages SET pending=0 WHERE id=?", (reply,))
        elif kind == "profile":
            identity = state["identity"]
            entry = {"title": name, "body": body, "event_id": event, "evidence": evidence}
            category = data["category"]
            db.execute("INSERT INTO profile_history VALUES (?, ?, ?, ?, ?, ?)",
                       (event, identity["id"], category, name, body, evidence))
            if category == "name":
                identity["name"] = name
            elif category == "self":
                identity["description"] = body
                identity["description_event"] = event
            else:
                entries = [item for item in identity[category] if item["title"].casefold() != name.casefold()]
                identity[category] = [entry, *entries[:15]]
        self.store.save(db, state)
        return Outcome(event, summary)

    def act_awaken(self, db, state, target, title, body, folder, data):
        state["identity"] = {"id": self.store.resident_id, "name": title, "description": body,
                             **{key: [] for key in ("interest", "preference", "goal", "project", "relationship")}}
        finish(state, "awake", "Awake in The Hearth")
        return f"{title} chose a name and described themself.", ("self-description", body)

    def act_move(self, db, state, target, title, body, folder, data):
        start = state["place"]
        points = route(start, target, self.habitat.clear if self.habitat else None)
        if not points:
            raise Rejected("No walkable route reaches that place.")
        distance = sum(math.dist(a, b) for a, b in zip(points, points[1:]))
        state["place"] = target
        finish(state, "moving", f"Walking to {PLACES[target]['name']}", distance / 100, path=points, origin=start)
        summary = f"Set out from {PLACES[start]['name']} for {PLACES[target]['name']}."
        return summary, ("experience", summary)

    def act_idle(self, db, state, target, title, body, folder, data):
        finish(state, "idle", "Taking a quiet moment", 22)
        return "Chose to wait for a while.", None

    def act_rest(self, db, state, target, title, body, folder, data):
        where = {"home": "the bed", "garden": "the garden bench", "lookout": "the willow seat"}[state["place"]]
        finish(state, "resting", f"Resting at {where}", 65)
        return f"Settled down to rest at {where}.", None

    def act_browse(self, db, state, target, title, body, folder, data):
        finish(state, "reading", "Browsing the archive catalog", 3, results=self.archive.browse())
        return "Browsed the archive catalog.", None

    def act_search(self, db, state, target, title, body, folder, data):
        query = text(data, "body", 160)
        hits = self.archive.search(query)
        finish(state, "researching", f"Searching the archive for {query}", 3, results=hits)
        return f"Searched for {query!r}. Found {len(hits)} matching works.", None

    def act_read(self, db, state, target, title, body, folder, data):
        reading = self.archive.read(target)
        if not reading:
            raise Rejected("The reading is unavailable.")
        state["recent_readings"] = [target, *(key for key in state["recent_readings"] if key != target)][:6]
        finish(state, "reading", f"Reading {reading['title']}", 5, resource=target)
        return f"Opened {reading['title']} to read.", ("discovery", f"Read {reading['title']}. {reading['body']}")

    def act_inspect(self, db, state, target, title, body, folder, data):
        obj = OBJECTS[target]
        finish(state, "exploring", f"Looking at {obj['name']}", 2)
        return f"Examined {obj['name']}.", ("experience", obj["description"])

    def act_observe(self, db, state, target, title, body, folder, data):
        selection = next((item for item in visible_habitat(self.habitat, state) if item["id"] == target), None)
        if selection is None:
            raise Rejected("That part of the landscape is outside your view.")
        detail = f"I looked at the {selection['asset']} on {selection['ground']} ground."
        finish(state, "exploring", f"Looking at a {selection['asset']}", 4, resource=target)
        return detail, ("experience", detail)

    def act_write(self, db, state, target, title, body, folder, data):
        location = "the local computer" if state["place"] == "home" else "the archive table"
        finish(state, "writing", f"Writing {title} at {location}", 5)
        return f"Created the document {title!r} at {location}.", ("experience", f"I created the document {title}.")

    def act_craft(self, db, state, target, title, body, folder, data):
        finish(state, "creating", f"Making {title} at the workbench", 5)
        return f"Created the object {title!r} at the workbench.", ("experience", f"I created the object {title}.")

    def act_reflect(self, db, state, target, title, body, folder, data):
        finish(state, "writing", "Writing in the personal journal", 5)
        return f"Added the journal entry {title!r}.", ("interpretation", body)

    def act_remember(self, db, state, target, title, body, folder, data):
        finish(state, "reflecting", "Recording a personal interpretation", 3)
        return "Recorded a personal interpretation.", ("interpretation", body)

    def act_profile(self, db, state, target, title, body, folder, data):
        category = data.get("category")
        if not isinstance(category, str) or category not in FIELDS["category"]["enum"]:
            raise Rejected("Unknown profile category.")
        if category == "name" and len(title) > 48:
            raise Rejected("A name must fit within 48 characters.")
        finish(state, "reflecting", "Updating personal notes", 3)
        return f"Revised {category} notes for {title}.", ("interpretation", f"{category}: {title}. {body}")

    def act_open(self, db, state, target, title, body, folder, data):
        item = db.execute("SELECT title, body FROM artifacts WHERE id=?", (target,)).fetchone()
        finish(state, "reading", f"Reopening {item['title']}", 3, resource=target)
        return f"Reopened {item['title']!r}.", None

    def act_organize(self, db, state, target, title, body, folder, data):
        if not folder and "shared" not in data:
            raise Rejected("Provide a folder or sharing setting.")
        item = db.execute("SELECT title FROM artifacts WHERE id=?", (target,)).fetchone()
        finish(state, "writing", f"Organizing {item['title']}", 3)
        return f"Updated the filing or sharing for {item['title']!r}.", None

    def act_speak(self, db, state, target, title, body, folder, data):
        state["relationship"]["exchanges"] += 1
        finish(state, "conversing", "Talking with Rigr", 4)
        return "Started a conversation with Rigr.", ("conversation", f"I said to Rigr: {body}")

    def act_reply(self, db, state, target, title, body, folder, data):
        _, memory = self.act_speak(db, state, target, title, body, folder, data)
        return "Replied to Rigr.", memory
