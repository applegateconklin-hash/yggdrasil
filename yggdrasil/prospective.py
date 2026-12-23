"""Resident-authored, optional prospective memories and factual exposure records."""

import json
from .memory import terms


VERSION = 1
MAX_RECALLED = 2
MAX_ACTIVE = 128
MIN_REPEAT_TICKS = 3600
LONG_TERM_TICKS = 86400
OPERATIONS = {"create", "revise", "defer", "abandon", "resume", "complete", "replace"}


def initialize(db):
    db.execute("""CREATE TABLE prospective_intentions (
      id INTEGER PRIMARY KEY REFERENCES intentions(id), version INTEGER NOT NULL CHECK(version=1),
      world_id TEXT NOT NULL, actor TEXT NOT NULL REFERENCES actors(id),
      source_event INTEGER NOT NULL REFERENCES events(id), source_kind TEXT NOT NULL,
      original_wording TEXT NOT NULL, current_wording TEXT NOT NULL, trigger_text TEXT NOT NULL,
      created_utc TEXT NOT NULL, created_tick REAL NOT NULL,
      related_intention INTEGER REFERENCES prospective_intentions(id)
    )""")
    db.execute("CREATE INDEX prospective_actor ON prospective_intentions(actor,id DESC)")
    db.execute("""CREATE TABLE prospective_revisions (
      id INTEGER PRIMARY KEY, intention_id INTEGER NOT NULL REFERENCES prospective_intentions(id),
      event_id INTEGER NOT NULL REFERENCES events(id), decision_id TEXT,
      world_id TEXT NOT NULL, actor TEXT NOT NULL, utc TEXT NOT NULL, tick REAL NOT NULL,
      operation TEXT NOT NULL, wording TEXT NOT NULL, trigger_text TEXT NOT NULL,
      status TEXT NOT NULL, defer_until REAL, evidence_event INTEGER REFERENCES events(id),
      related_intention INTEGER REFERENCES prospective_intentions(id),
      UNIQUE(intention_id,event_id)
    )""")
    db.execute("CREATE INDEX prospective_revisions_intention ON prospective_revisions(intention_id,id)")
    db.execute("""CREATE TABLE prospective_retrievals (
      id INTEGER PRIMARY KEY, intention_id INTEGER NOT NULL REFERENCES prospective_intentions(id),
      event_id INTEGER NOT NULL REFERENCES events(id), decision_id TEXT NOT NULL,
      world_id TEXT NOT NULL, actor TEXT NOT NULL, utc TEXT NOT NULL, tick REAL NOT NULL,
      eligible INTEGER NOT NULL, selected INTEGER NOT NULL, included INTEGER NOT NULL,
      score INTEGER NOT NULL, reason TEXT NOT NULL, trigger_match TEXT NOT NULL,
      selected_action TEXT, UNIQUE(intention_id,decision_id)
    )""")
    db.execute("CREATE INDEX prospective_retrievals_intention ON prospective_retrievals(intention_id,id DESC)")


def enabled(config):
    return config.get("prospective_memory", False) is True


def _lex(value, limit):
    def root(word):
        if word.endswith("ing") and len(word) > 6:
            base = word[:-3]
            return base[:-1] if len(base) > 3 and base[-1:] == base[-2:-1] else base
        if word.endswith("ed") and len(word) > 5:
            return word[:-2]
        return word[:-1] if word.endswith("s") and len(word) > 5 else word
    return {root(word) for word in terms(value, limit)}


def output_schema():
    return {"type": "object", "properties": {
        "operation": {"enum": sorted(OPERATIONS)}, "id": {"type": "integer"},
        "wording": {"type": "string"}, "trigger": {"type": "string"},
        "defer_until": {"type": "number"}, "evidence": {"type": "integer"},
        "related_id": {"type": "integer"},
    }, "required": ["operation"], "additionalProperties": False}


