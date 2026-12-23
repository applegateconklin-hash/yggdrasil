"""Allowlisted action offers and authoritative action execution."""

import hashlib
import math
from dataclasses import dataclass

from . import companion, foundry, mail, making, mimir, cognitive, prospective, associative
from .internet_archive import ArchiveError
from .knowledge import CATALOG_PAGE, pages
from .memory import known_evidence
from .perception import visible_habitat, visible_visitor, visible_wildlife
from .world import OBJECTS, PLACES, available_places, resident_position, route, APPROACHES
from . import welcome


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


def writing_time(body):
    return min(45, max(5, math.ceil(len(body.split()) / 4)))


def record_catalog(state, key, results):
    versions = state.setdefault("seen_catalog_results", {})
    digest = hashlib.sha256("\n".join(row["id"] for row in results).encode()).hexdigest()
    old = versions.pop(key, None)
    versions[key] = digest
    while len(versions) > 16:
        versions.pop(next(iter(versions)))
    state["activity"]["catalog_result"] = {"count": len(results), "changed": old != digest}


def close_to_resident(state, places=PLACES):
    return state["identity"] is not None and visible_visitor(state, places)


def journal_allowance(db, state, actor):
    """Count committed diary events in the preceding rolling world hour."""
    policy = state["config"].get("behavior", {"version": 1, "journal_limit": None})
    if (not isinstance(policy, dict) or policy.get("version") != 1
            or (policy.get("journal_limit") is not None and
                (type(policy["journal_limit"]) is not int or not 0 <= policy["journal_limit"] <= 1000))):
        raise Rejected("Unsupported resident behavior policy.")
    limit = policy.get("journal_limit")
    if limit is None:
        return {"limit": None, "used": 0, "remaining": None, "next_tick": None}
    rows = db.execute(
        "SELECT e.tick FROM events e JOIN event_witnesses w ON w.event_id=e.id "
        "WHERE e.kind='reflect' AND e.origin='inhabitant' AND w.actor=? "
        "AND e.tick>? AND e.tick<=? ORDER BY e.tick",
        (actor, state["tick"] - 3600, state["tick"])).fetchall()
    used = len(rows)
    return {"limit": limit, "used": used, "remaining": max(0, limit - used),
            "next_tick": rows[used - limit][0] + 3600 if used >= limit and limit else None}


