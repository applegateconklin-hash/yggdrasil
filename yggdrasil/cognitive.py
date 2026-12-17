"""Optional, factual cognitive projections. Events and authored records remain authoritative."""

import json
from collections import Counter, defaultdict

from .memory import memory_basis, memory_category, passage_signature, similar, terms

SWITCHES = ("memory", "working", "procedural", "curiosity", "interests", "intentions", "learning")
MAX_EPISODES = 6
MAX_EVENTS = 256
WINDOWS = (("recent", 7200), ("day", 86400), ("long", 604800))


def flags(config):
    chosen = config.get("cognitive", {})
    if not isinstance(chosen, dict) or any(k not in SWITCHES or type(v) is not bool
                                            for k, v in chosen.items()):
        raise ValueError("Invalid cognitive subsystem configuration.")
    return {key: chosen.get(key, False) for key in SWITCHES}


def initialize(db):
    db.execute("""CREATE TABLE cognitive_memory_index (
      memory_id INTEGER PRIMARY KEY REFERENCES memories(id) ON DELETE CASCADE,
      actor TEXT NOT NULL REFERENCES actors(id),
      source_event INTEGER NOT NULL REFERENCES events(id),
      category TEXT NOT NULL, basis TEXT NOT NULL, terms TEXT NOT NULL
    )""")
    db.execute("CREATE INDEX cognitive_memory_actor ON cognitive_memory_index(actor, source_event DESC)")
    db.execute("""CREATE TABLE intention_steps (
      id INTEGER PRIMARY KEY, intention INTEGER NOT NULL REFERENCES intentions(id),
      actor TEXT NOT NULL REFERENCES actors(id), description TEXT NOT NULL,
      expected_choice TEXT NOT NULL DEFAULT '', status TEXT NOT NULL
        CHECK(status IN ('open','completed','abandoned')),
      created_event INTEGER NOT NULL REFERENCES events(id),
      updated_event INTEGER NOT NULL REFERENCES events(id),
      evidence_event INTEGER REFERENCES events(id)
    )""")
    db.execute("CREATE INDEX intention_steps_actor ON intention_steps(actor, intention, id)")
    rebuild_memory_index(db)


def rebuild_memory_index(db):
    """Rebuild only derived records; never rewrite an original memory or event."""
    db.execute("DELETE FROM cognitive_memory_index")
    rows = db.execute(
        "SELECT m.id,m.event_id,m.kind,m.content,o.actor,e.kind AS action,e.origin,e.details "
        "FROM memories m JOIN memory_owners o ON o.memory_id=m.id "
        "JOIN events e ON e.id=m.event_id ORDER BY m.id").fetchall()
    for row in rows:
        item = {"kind": row[2], "action": row[5],
                "category": json.loads(row[7]).get("category")}
        category = memory_category(item)
        basis = ("authored" if row[5] == "reflect" else memory_basis(row[2], row[6]))
        db.execute("INSERT INTO cognitive_memory_index VALUES (?,?,?,?,?,?)",
                   (row[0], row[4], row[1], category, basis,
                    json.dumps(terms(row[3], 96))))
    return len(rows)


def index_one(db, memory_id, actor):
    row = db.execute("SELECT m.event_id,m.kind,m.content,e.kind AS action,e.origin,e.details "
                     "FROM memories m JOIN events e ON e.id=m.event_id WHERE m.id=?",
                     (memory_id,)).fetchone()
    item = dict(row)
    item["category"] = json.loads(row["details"]).get("category")
    db.execute("INSERT INTO cognitive_memory_index VALUES (?,?,?,?,?,?)",
               (memory_id, actor, row["event_id"], memory_category(item),
                "authored" if row["action"] == "reflect" else memory_basis(row["kind"], row["origin"]),
                json.dumps(terms(row["content"], 96))))