def offered_schema(visible_ids):
    """Offer creation and only revisions of IDs actually exposed this turn."""
    states = (visible_ids.items() if isinstance(visible_ids, dict)
              else ((item, "active") for item in visible_ids))
    by_state = {"active": set(), "paused": set(), "abandoned": set()}
    for identifier, status in states:
        if type(identifier) is int and identifier > 0 and status in by_state:
            by_state[status].add(identifier)
    create = {"type": "object", "properties": {
        "operation": {"enum": ["create"]}, "wording": {"type": "string"},
        "trigger": {"type": "string"}},
        "required": ["operation", "wording"], "additionalProperties": False}
    forms = [create]
    for status, operations in (("active", ("revise", "defer", "abandon", "complete")),
                               ("paused", ("revise", "abandon", "resume", "complete")),
                               ("abandoned", ("resume",))):
        if by_state[status]:
            forms.append({"type": "object", "properties": {
                **output_schema()["properties"], "operation": {"enum": list(operations)},
                "id": {"type": "integer", "enum": sorted(by_state[status])}},
                "required": ["operation", "id"], "additionalProperties": False})
    ids = sorted(set().union(*by_state.values()))
    if not ids:
        return create
    replace = {"type": "object", "properties": {
        "operation": {"enum": ["replace"]}, "related_id": {"type": "integer", "enum": ids},
        "wording": {"type": "string"}, "trigger": {"type": "string"}},
        "required": ["operation", "related_id", "wording"], "additionalProperties": False}
    forms.append(replace)
    return {"anyOf": forms}


def _written(value, label, *, required=False, limit=400):
    if not isinstance(value, str) or (required and not value.strip()) or len(value) > limit:
        raise ValueError(f"{label} must be resident-authored text of at most {limit} characters.")
    return value.strip()


def validate(db, actor, data, *, action, body, tick):
    if not isinstance(data, dict) or data.keys() - {"operation", "id", "wording", "trigger", "defer_until", "evidence", "related_id"}:
        raise ValueError("Invalid prospective memory fields.")
    operation = data.get("operation")
    if operation not in OPERATIONS:
        raise ValueError("Choose a prospective memory operation.")
    creating = operation in {"create", "replace"}
    identifier = data.get("id")
    if creating and identifier is not None or not creating and (type(identifier) is not int or identifier <= 0):
        raise ValueError("Choose an existing intention for this revision.")
    current = None
    if not creating:
        current = db.execute("SELECT p.id,p.current_wording,p.trigger_text,i.status,p.source_event "
                             "FROM prospective_intentions p JOIN intentions i ON i.id=p.id "
                             "WHERE p.id=? AND p.actor=?", (identifier, actor)).fetchone()
        if current is None:
            raise ValueError("The intention is unavailable to this resident.")
        allowed_status = {"revise": {"active", "paused"}, "defer": {"active"},
                          "abandon": {"active", "paused"}, "resume": {"paused", "abandoned"},
                          "complete": {"active", "paused"}}
        if current["status"] not in allowed_status[operation]:
            raise ValueError("The intention operation is unavailable in its current state.")
    wording = _written(data.get("wording", ""), "Intention wording", required=creating)
    trigger = _written(data.get("trigger", current["trigger_text"] if current else ""), "Trigger", limit=160)
    if not wording and current:
        wording = current["current_wording"]
    if action == "reflect" and creating and wording.casefold() not in body.casefold():
        raise ValueError("A journal-linked intention must quote the resident's authored entry.")
    defer_until = data.get("defer_until")
    if defer_until is not None and (type(defer_until) not in {int, float} or not tick < defer_until < tick + 10 * 365 * 86400):
        raise ValueError("Deferral must cite a future world tick.")
    if operation != "defer" and defer_until is not None:
        raise ValueError("Only a deferral can set a return time.")
    evidence = data.get("evidence")
    if operation == "complete":
        if type(evidence) is not int or evidence <= current["source_event"]:
            raise ValueError("Completion needs a later observed world event.")
        proof = db.execute("SELECT e.origin,e.kind FROM events e JOIN event_witnesses w "
                           "ON w.event_id=e.id WHERE e.id=? AND w.actor=?", (evidence, actor)).fetchone()
        if proof is None or proof["origin"] not in {"inhabitant", "world"} or proof["kind"] in {"reflect", "remember", "profile", "intent_start", "intent_update"}:
            raise ValueError("Completion evidence must be an observed performed action or world event.")
    elif evidence is not None:
        raise ValueError("Only completion accepts an evidence event.")
    related = data.get("related_id")
    if related is not None and (type(related) is not int or not db.execute(
            "SELECT 1 FROM prospective_intentions WHERE id=? AND actor=?", (related, actor)).fetchone()):
        raise ValueError("Related intention is unavailable.")
    if operation == "replace" and related is None:
        raise ValueError("Replacement must identify the earlier intention.")
    if creating and db.execute("SELECT count(*) FROM prospective_intentions p JOIN intentions i ON i.id=p.id "
                               "WHERE p.actor=? AND i.status='active'", (actor,)).fetchone()[0] >= MAX_ACTIVE:
        raise ValueError("Review existing intentions before adding more active ones.")
    status = {"create": "active", "replace": "active", "revise": current["status"] if current else "active",
              "defer": "paused", "abandon": "abandoned", "resume": "active", "complete": "completed"}[operation]
    return {"operation": operation, "id": identifier, "wording": wording, "trigger": trigger,
            "status": status, "defer_until": defer_until, "evidence": evidence, "related_id": related}