def offer(state, db, store, archive, habitat=None, presence=None, research=None, wildlife=(), world_definition=None):
    if state["identity"] is None:
        return {"awaken": "Choose your own name (title) and describe yourself as you are now (body)."}
    place = state["place"]
    places = world_definition.places if world_definition else PLACES
    objects = world_definition.objects if world_definition else OBJECTS
    connections = world_definition.connections if world_definition else APPROACHES
    actor = state["identity"]["id"]
    known = {row[0] for row in db.execute("SELECT place FROM discovered_places WHERE actor=?", (actor,))}
    choices = {f"move:{key}": f"Walk toward {places[key]['name']}."
               + (" You've visited before." if key in known else "")
               for key in available_places(db, state, places, connections)}
    choices.update({
        "idle": "Wait and do nothing for a little while.",
        "reflect": "Write a private journal entry (title, body).",
        "profile": "Update your self-description, name, interest, preference, goal, project, or relationship. "
                   "Use title for the name (or 'self'), body for the new description or status, "
                   "and evidence for an observed event ID that supports this change.",
        "remember": "Save a discovery or interpretation (body), citing a supporting observed event ID (evidence).",
        "intent_start": "Save a voluntary intention (title, next step in body, optional available resource link).",
    })
    if journal_allowance(db, state, actor)["remaining"] == 0:
        choices.pop("reflect")
    for intent in mimir.intention_page(db, actor, state.get("intentions_offset", 0)):
        choices[f"intent_update:{intent['id']}"] = (
            f"Revise or change the status of your intention: {intent['title']}.")
        if cognitive.flags(state["config"])["intentions"] and intent["status"] in {"active", "paused"}:
            choices[f"intent_step_add:{intent['id']}"] = (
                f"Add a self-selected next step to {intent['title']} (body; optional currently offered action in link).")
    if cognitive.flags(state["config"])["intentions"]:
        for step in cognitive.steps(db, actor):
            choices[f"intent_step_update:{step['id']}"] = (
                f"Update your step: {step['description'][:75]}. Completion needs an observed event as evidence.")
    if db.execute("SELECT count(*) FROM intentions WHERE actor=?", (actor,)).fetchone()[0] > mimir.INTENTION_PAGE:
        choices["intent_review"] = "Look at the next group of your saved intentions."
    if presence and close_to_resident(state, places):
        choices.update(presence.choice(db))
    departure = presence.observed_departure(db) if presence else None
    if departure:
        choices[f"farewell:{departure['id']}"] = "Optionally leave one brief, neutral farewell for the departed visitor."
    if place in (set(places) if world_definition and world_definition.world_type == "GINNUNGAGAP" else {"home", "garden", "lookout"}):
        choices["rest"] = "Take a longer rest at the local resting place."
    if place == "home" and (world_definition is None or world_definition.world_type == "MIDGARD"):
        resident = state["identity"]["id"]
        choices["forecast"] = "Read the world weather and short forecast on the home terminal."
        if welcome.verify(db):
            choices["read_welcome_letter"] = "Read or revisit the owner-authored welcome letter left in The Hearth."
    if world_definition and world_definition.world_type == "GINNUNGAGAP":
        if place == "home":
            choices["reflect"] = "Write a private notebook entry (title, body)."
            choices["notebook_open"] = "Read notebook entries."
        if world_definition.capabilities["computer"]:
            choices["computer_open"] = "Open your private virtual computer and inspect its available functions."
            choices["computer_action"] = "Use a supported private computer operation; see computer status for operations."
        if place == "home" and world_definition.configuration["welcome_letter_enabled"] and welcome.verify(db):
            choices["read_welcome_letter"] = "Read or revisit the welcome letter on the desk."
        if world_definition.capabilities["reading"] and place == "home":
            choices["browse"] = "Browse the general library catalog from your computer."
    if mail.available(state) and (world_definition is None or world_definition.capabilities["correspondence"]):
        resident = state["identity"]["id"]
        choices["mail_send"] = ("Send Matthew a note, question, request, suggestion, invitation or shared artifact "
                                "(body and mail_kind).")
        for row in db.execute("SELECT id,received FROM mail WHERE recipient=? ORDER BY received IS NULL DESC, id DESC LIMIT 6",
                              (resident,)):
            key = row["id"]
            choices[f"mail_read:{key}"] = ("Read an unread letter from Matthew." if row["received"] is None
                                          else "Read this letter again.")
            if row["received"] is not None:
                choices[f"mail_reply:{key}"] = "Write a reply (body and mail_kind)."
    if (world_definition is None or world_definition.capabilities["reading"]) and place in {"home", "library"} and (research is None or research.offline_collection(db, state)):
        choices["browse"] = "Browse the complete offline catalog at the terminal or archive shelves."
        choices["search"] = "Search full text and topics at the terminal or archive shelves (body is the query)."
        catalog = archive.browse()
        bounds = min(len(catalog) - 1, state.get("catalog_offset", 0))
        offered = state["activity"].get("results", [])[:CATALOG_PAGE]
        recent = set(state["recent_readings"])
        books = {book["id"]: book for book in (*offered, *catalog[bounds:bounds + CATALOG_PAGE],
                                                *(book for book in catalog if book["id"] in recent))}
        for book in books.values():
            key = book["id"]
            work = archive.read(key)
            if not work:
                continue
            resume, unread = mimir.local_progress(db, actor, key, len(pages(work)))
            title = book["title"]
            if resume is None:
                choices[f"read:{key}"] = f"Open {title} ({book['subject']}) at its first page."
            elif unread is None:
                choices[f"read:{key}"] = f"Reopen {title} at saved page {resume + 1}; all pages have reading records."
            else:
                choices[f"read:{key}"] = f"Reopen {title} at saved page {resume + 1}; pages without reading records remain."
            if resume is not None and unread is not None:
                choices[f"read_unread:{key}"] = f"Read page {unread + 1} of {title}, which has no recorded reading yet."
        for saved in db.execute("SELECT resource,bookmark FROM reading_progress WHERE actor=? "
                                "AND bookmark IS NOT NULL ORDER BY updated_event DESC LIMIT 3", (state["identity"]["id"],)):
            work = archive.read(saved["resource"])
            if work:
                choices[f"open_bookmark:{saved['resource']}"] = f"Return to the bookmarked page of {work['title']}."
        if bounds + CATALOG_PAGE < len(catalog):
            choices["catalog_next"] = "Browse the next library page."
        if (active := state["activity"].get("resource")) and "page" in state["activity"]:
            if state["activity"]["page"] + 1 < state["activity"]["pages"]:
                choices[f"next_page:{active}"] = "Turn the current work to the next section."
            if state["activity"]["page"] > 0:
                choices[f"previous_page:{active}"] = "Return to the previous section."
            choices[f"bookmark:{active}"] = "Bookmark the current page for returning later."
            choices[f"reading_note:{active}"] = "Save a persistent reading note for this page (title, body)."
    if place in {"home", "library"} and (world_definition is None or world_definition.world_type == "MIDGARD"):
        choices["write"] = ("Create a persistent document using the terminal (title, body, optional folder and shared)."
                            if place == "home" else
                            "Write persistent reading notes at the table (title, body, optional folder and shared).")
    if place in {"home", "library", "workshop"} and (world_definition is None or world_definition.world_type == "MIDGARD"):
        choices["draft"] = "Start a persistent private draft (title, body, optional folder and genre)."
        for work in store.artifacts(db, limit=8):
            if work["kind"] in {"draft", "write", "book", "story", "art", "note"}:
                choices[f"revise:{work['id']}"] = f"Revise {work['title']} and preserve its earlier version (title, body)."
            if work["kind"] == "draft":
                choices[f"finish_draft:{work['id']}"] = f"Finish {work['title']} (genre and optional shared setting)."
    materials = foundry.visible_inventory(db, actor, place) if not world_definition or world_definition.world_type == "MIDGARD" else {}
    animal = companion.read(db, actor)
    if (not world_definition or world_definition.world_type == "MIDGARD") and companion.opportunity(state, animal):
        choices["adopt"] = "Optionally adopt the garden cat. You may choose a title for its name or leave it unnamed."
    if (not world_definition or world_definition.world_type == "MIDGARD") and companion.nearby(state, animal):
        choices["name_companion"] = "Name or rename your cat (title)."
        for behavior in companion.BEHAVIORS:
            choices[f"meet_companion:{behavior}"] = f"Spend time with your cat or invite it to {behavior}."
    if place == "workshop" and (world_definition is None or world_definition.world_type == "MIDGARD"):
        for kind, required in making.RECIPES.items():
            if all(materials.get(resource, 0) >= units for resource, units in required.items()):
                choices[f"make:{kind}"] = f"Build a {kind.replace('_', ' ')} from your stored supplies."
        choices["craft"] = "Create a described object at the workbench (title, body, optional folder and shared)."
    if place in {"home", "workshop"} and (world_definition is None or world_definition.world_type == "MIDGARD"):
        for item in store.artifacts(db, limit=8):
            if item["kind"] == "welcome_letter":
                continue
            choices[f"open:{item['id']}"] = f"Open your creation {item['title']}."
            choices[f"organize:{item['id']}"] = f"Move {item['title']} (folder) or change its visitor access (shared)."
    for key, obj in objects.items():
        if obj["place"] == place:
            choices[f"inspect:{key}"] = f"Look closely at the {obj['name']}."
    if habitat:
        for identifier, material in making.close_sites(habitat, state, db):
            choices[f"collect:{identifier}"] = f"Gather one unit of {material.replace('_', ' ')} here."
    if (not world_definition or world_definition.world_type == "MIDGARD") and place in making.PARCELS:
        for plant, (material, _, _) in making.PLANTS.items():
            if materials.get(material, 0):
                choices[f"plant:{plant}"] = f"Plant a {plant} within this parcel at nearby world coordinates x and y."
        for piece in making.owned_items(db, actor):
            if piece["kind"] in making.PLACEABLE and (piece["x"] is None or math.dist(
                    resident_position(state), (piece["x"], piece["y"])) <= 80):
                choices[f"place_piece:{piece['id']}"] = f"Place or move {piece['title']} in this parcel at nearby x and y."
    for piece in making.nearby_items(db, state) if (world_definition is None or world_definition.world_type == "MIDGARD") else ():
        if piece["kind"] in making.PLANTS:
            choices[f"tend:{piece['id']}"] = f"Tend the nearby {piece['kind']}."
        elif piece["kind"] == "note":
            choices[f"read_note:{piece['id']}"] = "Read the note left here."
        elif piece["kind"] == "gift":
            choices[f"accept_gift:{piece['id']}"] = "Accept an offered supply gift at this site."
    if place in {"home", "workshop"} and (world_definition is None or world_definition.world_type == "MIDGARD"):
        choices["proposal"] = "Propose a larger building for owner review (title, body, building); it will not be built automatically."
        for piece in making.owned_items(db, actor):
            if piece["kind"] in making.PLACEABLE and piece["x"] is None:
                choices[f"gift_piece:{piece['id']}"] = f"Offer {piece['title']} to the owner as a gift."
    for item in visible_habitat(habitat, state, places):
        choices[f"observe:{item['id']}"] = f"Look closely at the nearby {item['asset']}."
    for animal in visible_wildlife(state, wildlife, places):
        choices[f"observe_wildlife:{animal['id']}"] = f"Watch the visible {animal['species']} for a moment."
    if research is not None:
        choices.update(research.choices(state, db))
    return choices