def episodes(db, actor, topic, tick):
    cues = set(terms(topic, 24))
    rows = db.execute(
        "SELECT i.source_event,i.category,i.basis,i.terms,m.content,e.tick "
        "FROM cognitive_memory_index i JOIN memories m ON m.id=i.memory_id "
        "JOIN events e ON e.id=i.source_event WHERE i.actor=? "
        "ORDER BY i.source_event DESC LIMIT 256", (actor,)).fetchall()
    scored = []
    for row in rows:
        overlap = len(cues & set(json.loads(row["terms"])))
        age = max(0, tick - row["tick"])
        score = overlap * 4 + 1 / (1 + age / 86400)
        scored.append((score, row))
    counts, signatures, chosen = Counter(), defaultdict(list), []
    for _, row in sorted(scored, key=lambda value: (-value[0], -value[1]["source_event"])):
        category = row["category"]
        if counts[category] >= (1 if category == "journal" else 2):
            continue
        signature = passage_signature(row["content"])
        if any(similar(signature, prior) for prior in signatures[category]):
            continue
        signatures[category].append(signature)
        counts[category] += 1
        chosen.append({"source_event": row["source_event"], "category": category,
                       "basis": row["basis"], "content": row["content"][:280]})
        if len(chosen) == MAX_EPISODES:
            break
    return chosen


def resident_events(db, actor):
    return db.execute(
        "SELECT e.id,e.tick,e.kind,e.details,a.body AS authored_body FROM events e "
        "JOIN event_witnesses w ON w.event_id=e.id "
        "LEFT JOIN artifacts a ON a.event_id=e.id AND a.kind='reflect' "
        "WHERE w.actor=? AND e.origin='inhabitant' "
        "ORDER BY e.id DESC LIMIT ?", (actor, MAX_EVENTS)).fetchall()


def event_key(row):
    details = json.loads(row["details"])
    choice = details.get("choice", row["kind"])
    subject = details.get("subject") or details.get("reading_source") or ""
    return choice, str(subject)[:80], details


def procedural(rows):
    seen, result = set(), []
    for row in rows:
        choice, _, details = event_key(row)
        if choice in seen:
            continue
        seen.add(choice)
        result.append({"choice": choice, "source_event": row["id"], "outcome": row["kind"],
                       "new_passage": details.get("new_passage"),
                       "catalog_changed": (details.get("catalog_result") or {}).get("changed")})
        if len(result) == 5:
            break
    return result


def curiosity(rows, tick, choices):
    counts = {name: Counter() for name, _ in WINDOWS}
    unchanged = Counter()
    last = {}
    themes = []
    theme_repeats = 0
    for row in rows:
        choice, _, details = event_key(row)
        for name, seconds in WINDOWS:
            if max(0, tick - row["tick"]) <= seconds:
                counts[name][choice] += 1
        last.setdefault(choice, row["id"])
        if (choice == "idle" or details.get("new_passage") is False
                or (details.get("catalog_result") or {}).get("changed") is False):
            unchanged[choice] += 1
        if choice == "reflect" and row["authored_body"]:
            words = set(terms(row["authored_body"], 96)) - {"think", "thought", "again", "journal", "entry"}
            theme_repeats += any(len(words & earlier) >= 3 and
                                 len(words & earlier) / max(1, min(len(words), len(earlier))) >= .3
                                 for earlier in themes[-32:])
            themes.append(words)
    repeats = sorted(({"choice": choice, "recent_count": counts["recent"][choice],
                       "day_count": counts["day"][choice], "long_count": counts["long"][choice],
                       "unchanged_count": unchanged[choice], "last_event": last[choice]}
                      for choice in counts["long"] if counts["long"][choice] >= 2),
                     key=lambda item: (-item["unchanged_count"], -item["long_count"], item["choice"]))[:5]
    untried = Counter(choice.partition(":")[0] for choice in choices if choice not in last and
                      choice.partition(":")[0] not in {"profile", "remember", "intent_update"})
    return {"repeated_outcomes": repeats, "untried_offered_categories": dict(sorted(untried.items())),
            "journal_topic_overlap_in_sample": theme_repeats, "sampled_events": len(rows),
            "basis": "committed events and conservative lexical overlap; older history may exist"}


