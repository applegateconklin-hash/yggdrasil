"""Optional resident-authored significance, with bounded factual recall."""

import json

from .memory import terms


VERSION = 1
MAX_VISIBLE = 2
MAX_ACTIVE = 256
COOLDOWN_TICKS = 3600
OPERATIONS = {"create", "revise", "release", "resume"}
SUBJECT_TYPES = {"object", "artifact", "book", "passage", "place", "animal", "resident",
                 "visitor", "conversation", "letter", "activity", "experience", "discovery",
                 "idea", "accomplishment", "attempt", "memory", "project", "condition",
                 "moment", "other"}


def initialize(db):
    db.execute("""CREATE TABLE associations (
      id INTEGER PRIMARY KEY, version INTEGER NOT NULL CHECK(version=1),
      world_id TEXT NOT NULL, actor TEXT NOT NULL REFERENCES actors(id),
      subject_type TEXT NOT NULL, subject_id TEXT NOT NULL,
      source_event INTEGER NOT NULL REFERENCES events(id), source_decision TEXT,
      source_kind TEXT NOT NULL, original_wording TEXT NOT NULL,
      current_wording TEXT NOT NULL, current_reason TEXT NOT NULL,
      uncertain INTEGER NOT NULL CHECK(uncertain IN (0,1)),
      disposition TEXT NOT NULL CHECK(disposition IN ('active','released')),
      created_utc TEXT NOT NULL, created_tick REAL NOT NULL,
      UNIQUE(actor,source_event))""")
    db.execute("CREATE INDEX associations_subject ON associations(actor,subject_type,subject_id)")
    db.execute("CREATE INDEX associations_actor ON associations(actor,disposition,id)")
    db.execute("""CREATE TABLE association_revisions (
      id INTEGER PRIMARY KEY, association_id INTEGER NOT NULL REFERENCES associations(id),
      event_id INTEGER NOT NULL REFERENCES events(id), decision_id TEXT,
      world_id TEXT NOT NULL, actor TEXT NOT NULL, utc TEXT NOT NULL, tick REAL NOT NULL,
      operation TEXT NOT NULL, wording TEXT NOT NULL, reason TEXT NOT NULL,
      uncertain INTEGER NOT NULL CHECK(uncertain IN (0,1)),
      disposition TEXT NOT NULL, source_kind TEXT NOT NULL,
      UNIQUE(association_id,event_id))""")
    db.execute("CREATE INDEX association_revisions_link ON association_revisions(association_id,id)")
    db.execute("""CREATE TABLE association_links (
      association_id INTEGER NOT NULL REFERENCES associations(id),
      related_type TEXT NOT NULL, related_id TEXT NOT NULL,
      source_event INTEGER NOT NULL REFERENCES events(id),
      active INTEGER NOT NULL CHECK(active IN (0,1)),
      retired_event INTEGER REFERENCES events(id),
      PRIMARY KEY(association_id,related_type,related_id)) WITHOUT ROWID""")
    db.execute("CREATE INDEX association_links_cue ON association_links(related_type,related_id)")
    db.execute("""CREATE TABLE association_retrievals (
      id INTEGER PRIMARY KEY, association_id INTEGER NOT NULL REFERENCES associations(id),
      event_id INTEGER NOT NULL REFERENCES events(id), decision_id TEXT NOT NULL,
      world_id TEXT NOT NULL, actor TEXT NOT NULL, utc TEXT NOT NULL, tick REAL NOT NULL,
      cue TEXT NOT NULL, score INTEGER NOT NULL, reason TEXT NOT NULL,
      selected INTEGER NOT NULL, included INTEGER NOT NULL, selected_action TEXT,
      UNIQUE(association_id,decision_id))""")
    db.execute("CREATE INDEX association_retrievals_link ON association_retrievals(association_id,id DESC)")


def enabled(config):
    return config.get("associative_memory", False) is True


def output_schema():
    return {"type": "object", "properties": {
        "operation": {"enum": sorted(OPERATIONS)}, "id": {"type": "integer"},
        "subject_type": {"enum": sorted(SUBJECT_TYPES)}, "subject_id": {"type": "string"},
        "wording": {"type": "string"}, "reason": {"type": "string"},
        "uncertain": {"type": "boolean"},
        "related": {"type": "array", "maxItems": 4, "items": {"type": "object", "properties": {
            "type": {"enum": sorted(SUBJECT_TYPES)}, "id": {"type": "string"}},
            "required": ["type", "id"], "additionalProperties": False}},
    }, "required": ["operation"], "additionalProperties": False}


