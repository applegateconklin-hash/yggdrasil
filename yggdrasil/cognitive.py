"""Optional, factual cognitive projections. Events and authored records remain authoritative."""

import json
from collections import Counter, defaultdict

from .memory import memory_basis, memory_category, passage_signature, similar, terms

SWITCHES = ("memory", "working", "procedural", "curiosity", "interests", "intentions", "learning")
MAX_EPISODES = 6
MAX_EVENTS = 256
FRAME_BYTES = 2400
RECENT_MEMORIES = 128
RECENT_NONJOURNAL = 48
CANDIDATE_HIT_CHUNK = 200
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


def initialize_exposures(db):
    db.execute("""CREATE TABLE cognitive_exposures (
      event_id INTEGER PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE,
      actor TEXT NOT NULL REFERENCES actors(id), tick REAL NOT NULL,
      choice TEXT NOT NULL, topic TEXT NOT NULL, changed INTEGER
    )""")
    db.execute("CREATE INDEX cognitive_exposures_actor_tick "
               "ON cognitive_exposures(actor,tick DESC)")
    rebuild_exposures(db)


def initialize_step_prerequisites(db):
    db.execute("ALTER TABLE intention_steps ADD COLUMN prerequisite_step INTEGER "
               "REFERENCES intention_steps(id)")


def record_exposure(db, event_id, actor, tick, kind, details):
    choice = details.get("choice", kind)
    if not isinstance(choice, str) or len(choice) > 100:
        choice = kind
    action, _, resource = choice.partition(":")
    topic = "reading:" + resource if action in {"read", "read_unread", "next_page",
                                                "previous_page", "open_bookmark"} and resource else choice
    marker = details.get("new_passage")
    if type(marker) is not bool:
        marker = (details.get("catalog_result") or {}).get("changed")
    changed = int(marker) if type(marker) is bool else (0 if action == "idle" else None)
    db.execute("INSERT OR IGNORE INTO cognitive_exposures VALUES (?,?,?,?,?,?)",
               (event_id, actor, tick, choice, topic, changed))


def rebuild_exposures(db):
    db.execute("DELETE FROM cognitive_exposures")
    rows = db.execute(
        "SELECT e.id,w.actor,e.tick,e.kind,e.details FROM events e "
        "JOIN event_witnesses w ON w.event_id=e.id "
        "WHERE e.origin='inhabitant' ORDER BY e.id")
    count = 0
    for event, actor, tick, kind, raw in rows:
        record_exposure(db, event, actor, tick, kind, json.loads(raw))
        count += 1
    return count


def episodes(db, actor, topic, tick, cue=""):
    primary = set(terms(cue, 16))
    secondary = set(terms(topic, 18)) - primary
    select = ("SELECT i.memory_id,i.source_event,i.category,i.basis,i.terms,m.content,e.tick "
              "FROM cognitive_memory_index i JOIN memories m ON m.id=i.memory_id "
              "JOIN events e ON e.id=i.source_event ")
    visible = "i.actor=? AND (e.origin!='visitor' OR m.kind='conversation')"
    recent = db.execute(select + "WHERE " + visible + " ORDER BY i.memory_id DESC LIMIT ?",
                        (actor, RECENT_MEMORIES)).fetchall()
    nonjournal = db.execute(select + "WHERE " + visible +
                            " AND i.category!='journal' ORDER BY i.memory_id DESC LIMIT ?",
                            (actor, RECENT_NONJOURNAL)).fetchall()
    candidates = {row["memory_id"]: row for row in (*recent, *nonjournal)}
    indexed_hits = defaultdict(set)
    lookup_terms = sorted(primary | secondary)
    # Existing memory_terms is an indexed, rebuildable lookup. A per-term
    # limit prevents newer generic memories from hiding older exact matches.
    for term in lookup_terms:
        matched = db.execute(
            select + "JOIN memory_terms t ON t.memory_id=i.memory_id "
            "WHERE t.term=? AND " + visible + " ORDER BY t.memory_id DESC LIMIT 40",
            (term, actor)).fetchall()
        for row in matched:
            candidates[row["memory_id"]] = row
            indexed_hits[row["memory_id"]].add(term)
    # Recover relevant legacy-index tail terms for the *entire* bounded
    # candidate union, including older rows admitted through another term.
    # 200 IDs + at most 34 query terms stays below older SQLite bind limits.
    if lookup_terms and candidates:
        term_slots = ",".join("?" for _ in lookup_terms)
        candidate_ids = tuple(candidates)
        for start in range(0, len(candidate_ids), CANDIDATE_HIT_CHUNK):
            batch = candidate_ids[start:start + CANDIDATE_HIT_CHUNK]
            id_slots = ",".join("?" for _ in batch)
            for term, memory_id in db.execute(
                    f"SELECT term,memory_id FROM memory_terms WHERE term IN ({term_slots}) "
                    f"AND memory_id IN ({id_slots})", (*lookup_terms, *batch)):
                indexed_hits[memory_id].add(term)
    scored = []
    for row in candidates.values():
        # The legacy lookup indexes up to 192 terms, while this compact
        # projection stores 96. Preserve a matched tail term when ranking.
        words = set(json.loads(row["terms"])) | indexed_hits[row["memory_id"]]
        cue_overlap = len(primary & words)
        topic_overlap = len(secondary & words)
        if row["category"] == "journal" and not (cue_overlap or topic_overlap):
            continue
        age = max(0, tick - row["tick"])
        # Direct conversational matches lead contextual place/plan matches;
        # within each group, relevance and recency still determine order.
        rank = (cue_overlap, topic_overlap, 1 / (1 + age / 86400))
        scored.append((rank, row))
    counts, signatures, chosen = Counter(), defaultdict(list), []
    for _, row in sorted(scored, key=lambda value: (tuple(-part for part in value[0]),
                                                   -value[1]["source_event"])):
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