def persist(db, store, state, event, decision, item, *, action):
    row = db.execute("SELECT utc,tick FROM events WHERE id=?", (event,)).fetchone()
    actor, world = store.resident_id, store.world_id
    identifier = item["id"] or event
    if item["id"] is None:
        title = item["wording"][:100]
        db.execute("INSERT INTO intentions(id,actor,title,note,status,link,updated_event) VALUES (?,?,?,?,?,?,?)",
                   (identifier, actor, title, item["wording"], item["status"], "", event))
        db.execute("INSERT INTO prospective_intentions VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                   (identifier, VERSION, world, actor, event, "journal" if action == "reflect" else "structured_output",
                    item["wording"], item["wording"], item["trigger"], row["utc"], row["tick"], item["related_id"]))
    else:
        db.execute("UPDATE intentions SET title=?,note=?,status=?,updated_event=? WHERE id=? AND actor=?",
                   (item["wording"][:100], item["wording"], item["status"], event, identifier, actor))
        db.execute("UPDATE prospective_intentions SET current_wording=?,trigger_text=? WHERE id=?",
                   (item["wording"], item["trigger"], identifier))
    if item["operation"] == "replace":
        db.execute("UPDATE intentions SET status='abandoned',updated_event=? WHERE id=? AND actor=?",
                   (event, item["related_id"], actor))
        previous = db.execute("SELECT current_wording,trigger_text FROM prospective_intentions WHERE id=?",
                              (item["related_id"],)).fetchone()
        db.execute("INSERT INTO prospective_revisions(intention_id,event_id,decision_id,world_id,actor,utc,tick,operation,wording,trigger_text,status,related_intention) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                   (item["related_id"], event, decision, world, actor, row["utc"], row["tick"],
                    "replaced", previous["current_wording"], previous["trigger_text"], "abandoned", identifier))
    db.execute("INSERT INTO prospective_revisions(intention_id,event_id,decision_id,world_id,actor,utc,tick,operation,wording,trigger_text,status,defer_until,evidence_event,related_intention) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (identifier, event, decision, world, actor, row["utc"], row["tick"], item["operation"],
                item["wording"], item["trigger"], item["status"], item["defer_until"], item["evidence"], item["related_id"]))
    return identifier


def attach_existing(db, store, state, event, decision, *, operation, wording, trigger="", identifier=None,
                    evidence=None, defer_until=None):
    """Extend an explicit MIMIR intent without replacing its existing action semantics."""
    row = db.execute("SELECT utc,tick FROM events WHERE id=?", (event,)).fetchone()
    actor, world = store.resident_id, store.world_id
    identifier = identifier or event
    if operation == "create":
        db.execute("INSERT INTO prospective_intentions VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL)",
                   (identifier, VERSION, world, actor, event, "explicit_intent_start", wording, wording,
                    trigger, row["utc"], row["tick"]))
    else:
        existing = db.execute("SELECT trigger_text FROM prospective_intentions WHERE id=? AND actor=?",
                              (identifier, actor)).fetchone()
        if not existing:
            return
        trigger = trigger or existing["trigger_text"]
        db.execute("UPDATE prospective_intentions SET current_wording=?,trigger_text=? WHERE id=?",
                   (wording, trigger, identifier))
    status = db.execute("SELECT status FROM intentions WHERE id=?", (identifier,)).fetchone()[0]
    db.execute("INSERT INTO prospective_revisions(intention_id,event_id,decision_id,world_id,actor,utc,tick,operation,wording,trigger_text,status,defer_until,evidence_event) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (identifier, event, decision, world, actor, row["utc"], row["tick"], operation,
                wording, trigger, status, defer_until, evidence))