def offered_schema(visible_ids):
    """Offer creation and only revisions of associations exposed this turn."""
    states = (visible_ids.items() if isinstance(visible_ids, dict)
              else ((item, "active") for item in visible_ids))
    by_state = {"active": set(), "released": set()}
    for identifier, disposition in states:
        if type(identifier) is int and identifier > 0 and disposition in by_state:
            by_state[disposition].add(identifier)
    properties = output_schema()["properties"]
    create = {"type": "object", "properties": {key: value for key, value in properties.items()
              if key != "id"}, "required": ["operation", "subject_type", "subject_id", "wording"],
              "additionalProperties": False}
    create["properties"]["operation"] = {"enum": ["create"]}
    if not any(by_state.values()):
        return create
    forms = [create]
    for disposition, operations in (("active", ("revise", "release")),
                                    ("released", ("resume",))):
        if by_state[disposition]:
            forms.append({"type": "object", "properties": {**properties,
                          "operation": {"enum": list(operations)},
                          "id": {"type": "integer", "enum": sorted(by_state[disposition])}},
                          "required": ["operation", "id"], "additionalProperties": False})
    return {"anyOf": forms}


def _written(value, label, limit, required=False):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ValueError(f"{label} must be resident-authored text of at most {limit} characters.")
    return value.strip()


def validate(db, actor, data, *, action, body):
    allowed = {"operation", "id", "subject_type", "subject_id", "wording", "reason", "uncertain", "related"}
    if not isinstance(data, dict) or data.keys() - allowed or data.get("operation") not in OPERATIONS:
        raise ValueError("Invalid association operation or fields.")
    operation = data["operation"]
    identifier = data.get("id")
    current = None
    if operation == "create":
        if identifier is not None:
            raise ValueError("A new association cannot name an existing ID.")
        if db.execute("SELECT count(*) FROM associations WHERE actor=? AND disposition='active'",
                      (actor,)).fetchone()[0] >= MAX_ACTIVE:
            raise ValueError("Review existing associations before adding more.")
    else:
        if type(identifier) is not int or identifier <= 0:
            raise ValueError("Choose an existing association.")
        current = db.execute("SELECT * FROM associations WHERE id=? AND actor=?",
                             (identifier, actor)).fetchone()
        if not current:
            raise ValueError("The association is unavailable to this resident.")
    subject_type = data.get("subject_type", current["subject_type"] if current else None)
    subject_id = _written(data.get("subject_id", current["subject_id"] if current else ""),
                          "Subject ID", 160, True)
    if subject_type not in SUBJECT_TYPES:
        raise ValueError("Choose a supported subject type.")
    if current and (subject_type, subject_id) != (current["subject_type"], current["subject_id"]):
        raise ValueError("An association's subject identity cannot be changed.")
    wording = _written(data.get("wording", current["current_wording"] if current else ""),
                       "Association wording", 400, True)
    reason = _written(data.get("reason", current["current_reason"] if current else ""),
                      "Association reason", 400)
    if action == "reflect" and operation == "create" and wording.casefold() not in body.casefold():
        raise ValueError("A journal-linked association must quote the resident's authored entry.")
    uncertain = data.get("uncertain", bool(current["uncertain"]) if current else False)
    if type(uncertain) is not bool:
        raise ValueError("Uncertainty must be a boolean.")
    related = data.get("related", [])
    if not isinstance(related, list) or len(related) > 4:
        raise ValueError("At most four related subjects may be named.")
    normalized = []
    for item in related:
        if not isinstance(item, dict) or set(item) != {"type", "id"} or item["type"] not in SUBJECT_TYPES:
            raise ValueError("Invalid related subject.")
        normalized.append((item["type"], _written(item["id"], "Related ID", 160, True)))
    if current and ((operation in {"revise", "release"} and current["disposition"] != "active")
                    or (operation == "resume" and current["disposition"] != "released")):
        raise ValueError("The association operation is unavailable in its current state.")
    return {"operation": operation, "id": identifier, "subject_type": subject_type,
            "subject_id": subject_id, "wording": wording, "reason": reason,
            "uncertain": uncertain, "related": normalized,
            "replace_links": "related" in data,
            "disposition": "released" if operation == "release" else "active"}