def curiosity(db, actor, rows, tick, choices):
    counts = db.execute(
        "SELECT choice,"
        "sum(CASE WHEN tick>=? THEN 1 ELSE 0 END),"
        "sum(CASE WHEN tick>=? THEN 1 ELSE 0 END),count(*),"
        "sum(CASE WHEN changed=0 THEN 1 ELSE 0 END),max(event_id),max(tick) "
        "FROM cognitive_exposures WHERE actor=? AND tick>=? GROUP BY choice",
        (tick - WINDOWS[0][1], tick - WINDOWS[1][1], actor, tick - WINDOWS[2][1])).fetchall()
    last = {row[0]: row[5] for row in counts}
    themes = []
    theme_repeats = 0
    for row in rows:
        choice, _, details = event_key(row)
        if choice == "reflect" and row["authored_body"]:
            words = set(terms(row["authored_body"], 96)) - {"think", "thought", "again", "journal", "entry"}
            theme_repeats += any(len(words & earlier) >= 3 and
                                 len(words & earlier) / max(1, min(len(words), len(earlier))) >= .3
                                 for earlier in themes[-32:])
            themes.append(words)
    repeats = sorted(({"choice": row[0], "recent_count": row[1], "day_count": row[2],
                       "long_count": row[3], "unchanged_count": row[4], "last_event": row[5],
                       "minutes_since_last": round(max(0, tick - row[6]) / 60, 1)}
                      for row in counts if row[3] >= 2),
                     key=lambda item: (-item["unchanged_count"], -item["long_count"], item["choice"]))[:5]
    untried = Counter(choice.partition(":")[0] for choice in choices if choice not in last and
                      choice.partition(":")[0] not in {"profile", "remember", "intent_update"})
    return {"repeated_outcomes": repeats, "untried_offered_categories": dict(sorted(untried.items())),
            "journal_topic_overlap_in_sample": theme_repeats, "sampled_events": len(rows),
            "basis": "committed seven-day exposures and conservative recent lexical overlap"}


def engagement(db, actor, tick):
    rows = db.execute(
        "SELECT topic,sum(CASE WHEN tick>=? THEN 1 ELSE 0 END),"
        "sum(CASE WHEN tick>=? THEN 1 ELSE 0 END),count(*),max(event_id) "
        "FROM cognitive_exposures WHERE actor=? AND tick>=? "
        "AND choice NOT IN ('reflect','idle','rest','profile','remember') "
        "AND (topic NOT LIKE 'reading:%' OR changed=1) "
        "GROUP BY topic ORDER BY count(*) DESC,topic LIMIT 5",
        (tick - WINDOWS[0][1], tick - WINDOWS[1][1], actor, tick - WINDOWS[2][1])).fetchall()
    return [{"topic": row[0][:80], "recent": row[1], "day": row[2], "long": row[3],
             "last_event": row[4], "basis": "observed voluntary actions"}
            for row in rows]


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
        "s.evidence_event,s.prerequisite_step,p.status AS prerequisite_status "
        "FROM intention_steps s JOIN intentions i ON i.id=s.intention "
        "LEFT JOIN intention_steps p ON p.id=s.prerequisite_step "
        "WHERE s.actor=? AND i.status IN ('active','paused') ORDER BY s.updated_event DESC LIMIT 5",
        (actor,)).fetchall()]


def project(db, state, choices, topic, cue=""):
    enabled = flags(state["config"])
    if not any(enabled.values()) or state["identity"] is None:
        return {}
    actor, tick = state["identity"]["id"], state["tick"]
    rows = resident_events(db, actor) if any(enabled[k] for k in ("procedural", "curiosity", "interests")) else []
    result = {}
    if enabled["memory"]:
        recalled = episodes(db, actor, topic, tick, cue)
        result["episodic_memory"] = [item for item in recalled if item["category"] != "knowledge"]
        result["semantic_memory"] = [item for item in recalled if item["category"] == "knowledge"]
    if enabled["working"]:
        result["working"] = {"activity": state["activity"]["kind"], "place": state["place"],
                             "basis": "current world state"}
    if enabled["procedural"]:
        result["procedural"] = procedural(rows)
    if enabled["curiosity"]:
        result["curiosity"] = curiosity(db, actor, rows, tick, choices)
    if enabled["interests"]:
        result["observed_engagement"] = engagement(db, actor, tick)
    if enabled["intentions"]:
        result["intention_steps"] = steps(db, actor)
    if enabled["learning"]:
        result["learning"] = learning(db, actor)
    # A byte ceiling is a pre-inference guard; actual prompt tokens are audited
    # from Ollama. Trim only derived examples, never legal action offers.
    order = ("episodic_memory", "semantic_memory", "procedural", "observed_engagement", "intention_steps")
    def size():
        return len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

    while size() > FRAME_BYTES:
        removable = next((result[key] for key in order if result.get(key)), None)
        if removable is None:
            break
        removable.pop()
    # These are optional derived sections. Drop a whole section rather than
    # stripping its source labels or returning an oversized partial frame.
    for key in ("curiosity", "learning", "working"):
        if size() > FRAME_BYTES:
            result.pop(key, None)
    if size() > FRAME_BYTES:
        raise ValueError(f"Cognitive frame exceeds {FRAME_BYTES} UTF-8 bytes.")
    return result
