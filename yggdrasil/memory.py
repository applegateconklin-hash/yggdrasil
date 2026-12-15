"""Bounded retrieval of source-linked memories throughout a resident's life."""

import json
import math
import re
from collections import Counter


STOP_WORDS = set(("about after again and are before but can could did does from have here how "
                  "into its just may more not now one only out said see she some than that the their "
                  "them then there these they this those through told too use very was were what "
                  "when where which who will with would you your").split())


def terms(text, limit):
    result = {}
    for term in re.findall(r"\w{3,64}", text.casefold()):
        if term not in STOP_WORDS:
            result[term] = None
        if len(result) == limit:
            break
    return tuple(result)


def index_memory(db, memory_id, content):
    db.executemany("INSERT INTO memory_terms VALUES (?, ?)",
                   [(term, memory_id) for term in terms(content, 192)])


def memory_basis(kind, origin):
    if kind == "interpretation":
        return "interpretation"
    if kind == "conversation" and origin == "visitor":
        return "communicated"
    if kind == "discovery":
        return "learned"
    if kind == "self-description":
        return "authored"
    return "experienced"


def passage_signature(text):
    words = re.findall(r"\w+", text.casefold())[:400]
    return tuple(words), set(zip(words, words[1:], words[2:]))


def similar(first, second):
    words, shingles = first
    other_words, other_shingles = second
    return words == other_words or (min(len(shingles), len(other_shingles)) >= 6
                                    and len(shingles & other_shingles) / len(shingles | other_shingles) >= .65)


def memory_category(row):
    action = row["action"]
    if action == "reflect":
        return "journal"
    if action in {"intent_start", "intent_update", "profile"}:
        return "intention" if action.startswith("intent_") or row["category"] in {"goal", "project"} else "self_notes"
    if action in {"inspect", "observe", "observe_wildlife", "resident_arrived"}:
        return "observation"
    if action in {"write", "draft", "revise", "finish_draft", "craft"}:
        return "creation"
    if row["kind"] == "discovery":
        return "knowledge"
    if row["kind"] == "conversation":
        return "conversation"
    return row["kind"]


def recall(db, topic, cue="", *, actor):
    primary = set(terms(cue, 16))
    secondary = set(terms(topic, 18)) - primary
    select = ("SELECT m.id, m.event_id, m.kind, m.content, e.origin, e.utc, e.details, e.kind AS action, "
              "json_extract(e.details,'$.category') AS category "
              "FROM memories m JOIN events e ON e.id=m.event_id JOIN memory_owners o ON o.memory_id=m.id")
    visible = "(e.origin != 'visitor' OR m.kind = 'conversation') AND o.actor=?"
    recent = list(db.execute(select + " WHERE " + visible + " ORDER BY m.id DESC LIMIT 128", (actor,)))
    other = list(db.execute(select + " WHERE e.kind!='reflect' AND " + visible + " ORDER BY m.id DESC LIMIT 48", (actor,)))
    anchors = {row["id"] for row in other}
    cache = {row["id"]: row for row in (*recent, *other)}
    for term in sorted(primary | secondary):
        indexed_query = select + " JOIN memory_terms t ON t.memory_id=m.id WHERE t.term=? AND " + visible
        matches = db.execute(indexed_query + " ORDER BY t.memory_id DESC LIMIT 40", (term, actor)).fetchall()
        matches += db.execute(indexed_query + " AND e.kind!='reflect' ORDER BY t.memory_id DESC LIMIT 16",
                              (term, actor)).fetchall()
        for row in matches:
            cache.setdefault(row["id"], row)
    indexed = [(row, set(terms(row["content"], 192))) for row in cache.values()]
    frequencies = Counter(term for _, words in indexed for term in words)

    def score(item):
        row, words = item
        signal = sum(math.log1p(len(indexed) / frequencies[term]) for term in words & primary)
        context = sum(math.log1p(len(indexed) / frequencies[term]) for term in words & secondary)
        return signal, context, row["id"]

    relevant = sorted(indexed, key=score, reverse=True)
    categories, signatures, ordered = Counter(), {}, []
    for row, words in relevant:
        category = memory_category(row)
        linked = bool(words & (primary | secondary))
        if categories[category] >= (1 if category == "journal" else 3):
            continue
        # Keep one recent contextual anchor per category if no indexed term matches.
        if not linked and (category == "journal" or categories[category] or row["id"] not in anchors):
            continue
        signature = passage_signature(row["content"])
        seen = signatures.setdefault(category, [])
        if any(similar(signature, previous) for previous in seen):
            continue
        seen.append(signature)
        categories[category] += 1
        ordered.append(row)
        if len(ordered) == 8:
            break
    return [{"event_id": row["event_id"], "kind": row["kind"], "content": row["content"][:420],
             "category": memory_category(row),
             "basis": "authored" if row["action"] == "reflect" else memory_basis(row["kind"], row["origin"]),
             "recorded_at": row["utc"],
             "supports": json.loads(row["details"]).get("evidence")} for row in ordered]


def known_evidence(db, event_id, *, actor):
    return db.execute(
        "SELECT 1 FROM events e WHERE e.id=? AND ("
        "EXISTS (SELECT 1 FROM event_witnesses w WHERE w.event_id=e.id AND w.actor=?) OR EXISTS "
        "(SELECT 1 FROM memories m JOIN memory_owners o ON o.memory_id=m.id WHERE m.event_id=e.id "
        "AND o.actor=? AND (e.origin!='visitor' OR m.kind='conversation')))",
        (event_id, actor, actor)
    ).fetchone() is not None