def persist(db, store, event, decision, item, *, action):
    row = db.execute("SELECT utc,tick FROM events WHERE id=?", (event,)).fetchone()
    actor, world = store.resident_id, store.world_id
    identifier = item["id"] or event
    if item["id"] is None:
        db.execute("INSERT INTO associations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (identifier, VERSION, world, actor, item["subject_type"], item["subject_id"],
                    event, decision, "journal" if action == "reflect" else "structured_output",
                    item["wording"], item["wording"], item["reason"], int(item["uncertain"]),
                    item["disposition"], row["utc"], row["tick"]))
    else:
        db.execute("UPDATE associations SET current_wording=?,current_reason=?,uncertain=?,disposition=? "
                   "WHERE id=? AND actor=?", (item["wording"], item["reason"], int(item["uncertain"]),
                                          item["disposition"], identifier, actor))
    db.execute("INSERT INTO association_revisions "
               "(association_id,event_id,decision_id,world_id,actor,utc,tick,operation,wording,reason,uncertain,disposition,source_kind) "
               "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (identifier, event, decision, world, actor, row["utc"], row["tick"],
                item["operation"], item["wording"], item["reason"], int(item["uncertain"]),
                item["disposition"], "journal" if action == "reflect" else "structured_output"))
    if item["replace_links"]:
        for link in db.execute("SELECT related_type,related_id FROM association_links "
                               "WHERE association_id=? AND active=1", (identifier,)).fetchall():
            if (link["related_type"], link["related_id"]) not in item["related"]:
                db.execute("UPDATE association_links SET active=0,retired_event=? "
                           "WHERE association_id=? AND related_type=? AND related_id=?",
                           (event, identifier, link["related_type"], link["related_id"]))
        for related_type, related_id in item["related"]:
            db.execute("INSERT INTO association_links VALUES (?,?,?,?,1,NULL) "
                       "ON CONFLICT(association_id,related_type,related_id) DO UPDATE SET "
                       "active=1,retired_event=NULL", (identifier, related_type, related_id, event))
    return identifier


def retrieve(db, state, actor, world, cues):
    """Return direct and one-hop grounded recall; no emotion or action inference."""
    cue_words = set(terms(cues, 96))
    rows = db.execute("SELECT * FROM associations WHERE actor=? AND world_id=? AND disposition='active' "
                      "ORDER BY id DESC LIMIT ?", (actor, world, MAX_ACTIVE)).fetchall()
    audit = []
    for row in rows:
        links = db.execute("SELECT related_type,related_id FROM association_links WHERE association_id=? AND active=1",
                           (row["id"],)).fetchall()
        direct = set(terms(row["subject_id"], 20)) & cue_words
        related = set().union(*(set(terms(link["related_id"], 20)) for link in links)) & cue_words if links else set()
        wording = set(terms(row["current_wording"] + " " + row["current_reason"], 60)) & cue_words
        score = 4 * len(direct) + 2 * len(related) + len(wording)
        last = db.execute("SELECT tick FROM association_retrievals WHERE association_id=? AND included=1 "
                          "ORDER BY id DESC LIMIT 1", (row["id"],)).fetchone()
        reason = "eligible" if score >= 2 and (direct or related or len(wording) >= 2) else "no_context_match"
        if last and state["tick"] - last["tick"] < COOLDOWN_TICKS:
            reason = "cooldown"
        audit.append({"id": row["id"], "source_event": row["source_event"],
                      "subject_type": row["subject_type"], "subject_id": row["subject_id"],
                      "wording": row["current_wording"], "reason_text": row["current_reason"],
                      "uncertain": bool(row["uncertain"]), "score": score, "reason": reason,
                      "cue": ",".join(sorted(direct | related | wording))[:160], "selected": False})
    chosen = sorted((item for item in audit if item["reason"] == "eligible"),
                    key=lambda item: (-item["score"], item["id"]))[:MAX_VISIBLE]
    for item in chosen:
        item["selected"] = True
    for item in audit:
        if item["reason"] == "eligible" and not item["selected"]:
            item["reason"] = "exposure_limit"
    shown = [{"association_id": item["id"], "source_event": item["source_event"],
              "subject_type": item["subject_type"], "subject_id": item["subject_id"],
              "basis": "resident-authored association", "wording": item["wording"][:220],
              "reason": item["reason_text"][:180], "uncertain": item["uncertain"]}
             for item in chosen]
    return shown, audit


def record_retrievals(db, store, state, decision, event, audit, included_ids, selected_action):
    row = db.execute("SELECT utc,tick FROM events WHERE id=?", (event,)).fetchone()
    for item in audit:
        included = item["id"] in included_ids
        reason = "included" if included else "context_budget" if item["selected"] else item["reason"]
        db.execute("INSERT INTO association_retrievals "
                   "(association_id,event_id,decision_id,world_id,actor,utc,tick,cue,score,reason,selected,included,selected_action) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(association_id,decision_id) DO UPDATE SET "
                   "event_id=excluded.event_id,utc=excluded.utc,tick=excluded.tick,reason=excluded.reason,"
                   "included=excluded.included,selected_action=excluded.selected_action",
                   (item["id"], event, decision, store.world_id, store.resident_id, row["utc"], row["tick"],
                    item["cue"], item["score"], reason, int(item["selected"]), int(included), selected_action))