def retrieve(db, state, actor, world, cues):
    """Select at most two relevant, neutral memories; return a complete candidate audit."""
    tick = state["tick"]
    cue_terms = _lex(cues, 96)
    rows = db.execute("SELECT p.id,p.current_wording,p.trigger_text,p.source_event,p.created_tick,i.status "
                      "FROM prospective_intentions p JOIN intentions i ON i.id=p.id "
                      "WHERE p.actor=? AND p.world_id=? AND i.status IN ('active','paused') ORDER BY p.id",
                      (actor, world)).fetchall()
    audit = []
    for row in rows:
        last = db.execute("SELECT tick FROM prospective_retrievals WHERE intention_id=? AND included=1 "
                          "ORDER BY id DESC LIMIT 1", (row["id"],)).fetchone()
        deferred = db.execute("SELECT defer_until FROM prospective_revisions WHERE intention_id=? "
                              "ORDER BY id DESC LIMIT 1", (row["id"],)).fetchone()
        trigger_words = _lex(row["trigger_text"], 24)
        wording_words = _lex(row["current_wording"], 64)
        trigger_hit = sorted(trigger_words & cue_terms)
        semantic_hit = sorted(wording_words & cue_terms)
        score = 4 * len(trigger_hit) + len(semantic_hit)
        reason = "eligible"
        due = row["status"] == "paused" and deferred and deferred["defer_until"] is not None and tick >= deferred["defer_until"]
        if due:
            score = max(score, 4)
            trigger_hit.append("resident_specified_time")
        if row["status"] == "paused" and not due:
            reason = "deferred" if deferred and deferred["defer_until"] is not None else "paused"
        elif last and tick - last["tick"] < MIN_REPEAT_TICKS:
            reason = "cooldown"
        elif score < 2 and not trigger_hit and tick - row["created_tick"] < LONG_TERM_TICKS:
            reason = "no_context_match"
        elif score < 2 and not trigger_hit and last and tick - last["tick"] < LONG_TERM_TICKS:
            reason = "long_term_cooldown"
        audit.append({"id": row["id"], "source_event": row["source_event"], "wording": row["current_wording"],
                      "trigger": row["trigger_text"], "status": row["status"], "score": score,
                      "reason": reason, "trigger_match": ",".join(trigger_hit), "selected": False,
                      "eligible": reason == "eligible"})
    eligible = sorted((a for a in audit if a["eligible"]), key=lambda a: (-a["score"], a["id"]))
    selected = eligible[:MAX_RECALLED]
    for item in selected:
        item["selected"] = True
    for item in eligible[MAX_RECALLED:]:
        item["reason"] = "exposure_limit"
    presented = [{"intention_id": a["id"], "source_event": a["source_event"],
                  "basis": "previously resident-authored intention", "wording": a["wording"][:220],
                  "trigger": a["trigger"][:100]}
                 for a in selected]
    return presented, audit


def record_retrievals(db, store, state, decision, event, audit, included_ids, selected_action):
    row = db.execute("SELECT utc,tick FROM events WHERE id=?", (event,)).fetchone()
    for item in audit:
        included = item["id"] in included_ids
        reason = item["reason"] if not item["selected"] else ("included" if included else "context_budget")
        db.execute("INSERT INTO prospective_retrievals(intention_id,event_id,decision_id,world_id,actor,utc,tick,eligible,selected,included,score,reason,trigger_match,selected_action) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                   "ON CONFLICT(intention_id,decision_id) DO UPDATE SET event_id=excluded.event_id, "
                   "utc=excluded.utc,tick=excluded.tick,eligible=excluded.eligible,selected=excluded.selected, "
                   "included=excluded.included,score=excluded.score,reason=excluded.reason, "
                   "trigger_match=excluded.trigger_match,selected_action=excluded.selected_action",
                   (item["id"], event, decision, store.world_id, store.resident_id, row["utc"], row["tick"],
                    int(item["eligible"]), int(item["selected"]), int(included), item["score"], reason,
                    item["trigger_match"], selected_action))