def engagement(rows, tick):
    buckets = {name: Counter() for name, _ in WINDOWS}
    last = {}
    for row in rows:
        choice, subject, details = event_key(row)
        kind = choice.partition(":")[0]
        if kind in {"reflect", "idle", "rest", "profile", "remember"}:
            continue
        key = subject or kind
        if kind in {"read", "read_unread", "next_page", "previous_page", "open_bookmark"}:
            if details.get("new_passage") is not True:
                continue
            key = "reading:" + choice.partition(":")[2]
        last.setdefault(key, row["id"])
        for name, seconds in WINDOWS:
            if max(0, tick - row["tick"]) <= seconds:
                buckets[name][key] += 1
    return [{"topic": key[:80], "recent": buckets["recent"][key],
             "day": buckets["day"][key], "long": buckets["long"][key],
             "last_event": last[key], "basis": "observed voluntary actions"}
            for key, _ in buckets["long"].most_common(5)]


def learning(db, actor):
    pages = db.execute(
        "SELECT resource,count(*) AS pages,max(first_event) AS source_event FROM local_passages "
        "WHERE actor=? GROUP BY resource ORDER BY source_event DESC LIMIT 4", (actor,)).fetchall()
    practice = db.execute(
        "SELECT e.id,e.kind FROM events e JOIN event_witnesses w ON w.event_id=e.id "
        "WHERE w.actor=? AND e.origin='inhabitant' AND "
        "e.kind IN ('make','craft','plant','tend','collect','revise','place_piece') "
        "ORDER BY e.id DESC LIMIT 4", (actor,)).fetchall()
    applied = db.execute(
        "SELECT i.link,s.evidence_event,e.kind FROM intention_steps s "
        "JOIN intentions i ON i.id=s.intention JOIN events e ON e.id=s.evidence_event "
        "WHERE s.actor=? AND s.status='completed' AND i.link LIKE 'book:%' "
        "AND e.kind IN ('make','craft','plant','tend','collect','revise','place_piece') "
        "ORDER BY s.updated_event DESC LIMIT 3", (actor,)).fetchall()
    return {"encountered_pages": [dict(row) for row in pages],
            "practical_receipts": [{"source_event": row["id"], "action": row["kind"]}
                                   for row in practice],
            "resident_linked_applications": [{"book": row[0][5:], "action_event": row[1],
                                               "action": row[2], "basis": "resident-authored link"}
                                              for row in applied],
            "basis": "reading receipts and completed world actions; reading grants no capability"}


def steps(db, actor):
    return [dict(row) | {"basis": "resident-authored step and cited event; status is resident-authored"}
            for row in db.execute(
        "SELECT s.id,s.intention,s.description,s.expected_choice,s.status,s.updated_event,"
        "s.evidence_event FROM intention_steps s JOIN intentions i ON i.id=s.intention "
        "WHERE s.actor=? AND i.status IN ('active','paused') ORDER BY s.updated_event DESC LIMIT 5",
        (actor,)).fetchall()]


def project(db, state, choices, topic):
    enabled = flags(state["config"])
    if not any(enabled.values()) or state["identity"] is None:
        return {}
    actor, tick = state["identity"]["id"], state["tick"]
    rows = resident_events(db, actor) if any(enabled[k] for k in ("procedural", "curiosity", "interests")) else []
    result = {}
    if enabled["memory"]:
        recalled = episodes(db, actor, topic, tick)
        result["episodic_memory"] = [item for item in recalled if item["category"] != "knowledge"]
        result["semantic_memory"] = [item for item in recalled if item["category"] == "knowledge"]
    if enabled["working"]:
        result["working"] = {"activity": state["activity"]["kind"], "place": state["place"],
                             "basis": "current world state"}
    if enabled["procedural"]:
        result["procedural"] = procedural(rows)
    if enabled["curiosity"]:
        result["curiosity"] = curiosity(rows, tick, choices)
    if enabled["interests"]:
        result["observed_engagement"] = engagement(rows, tick)
    if enabled["intentions"]:
        result["intention_steps"] = steps(db, actor)
    if enabled["learning"]:
        result["learning"] = learning(db, actor)
    # A byte ceiling is a pre-inference guard; actual prompt tokens are audited
    # from Ollama. Trim only derived examples, never legal action offers.
    order = ("episodic_memory", "semantic_memory", "procedural", "observed_engagement", "intention_steps")
    while len(json.dumps(result, ensure_ascii=False).encode()) > 2400:
        removable = next((result[key] for key in order if result.get(key)), None)
        if removable is None:
            break
        removable.pop()
    return result