FIELDS = {
    "choice": {"type": "string"}, "topic": {"type": "string"}, "title": {"type": "string"}, "body": {"type": "string"},
    "folder": {"type": "string"}, "shared": {"type": "boolean"},
    "category": {"enum": ["self", "name", "interest", "preference", "goal", "project", "relationship"]},
    "evidence": {"type": "integer"}, "await_reply": {"type": "boolean"},
    "mail_kind": {"enum": list(mail.KINDS)}, "attachment": {"type": "string"},
    "genre": {"enum": ["write", "book", "story", "art", "note"]},
    "building": {"enum": list(making.BUILDING_KINDS)}, "x": {"type": "number"}, "y": {"type": "number"},
    "status": {"enum": list(mimir.INTENTION_STATUSES)}, "link": {"type": "string"},
    "step_status": {"enum": ["open", "completed", "abandoned"]},
    "prerequisite": {"type": "integer"},
    "operation": {"type": "string"}, "arguments": {"type": "object"},
    "trigger": {"type": "string"}, "prospective": prospective.output_schema(),
    "association": associative.output_schema(),
    "defer_until": {"type": "number"},
}
REQUIRED = {
    "ia_search": {"topic"}, "ia_note": {"title", "body"}, "ia_recommend": {"title", "body"},
    "name_companion": {"title"}, "draft": {"title", "body"}, "revise": {"title", "body"}, "finish_draft": {"genre"},
    "reading_note": {"title", "body"}, "plant": {"x", "y"}, "place_piece": {"x", "y"},
    "proposal": {"title", "body", "building"},
    "mail_send": {"body", "mail_kind"}, "mail_reply": {"body", "mail_kind"},
    "awaken": {"title", "body"}, "search": {"body"}, "write": {"title", "body"},
    "craft": {"title", "body"}, "reflect": {"title", "body"}, "remember": {"body", "evidence"},
    "profile": {"title", "body", "category", "evidence"}, "speak": {"body"}, "reply": {"body"}, "farewell": {"body"},
    "intent_start": {"title", "body"}, "intent_update": {"status"},
    "intent_step_add": {"body"}, "intent_step_update": {"step_status"},
    "computer_action": {"operation", "arguments"},
}
OPTIONAL = {"adopt": {"title"}, "write": {"folder", "shared", "genre"}, "draft": {"folder"}, "finish_draft": {"shared"}, "craft": {"folder", "shared"}, "organize": {"folder", "shared"},
            "speak": {"await_reply"}, "reply": {"await_reply"},
            "mail_send": {"attachment"}, "mail_reply": {"attachment"}, "intent_start": {"link", "trigger"},
            "intent_update": {"title", "body", "link", "trigger", "evidence", "defer_until"}}
OPTIONAL["intent_step_add"] = {"link", "prerequisite"}
OPTIONAL["intent_step_update"] = {"evidence", "body"}
PROSPECTIVE_COMPANIONS = {"reflect", "idle", "rest", "move", "read", "read_unread", "next_page",
                          "previous_page", "open_bookmark", "write", "craft", "inspect", "observe"}
ASSOCIATIVE_COMPANIONS = PROSPECTIVE_COMPANIONS | {
    "speak", "reply", "farewell", "profile", "remember", "intent_start", "intent_update",
    "draft", "revise", "finish_draft", "reading_note", "organize", "plant", "place_piece",
    "adopt", "name_companion", "mail_send", "mail_reply", "observe_wildlife",
}


def schema(choices, prospective_enabled=False, associative_enabled=False,
           prospective_ids=None, association_ids=None):
    # Group identical forms so the constrained decoder can offer both simple and authored actions.
    groups = {}
    for choice in choices:
        kind = choice.partition(":")[0]
        fields = sorted(REQUIRED.get(kind, set()))
        optional = sorted(OPTIONAL.get(kind, set()) |
                          ({"prospective"} if prospective_enabled and kind in PROSPECTIVE_COMPANIONS else set()) |
                          ({"association"} if associative_enabled and kind in ASSOCIATIVE_COMPANIONS else set()))
        groups.setdefault((tuple(fields), tuple(optional)), []).append(choice)
    field_schemas = FIELDS.copy()
    if prospective_enabled and prospective_ids is not None:
        field_schemas["prospective"] = prospective.offered_schema(prospective_ids)
    if associative_enabled and association_ids is not None:
        field_schemas["association"] = associative.offered_schema(association_ids)
    return {"anyOf": [
        {"type": "object", "properties": {
            "choice": {"type": "string", "enum": options},
            **{field: field_schemas[field] for field in (*required, *optional)},
        }, "required": ["choice", *required], "additionalProperties": False}
        for (required, optional), options in groups.items()
    ]}


@dataclass
class Outcome:
    event: int
    summary: str
    optional_memory_rejections: tuple = ()


class Actions:
    def __init__(self, store, archive, habitat=None, presence=None, world_definition=None, computer_gateway=None):
        self.store = store
        self.archive = archive
        self.habitat = habitat
        self.presence = presence
        self.world_definition = world_definition
        self.computer_gateway = computer_gateway
        self.sky = None
        self.research = None
        self.wildlife = lambda: ()

    def execute(self, db, state, data, decision, metrics):
        duplicate = db.execute("SELECT event_id FROM decisions WHERE id=?", (decision,)).fetchone()
        if duplicate:
            return Outcome(duplicate["event_id"], "Decision already committed.")
        if not isinstance(data, dict):
            raise Rejected("The action must be an object.")
        choice = text(data, "choice", 100)
        offered = offer(state, db, self.store, self.archive, self.habitat, self.presence, self.research,
                        self.wildlife(), self.world_definition)
        if choice not in offered:
            raise Rejected("Action or target is no longer available.")
        kind, _, target = choice.partition(":")
        required = REQUIRED.get(kind, set())
        prospective_enabled = prospective.enabled(state["config"])
        associative_enabled = associative.enabled(state["config"])
        optional = OPTIONAL.get(kind, set()) | ({"prospective"} if prospective_enabled and
                    kind in PROSPECTIVE_COMPANIONS else set()) | ({"association"} if associative_enabled and
                    kind in ASSOCIATIVE_COMPANIONS else set())
        if not required <= data.keys() or data.keys() - {"choice"} - required - optional:
            raise Rejected("Unexpected or missing action fields.")
        if kind.startswith("ia_"):
            try:
                event, summary = self.research.act(db, self.store, state, kind, target, data, decision, metrics)
            except ArchiveError as exc:
                raise Rejected(str(exc)) from exc
            return Outcome(event, summary)
        if "shared" in data and type(data["shared"]) is not bool:
            raise Rejected("Shared must be a boolean.")
        if "genre" in data and data["genre"] not in ("write", "book", "story", "art", "note"):
            raise Rejected("Unknown document category.")
        if "await_reply" in data and type(data["await_reply"]) is not bool:
            raise Rejected("await_reply must be a boolean.")
        name = text(data, "title", 48 if kind in {"awaken", "adopt", "name_companion"} else 100, "title" in required)
        body = text(data, "body", 600 if kind in {"awaken", "profile", "remember", "speak", "reply", "farewell"} else 2400,
                    "body" in required)
        structured_intention = None
        optional_memory_rejections = []
        if "prospective" in data:
            try:
                structured_intention = prospective.validate(db, self.store.resident_id, data["prospective"],
                                                            action=kind, body=body, tick=state["tick"])
            except ValueError as exc:
                optional_memory_rejections.append({"field": "prospective", "reason": str(exc)})
        structured_association = None
        if "association" in data:
            try:
                structured_association = associative.validate(db, self.store.resident_id, data["association"],
                                                              action=kind, body=body)
            except ValueError as exc:
                optional_memory_rejections.append({"field": "association", "reason": str(exc)})
        folder = text(data, "folder", 50, "folder" in data)
        evidence = data.get("evidence")
        if "evidence" in required:
            if type(evidence) is not int or not 0 < evidence < 2**63:
                raise Rejected("Evidence must identify an observed event.")
            if not known_evidence(db, evidence, actor=self.store.resident_id):
                raise Rejected("Evidence must identify an observed event.")
        event_details = {"choice": choice, "decision": decision, "model": state["config"]["model"],
                         "metrics": metrics}
        if optional_memory_rejections:
            event_details["optional_memory_rejections"] = optional_memory_rejections
        reading_link = (state["activity"].get("resource"), state["activity"].get("page"))
        intent = None
        prospective_update = None
        step = None
        if self.research and kind in {"reflect", "remember"}:
            source = self.research.current_source(db, state)
            if source:
                event_details["reading_source"] = source
        if kind in {"intent_start", "intent_update"}:
            if kind == "intent_start" and prospective_enabled and db.execute(
                    "SELECT count(*) FROM prospective_intentions p JOIN intentions i ON i.id=p.id "
                    "WHERE p.actor=? AND i.status='active'", (self.store.resident_id,)).fetchone()[0] >= prospective.MAX_ACTIVE:
                raise Rejected("Review existing intentions before adding more active ones.")
            intent = self.prepare_intention(db, target, data, name, body, offered)
            if kind == "intent_update" and db.execute(
                    "SELECT 1 FROM prospective_intentions WHERE id=? AND actor=?",
                    (int(target), self.store.resident_id)).fetchone():
                operation = {"active": "revise" if name or body else "resume", "paused": "defer",
                             "abandoned": "abandon", "completed": "complete"}[intent[2]]
                update = {"operation": operation, "id": int(target), "wording": intent[1]}
                for field in ("trigger", "evidence", "defer_until"):
                    if field in data:
                        update[field] = data[field]
                try:
                    prospective_update = prospective.validate(db, self.store.resident_id, update,
                                                              action=kind, body=body, tick=state["tick"])
                except ValueError as exc:
                    raise Rejected(str(exc)) from exc
            event_details.update(intent_status=intent[2], intention=int(target) if target else None)
            finish(state, "reflecting", "Making a note about an intention", 5)
            result = ("Saved a self-selected intention." if not target else "Updated a self-selected intention."), None
        elif kind in {"intent_step_add", "intent_step_update"}:
            if kind == "intent_step_add":
                link = text(data, "link", 100, False)
                if link and link not in offered:
                    raise Rejected("A linked step must cite a currently offered action.")
                prerequisite = data.get("prerequisite")
                if prerequisite is not None and (type(prerequisite) is not int or
                    not db.execute("SELECT 1 FROM intention_steps WHERE id=? AND intention=? AND actor=?",
                                   (prerequisite, int(target), self.store.resident_id)).fetchone()):
                    raise Rejected("A prerequisite must be an existing step of this intention.")
                step = ("add", int(target), body, link, "open", None, prerequisite)
            else:
                existing = db.execute(
                    "SELECT s.intention,s.description,s.expected_choice,s.created_event FROM intention_steps s "
                    "JOIN intentions i ON i.id=s.intention WHERE s.id=? AND s.actor=? "
                    "AND i.status IN ('active','paused')", (int(target), self.store.resident_id)).fetchone()
                if existing is None:
                    raise Rejected("This step is unavailable.")
                status = data["step_status"]
                if status not in {"open", "completed", "abandoned"}:
                    raise Rejected("Unknown project step status.")
                citation = data.get("evidence")
                if status == "completed" and (type(citation) is not int or
                                              not known_evidence(db, citation, actor=self.store.resident_id)):
                    raise Rejected("A completed step needs an observed supporting event.")
                if citation is not None and (type(citation) is not int or
                                             not known_evidence(db, citation, actor=self.store.resident_id)):
                    raise Rejected("Step evidence must identify an observed event.")
                if status == "completed" and citation <= existing["created_event"]:
                    raise Rejected("A completed step needs evidence recorded after it was authored.")
                if status == "completed" and existing["expected_choice"]:
                    proof = db.execute(
                        "SELECT e.origin,json_extract(e.details,'$.choice') FROM events e "
                        "JOIN event_witnesses w ON w.event_id=e.id AND w.actor=? WHERE e.id=?",
                        (self.store.resident_id, citation)).fetchone()
                    if not proof or proof[0] != "inhabitant" or proof[1] != existing["expected_choice"]:
                        raise Rejected("This linked step needs the matching completed action as evidence.")
                step = ("update", int(target), body or existing["description"],
                        existing["expected_choice"], status, citation, None)
            finish(state, "reflecting", "Updating a personal project step", 5)
            event_details.update(step_status=step[4], evidence=step[5], prerequisite_step=step[6],
                                 intention=step[1] if step[0] == "add" else None)
            result = ("Recorded a self-selected project step." if kind == "intent_step_add"
                      else "Updated a self-selected project step."), None
        elif kind in {"mail_send", "mail_reply", "mail_read"}:
            event_details["place"] = state["place"]
            if kind in {"mail_send", "mail_reply"}:
                event_details["mail_kind"] = data["mail_kind"]
            if kind == "mail_read":
                row = db.execute("SELECT body,kind FROM mail WHERE id=? AND recipient=?", (int(target), self.store.resident_id)).fetchone()
                if row is None:
                    raise Rejected("This letter is unavailable.")
                finish(state, "reading", "Reading correspondence", 3, resource=f"mail:{target}")
                result = "Read a letter from Matthew.", ("discovery", f"I read a letter: {row['body']}")
            else:
                recipient = state["visitor"]["id"]
                reply = int(target) if kind == "mail_reply" else None
                try:
                    previous, body, thread = mail.prepared(db, sender=self.store.resident_id, recipient=recipient, body=body,
                                                          kind=data["mail_kind"], key=decision, reply=reply,
                                                          artifact=data.get("attachment"))
                except mail.MailRejected as exc:
                    raise Rejected(str(exc)) from exc
                if previous:
                    raise Rejected("This letter was already sent.")
                finish(state, "writing", "Writing correspondence", 3)
                result = "Sent correspondence to Matthew.", ("conversation", f"I sent a letter: {body}")
        elif kind in {"adopt", "name_companion", "meet_companion"}:
            finish(state, "exploring", "Spending time with the cat", 3)
            summary = {"adopt": "Adopted the garden cat.", "name_companion": "Chose a name for the cat.",
                       "meet_companion": "Spent time with the cat."}[kind]
            result = summary, ("experience", summary)
        elif kind in {"collect", "make", "plant", "place_piece", "tend", "proposal", "gift_piece", "accept_gift"}:
            result = self.creative_activity(state, kind, target, title=name)
        else:
            self._active_decision = decision
            result = getattr(self, f"act_{kind}")(db, state, target, name, body, folder, data)
        summary, memory = result
        if kind in mimir.LOCAL_READS:
            page = state["activity"]["page"]
            seen = db.execute("SELECT 1 FROM local_passages WHERE actor=? AND resource=? AND page=?",
                              (self.store.resident_id, target, page)).fetchone()
            total = state["activity"]["pages"]
            prior = db.execute("SELECT count(*) FROM local_passages WHERE actor=? AND resource=?",
                               (self.store.resident_id, target)).fetchone()[0]
            first_open = not db.execute("SELECT 1 FROM reading_progress WHERE actor=? AND resource=?",
                                        (self.store.resident_id, target)).fetchone()
            encountered = prior + (not bool(seen))
            reading = self.archive.read(target)
            event_details.update(page=page + 1, new_passage=not bool(seen), first_open=first_open,
                                 book_title=reading["title"], total_passages=total,
                                 passages_read=encountered,
                                 reading_percent=round(encountered / total * 100, 1),
                                 completed_book=bool(not seen and encountered == total))
            if seen:
                memory = None
        if kind in {"browse", "catalog_next", "search"}:
            event_details["catalog_result"] = state["activity"]["catalog_result"]
        if kind == "profile":
            event_details.update(evidence=evidence, category=data["category"])
        elif kind == "remember":
            event_details["evidence"] = evidence
        event = self.store.event(db, state, "inhabitant", kind, summary, **event_details)
        db.execute("INSERT INTO decisions VALUES(?,?,?)", (decision, event, state["config"]["model"]))
        if memory:
            self.store.remember(db, event, memory[0], memory[1])
        if intent:
            actor = self.store.resident_id
            if target:
                db.execute("UPDATE intentions SET title=?,note=?,status=?,link=?,updated_event=? WHERE id=? AND actor=?",
                           (*intent, event, int(target), actor))
            else:
                db.execute("INSERT INTO intentions VALUES (?,?,?,?,?,?,?)", (event, actor, *intent, event))
            state["intentions_offset"] = 0
            if kind == "intent_start" and prospective_enabled:
                trigger = text(data, "trigger", 160, False) if kind == "intent_start" else ""
                prospective.attach_existing(db, self.store, state, event, decision,
                    operation="create" if not target else "revise", wording=intent[1], trigger=trigger,
                    identifier=int(target) if target else None)
            elif prospective_update:
                prospective.attach_existing(db, self.store, state, event, decision,
                    operation=prospective_update["operation"], wording=prospective_update["wording"],
                    trigger=prospective_update["trigger"], identifier=int(target),
                    evidence=prospective_update["evidence"], defer_until=prospective_update["defer_until"])
        if structured_intention:
            prospective.persist(db, self.store, state, event, decision, structured_intention, action=kind)
            state["intentions_offset"] = 0
        if structured_association:
            associative.persist(db, self.store, event, decision, structured_association, action=kind)
        if step:
            operation, target_id, description, expected, status, citation, prerequisite = step
            if operation == "add":
                db.execute("INSERT INTO intention_steps "
                           "(intention,actor,description,expected_choice,status,created_event,updated_event,"
                           "prerequisite_step) VALUES (?,?,?,?,?,?,?,?)",
                           (target_id, self.store.resident_id, description, expected, status, event, event,
                            prerequisite))
            else:
                db.execute("UPDATE intention_steps SET description=?,status=?,updated_event=?,evidence_event=? "
                           "WHERE id=? AND actor=?",
                           (description, status, event, citation, target_id, self.store.resident_id))
        elif kind in {"mail_send", "mail_reply"}:
            sent = db.execute("SELECT utc FROM events WHERE id=?", (event,)).fetchone()[0]
            mail.insert(db, event=event, sender=self.store.resident_id, recipient=recipient, body=body,
                        kind=data["mail_kind"], key=decision, sent=sent, reply=reply, thread=thread,
                        artifact=data.get("attachment"))
        elif kind == "mail_read":
            read_at = db.execute("SELECT utc FROM events WHERE id=?", (event,)).fetchone()[0]
            mail.read(db, self.store.resident_id, int(target), read_at)
        elif kind == "awaken":
            state["identity"]["description_event"] = event
            db.execute("INSERT INTO profile_history VALUES (?, ?, 'self', ?, ?, NULL)",
                       (event, self.store.resident_id, name, body))
            db.execute("INSERT INTO discovered_places VALUES (?, ?, ?)", (self.store.resident_id, state["place"], event))
            welcome.deliver(db, event, self.store.resident_id)
        elif kind in {"write", "craft", "reflect", "draft", "reading_note"}:
            shared = int(data.get("shared", False)) if kind not in {"reflect", "draft"} else 0
            form = {"reading_note": "note", "write": data.get("genre", "write")}.get(kind, kind)
            creation = f"{'draft' if kind == 'draft' else 'creation'}-{event}"
            db.execute("INSERT INTO artifacts VALUES(?,?,?,?,?,?,?,?)",
                       (creation, event, event, form, name, body, folder or "Unfiled", shared))
            making.record_version(db, creation, self.store.resident_id)
            if kind == "reading_note":
                db.execute("INSERT INTO reading_notes VALUES (?,?,?)", (creation, *reading_link))
        elif kind in {"organize", "revise", "finish_draft"}:
            if kind == "organize":
                draft = db.execute("SELECT kind FROM artifacts WHERE id=?", (target,)).fetchone()["kind"] == "draft"
                if draft and data.get("shared"):
                    raise Rejected("Finish the draft before sharing it.")
                db.execute("UPDATE artifacts SET folder=COALESCE(?,folder), shared=COALESCE(?,shared), updated_event=? "
                           "WHERE id=?", (folder or None, data.get("shared"), event, target))
            elif kind == "revise":
                db.execute("UPDATE artifacts SET title=?,body=?,updated_event=? WHERE id=?", (name, body, event, target))
            else:
                db.execute("UPDATE artifacts SET kind=?,shared=?,updated_event=? WHERE id=?",
                           (data["genre"], int(data.get("shared", False)), event, target))
            making.record_version(db, target, self.store.resident_id)
        elif kind in mimir.LOCAL_READS | {"bookmark"}:
            selected_page = state["activity"]["page"]
            db.execute("INSERT INTO reading_progress(actor,resource,page,bookmark,updated_event) VALUES (?,?,?,?,?) "
                       "ON CONFLICT(actor,resource) DO UPDATE SET page=excluded.page,"
                       "bookmark=COALESCE(excluded.bookmark,reading_progress.bookmark),updated_event=excluded.updated_event",
                       (self.store.resident_id, target, selected_page, selected_page if kind == "bookmark" else None, event))
            if kind != "bookmark":
                db.execute("INSERT OR IGNORE INTO local_passages VALUES (?,?,?,?)",
                           (self.store.resident_id, target, selected_page, event))
        elif kind in {"adopt", "name_companion", "meet_companion"}:
            actor = self.store.resident_id
            if kind == "adopt":
                companion.adopt(db, actor, event, state["tick"], name)
            else:
                record = companion.read(db, actor)
                if record is None:
                    raise Rejected("There is no companion to interact with.")
                if kind == "name_companion":
                    record["name"] = name
                elif target == "follow":
                    record["following"] = True
                    record["next_at"] = state["tick"]
                elif target == "rest":
                    record["following"] = False
                    record.pop("path", None)
                    record["state"] = "rest"
                    record["next_at"] = state["tick"] + 18
                else:
                    record["next_at"] = state["tick"] + 6
                    record["familiarity"] = min(100, record["familiarity"] + (2 if target == "play" else 1))
                companion.interaction(db, record, actor, event, target or kind)
                companion.save(db, record)
        elif kind in {"collect", "make", "plant", "place_piece", "tend", "proposal", "gift_piece", "accept_gift"}:
            try:
                self.finish_creative_action(db, state, kind, target, event, name, body, data)
            except making.MakingRejected as exc:
                raise Rejected(str(exc)) from exc
        elif kind in {"speak", "reply", "farewell"}:
            reply = int(target) if kind == "reply" else None
            visit = target if kind == "farewell" else self.presence.visit
            invitation = kind != "farewell" and (data.get("await_reply", False) or "?" in body)
            message = db.execute("INSERT INTO messages(event_id,speaker,body,reply_to) VALUES(?,?,?,?)",
                                 (event, "inhabitant", body, reply)).lastrowid
            db.execute("INSERT INTO live_turns(message,visit,awaits_reply) VALUES(?,?,?)",
                       (message, visit, int(invitation)))
            if reply is not None:
                db.execute("UPDATE messages SET pending=0 WHERE id=?", (reply,))
            if kind == "farewell":
                db.execute("UPDATE visits SET farewell_message=? WHERE id=?", (message, visit))
            else:
                self.presence.outbound(kind == "speak", invitation, state["config"].get("reply_grace", 90))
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
        return Outcome(event, summary, tuple(optional_memory_rejections))

    def prepare_intention(self, db, target, data, title, body, offered):
        actor = self.store.resident_id
        current = db.execute("SELECT title,note,link FROM intentions WHERE id=? AND actor=?", (target, actor)).fetchone()
        status = data.get("status", "active")
        if status not in mimir.INTENTION_STATUSES or (target and not current):
            raise Rejected("Choose an existing intention and an available status.")
        link = text(data, "link", 100, False) if "link" in data else (current["link"] if current else "")
        if link and (not current or link != current["link"]):
            source, _, key = link.partition(":")
            allowed = ((source == "artifact" and db.execute("SELECT 1 FROM artifacts WHERE id=?", (key,)).fetchone())
                       or (source == "book" and (f"read:{key}" in offered or db.execute(
                           "SELECT 1 FROM reading_progress WHERE actor=? AND resource=?", (actor, key)).fetchone()))
                       or (source == "archive" and db.execute("SELECT 1 FROM ia_books WHERE id=?", (key,)).fetchone()))
            if not allowed:
                raise Rejected("The intention link must refer to an available artifact or discovered book.")
        return title or current["title"], body or current["note"], status, link

    def act_intent_review(self, db, state, target, title, body, folder, data):
        count = db.execute("SELECT count(*) FROM intentions WHERE actor=?", (self.store.resident_id,)).fetchone()[0]
        following = state.get("intentions_offset", 0) + mimir.INTENTION_PAGE
        state["intentions_offset"] = following if following < count else 0
        finish(state, "reflecting", "Looking over personal intentions", 4)
        return "Reviewed another group of saved intentions.", None

    def act_awaken(self, db, state, target, title, body, folder, data):
        state["identity"] = {"id": self.store.resident_id, "name": title, "description": body,
                             **{key: [] for key in ("interest", "preference", "goal", "project", "relationship")}}
        finish(state, "awake", "Awake in The Hearth")
        return f"{title} chose a name and described themself.", ("self-description", body)

    def act_move(self, db, state, target, title, body, folder, data):
        places = self.world_definition.places if self.world_definition else PLACES
        connections = self.world_definition.connections if self.world_definition else APPROACHES
        paths = self.world_definition.paths if self.world_definition else PATHS
        start = state["place"]
        points = route(start, target, self.habitat.clear if self.habitat else None,
                       places=places, paths=paths, connections=connections)
        if not points or any(making.blocked(db, a, b) for a, b in zip(points, points[1:])):
            from .terrain import navigate
            destination = places[target]
            points = ([list(resident_position(state, places)), [destination["x"], destination["y"]]]
                      if self.world_definition and self.world_definition.world_type == "GINNUNGAGAP" else
                      navigate(resident_position(state, places), (destination["x"], destination["y"]),
                              clearance=lambda a, b: (not self.habitat or self.habitat.clear(a, b)) and not making.blocked(db, a, b))
                      )
        if not points:
            raise Rejected("No walkable route reaches that place.")
        distance = sum(math.dist(a, b) for a, b in zip(points, points[1:]))
        state["place"] = target
        finish(state, "moving", f"Walking to {places[target]['name']}", distance / 100, path=points, origin=start)
        summary = f"Set out from {places[start]['name']} for {places[target]['name']}."
        return summary, ("experience", summary)

    def act_idle(self, db, state, target, title, body, folder, data):
        finish(state, "idle", "Taking a quiet moment", 22)
        return "Chose to wait for a while.", None

    def act_rest(self, db, state, target, title, body, folder, data):
        places = self.world_definition.places if self.world_definition else PLACES
        where = {"home": "the bed", "garden": "the garden bench", "lookout": "the willow seat"}.get(state["place"],
                 f"a quiet place in {places[state['place']]['name']}")
        finish(state, "resting", f"Resting at {where}", 65)
        return f"Settled down to rest at {where}.", None

    def act_browse(self, db, state, target, title, body, folder, data):
        state["catalog_offset"] = 0
        results = self.archive.browse()[:CATALOG_PAGE]
        finish(state, "reading", "Browsing the archive catalog", 3, results=results)
        record_catalog(state, "page:0", results)
        return "Browsed the archive catalog.", None

    def act_catalog_next(self, db, state, target, title, body, folder, data):
        offset = state.get("catalog_offset", 0) + CATALOG_PAGE
        state["catalog_offset"] = offset
        results = self.archive.browse()[offset:offset + CATALOG_PAGE]
        finish(state, "reading", "Browsing the next catalog page", 3, results=results)
        record_catalog(state, f"page:{offset}", results)
        return "Browsed the next catalog page.", None

    def act_search(self, db, state, target, title, body, folder, data):
        query = text(data, "body", 160)
        hits = self.archive.search(query)
        finish(state, "researching", f"Searching the archive for {query}", 3, results=hits)
        record_catalog(state, f"search:{query.casefold()}", hits)
        return f"Searched for {query!r}. Found {len(hits)} matching works.", None

    def read_page(self, db, state, target, page):
        reading = self.archive.read(target)
        if not reading:
            raise Rejected("The reading is unavailable.")
        sections = pages(reading)
        if not 0 <= page < len(sections):
            raise Rejected("This section does not exist.")
        state["recent_readings"] = [target, *(key for key in state["recent_readings"] if key != target)][:6]
        finish(state, "reading", f"Reading {reading['title']}", 5, resource=target, page=page, pages=len(sections))
        return f"Opened {reading['title']} to read.", ("discovery", f"Read {reading['title']}. {sections[page]}")

    def act_read(self, db, state, target, title, body, folder, data):
        stored = db.execute("SELECT page FROM reading_progress WHERE actor=? AND resource=?",
                            (self.store.resident_id, target)).fetchone()
        return self.read_page(db, state, target, stored[0] if stored else 0)

    def act_read_unread(self, db, state, target, title, body, folder, data):
        work = self.archive.read(target)
        if not work:
            raise Rejected("The reading is unavailable.")
        _, page = mimir.local_progress(db, self.store.resident_id, target, len(pages(work)))
        if page is None:
            raise Rejected("Every page of this work already has a reading record.")
        return self.read_page(db, state, target, page)

    def act_next_page(self, db, state, target, title, body, folder, data):
        return self.read_page(db, state, target, state["activity"]["page"] + 1)

    def act_previous_page(self, db, state, target, title, body, folder, data):
        return self.read_page(db, state, target, state["activity"]["page"] - 1)

    def act_open_bookmark(self, db, state, target, title, body, folder, data):
        row = db.execute("SELECT bookmark FROM reading_progress WHERE actor=? AND resource=?",
                         (self.store.resident_id, target)).fetchone()
        if row is None or row["bookmark"] is None:
            raise Rejected("There is no bookmark for this work.")
        return self.read_page(db, state, target, row["bookmark"])

    def act_bookmark(self, db, state, target, title, body, folder, data):
        return "Bookmarked the current reading page.", None

    def act_reading_note(self, db, state, target, title, body, folder, data):
        finish(state, "writing", f"Writing {title}", writing_time(body))
        return f"Wrote the reading note {title!r}.", ("interpretation", body)

    def act_inspect(self, db, state, target, title, body, folder, data):
        obj = (self.world_definition.objects if self.world_definition else OBJECTS)[target]
        finish(state, "exploring", f"Looking at {obj['name']}", 2)
        return f"Examined {obj['name']}.", ("experience", obj["description"])

    def act_computer_open(self, db, state, target, title, body, folder, data):
        if self.computer_gateway is None:
            raise Rejected("The private computer service is unavailable.")
        state["computer_observation"] = self.computer_gateway.inspect()
        finish(state, "computing", "Inspecting the private computer", 2)
        return "Opened the private computer and inspected its capabilities.", None

    def act_computer_action(self, db, state, target, title, body, folder, data):
        if self.computer_gateway is None:
            raise Rejected("The private computer service is unavailable.")
        request_id = "decision-" + str(self._active_decision)
        result = self.computer_gateway.dispatch(data["operation"], data["arguments"], request_id)
        state["computer_observation"] = result
        finish(state, "computing", "Using the private computer", 2)
        return f"Computer operation {data['operation']} returned a structured receipt.", None

    def act_observe(self, db, state, target, title, body, folder, data):
        selection = next((item for item in visible_habitat(self.habitat, state) if item["id"] == target), None)
        if selection is None:
            raise Rejected("That part of the landscape is outside your view.")
        detail = f"I looked at the {selection['asset']} on {selection['ground']} ground."
        finish(state, "exploring", f"Looking at a {selection['asset']}", 4, resource=target)
        return detail, ("experience", detail)

    def act_observe_wildlife(self, db, state, target, title, body, folder, data):
        animal = next((item for item in visible_wildlife(state, self.wildlife()) if item["id"] == target), None)
        if not animal:
            raise Rejected("That animal is no longer visible.")
        finish(state, "exploring", f"Watching a {animal['species']}", 6)
        summary = f"Observed a {animal['species']} ({animal['state']})."
        return summary, ("experience", summary)

    def act_write(self, db, state, target, title, body, folder, data):
        location = "the local computer" if state["place"] == "home" else "the archive table"
        finish(state, "writing", f"Writing {title} at {location}", writing_time(body))
        return f"Created the document {title!r} at {location}.", ("experience", f"I created the document {title}.")

    def act_craft(self, db, state, target, title, body, folder, data):
        finish(state, "creating", f"Making {title} at the workbench", 5)
        return f"Created the object {title!r} at the workbench.", ("experience", f"I created the object {title}.")

    def act_reflect(self, db, state, target, title, body, folder, data):
        finish(state, "writing", "Writing in the personal journal", writing_time(body))
        return f"Added the journal entry {title!r}.", ("interpretation", body)

    def act_notebook_open(self, db, state, target, title, body, folder, data):
        if not self.world_definition or self.world_definition.world_type != "GINNUNGAGAP" or state["place"] != "home":
            raise Rejected("The private notebook is only available in the Ginnungagap starting room.")
        rows = db.execute(
            "SELECT e.summary,m.content FROM events e "
            "JOIN event_witnesses w ON w.event_id=e.id AND w.actor=? "
            "LEFT JOIN memories m ON m.event_id=e.id AND m.kind='interpretation' "
            "WHERE e.origin='inhabitant' AND e.kind='reflect' ORDER BY e.id DESC LIMIT 5",
            (self.store.resident_id,)).fetchall()
        finish(state, "reading", "Reading the private notebook", 2)
        if not rows:
            return "The notebook is empty. Use the private notebook entry action to write a note.", None
        notes = []
        budget = 1000
        for index, row in enumerate(rows, 1):
            summary = str(row["summary"] or "Private entry")[:100]
            content = str(row["content"] or "")[:200]
            item = f"{index}. {summary}: {content}".strip()
            if len(item) > budget:
                item = item[:budget]
            notes.append(item)
            budget -= len(item)
            if budget <= 0:
                break
        return "Private notebook entries (newest first):\n" + "\n".join(notes), None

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

    def act_read_welcome_letter(self, db, state, target, title, body, folder, data):
        letter = welcome.verify(db)
        if state["place"] != "home" or not letter:
            raise Rejected("The welcome letter is not available in this place.")
        finish(state, "reading", f"Reading {letter['title']}", 3, resource=letter["id"])
        return "Read the welcome letter left in The Hearth.", ("experience", f"Read {letter['title']}.")

    def act_organize(self, db, state, target, title, body, folder, data):
        if not folder and "shared" not in data:
            raise Rejected("Provide a folder or sharing setting.")
        item = db.execute("SELECT title FROM artifacts WHERE id=?", (target,)).fetchone()
        finish(state, "writing", f"Organizing {item['title']}", 3)
        return f"Updated the filing or sharing for {item['title']!r}.", None

    def act_speak(self, db, state, target, title, body, folder, data):
        state["relationship"]["exchanges"] += 1
        owner = state["visitor"]["name"]
        finish(state, "conversing", f"Talking with {owner}", 4)
        return f"Started a conversation with {owner}.", ("conversation", f"I said to {owner}: {body}")

    def act_reply(self, db, state, target, title, body, folder, data):
        _, memory = self.act_speak(db, state, target, title, body, folder, data)
        return f"Replied to {state['visitor']['name']}.", memory

    def act_draft(self, db, state, target, title, body, folder, data):
        finish(state, "writing", f"Drafting {title}", writing_time(body))
        return f"Started a private draft titled {title!r}.", ("experience", f"I started a draft titled {title}.")

    def act_revise(self, db, state, target, title, body, folder, data):
        finish(state, "writing", f"Revising {title}", writing_time(body))
        return f"Revised {title!r}.", ("experience", f"I revised {title}.")

    def act_finish_draft(self, db, state, target, title, body, folder, data):
        draft = db.execute("SELECT title FROM artifacts WHERE id=?", (target,)).fetchone()["title"]
        finish(state, "writing", f"Finishing {draft}", 4)
        return f"Finished the draft {draft!r}.", ("experience", f"I finished my draft {draft}.")

    def act_read_note(self, db, state, target, title, body, folder, data):
        note = db.execute("SELECT title,text FROM world_items WHERE id=? AND kind='note'", (target,)).fetchone()
        finish(state, "reading", "Reading a note left nearby", 3)
        return f"Read the note {note['title']!r}.", ("discovery", note["text"])

    @staticmethod
    def creative_activity(state, kind, target, title):
        labels = {
            "collect": ("exploring", "Collecting supplies", "Collected a supply in the world."),
            "make": ("creating", "Working at the bench", f"Made a {target.replace('_', ' ')}."),
            "plant": ("creating", "Planting", f"Planted a {target}."),
            "place_piece": ("creating", "Arranging the parcel", "Placed a handmade object."),
            "tend": ("creating", "Tending a plant", "Tended a garden plant."),
            "proposal": ("writing", "Writing a proposal", f"Submitted {title!r} for owner review."),
            "gift_piece": ("creating", "Preparing a gift", "Offered a handmade gift to the owner."),
            "accept_gift": ("exploring", "Accepting a gift", "Accepted supplies left by the owner."),
        }
        activity, label, summary = labels[kind]
        finish(state, activity, label, 4)
        return summary, ("experience", summary)

    def finish_creative_action(self, db, state, kind, target, event, title, body, data):
        import json

        resident = self.store.resident_id
        place = state["place"]
        here = resident_position(state)
        if kind == "collect":
            resource = dict(making.close_sites(self.habitat, state, db)).get(target)
            if resource is None:
                raise making.MakingRejected("This supply is no longer available nearby.")
            making.increment(db, resident, resource, 1)
            db.execute("INSERT INTO harvested VALUES (?,?,?)", (target, resident, event))
        elif kind == "make":
            for resource, units in making.RECIPES[target].items():
                making.increment(db, resident, resource, -units)
            asset, radius = making.PLACEABLE[target]
            making.make_item(db, event, resident, target, asset, target.replace("_", " ").title(), radius=radius)
        elif kind == "plant":
            resource, asset, radius = making.PLANTS[target]
            spot = making.placement(db, self.habitat, (data["x"], data["y"]), radius,
                                    place_id=place, near=here, pet=companion.read(db, resident))
            making.increment(db, resident, resource, -1)
            making.make_item(db, event, resident, target, asset, target.title(), spot=spot, radius=radius)
        elif kind == "place_piece":
            item = db.execute("SELECT radius,x,y FROM world_items WHERE id=? AND actor=?", (target, resident)).fetchone()
            if item["x"] is not None and math.dist(here, (item["x"], item["y"])) > 80:
                raise making.MakingRejected("Move closer to the object before relocating it.")
            spot = making.placement(db, self.habitat, (data["x"], data["y"]), item["radius"],
                                    place_id=place, near=here, omit=target, pet=companion.read(db, resident))
            db.execute("UPDATE world_items SET x=?,y=?,updated_event=? WHERE id=?", (*spot, event, target))
        elif kind == "tend":
            db.execute("UPDATE world_items SET growth=MIN(growth+1,3),"
                       "asset=CASE WHEN kind='tree' AND growth>=2 THEN 'deciduous' ELSE asset END,"
                       "updated_event=? WHERE id=? AND kind IN ('tree','flower')", (event, target))
        elif kind == "proposal":
            building = data["building"]
            if building not in making.BUILDING_KINDS:
                raise making.MakingRejected("Choose a supported proposal category.")
            pending = db.execute("SELECT count(*) FROM proposals WHERE actor=? AND status='pending'", (resident,)).fetchone()[0]
            if pending >= 8:
                raise making.MakingRejected("The owner has eight pending proposals.")
            db.execute("INSERT INTO proposals(id,actor,kind,title,body) VALUES (?,?,?,?,?)",
                       (event, resident, building, title, body))
        elif kind == "gift_piece":
            if db.execute("SELECT 1 FROM offerings WHERE item=? AND claimed_event IS NULL", (target,)).fetchone():
                raise making.MakingRejected("That object is already offered as a gift.")
            db.execute("INSERT INTO offerings VALUES (?,?,?,?,NULL)", (event, target, resident, state["visitor"]["id"]))
        elif kind == "accept_gift":
            gift = db.execute("SELECT o.id,w.text FROM offerings o JOIN world_items w ON o.item=w.id "
                              "WHERE o.item=? AND o.recipient=? AND o.claimed_event IS NULL", (target, resident)).fetchone()
            if not gift:
                raise making.MakingRejected("The gift is no longer available.")
            payload = json.loads(gift["text"])
            making.increment(db, resident, payload["material"], payload["units"])
            db.execute("UPDATE offerings SET claimed_event=? WHERE id=?", (event, gift["id"]))
            db.execute("UPDATE world_items SET x=NULL,y=NULL,actor=?,updated_event=? WHERE id=?",
                       (resident, event, target))

    def act_forecast(self, db, state, target, title, body, folder, data):
        if self.sky is None:
            raise Rejected("The weather screen is unavailable.")
        report = self.sky.view(state)
        finish(state, "weather", "Checking the terminal forecast", 3, weather=report)
        return "Consulted the Shared Sky terminal.", ("discovery", f"Terminal conditions: {report['label']}. "
                                                     f"Source: {report['source']} ({report['status']}).")

    def act_farewell(self, db, state, target, title, body, folder, data):
        return "Left a farewell in the conversation history.", ("conversation", f"I left a farewell: {body}")
