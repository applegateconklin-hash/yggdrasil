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


def recall(db, topic, cue="", *, actor):
    primary = set(terms(cue, 16))
    secondary = set(terms(topic, 18)) - primary
    select = ("SELECT m.id, m.event_id, m.kind, m.content, e.origin, e.utc, e.details "
              "FROM memories m JOIN events e ON e.id=m.event_id JOIN memory_owners o ON o.memory_id=m.id")
    visible = "(e.origin != 'visitor' OR m.kind = 'conversation') AND o.actor=?"
    recent = list(db.execute(select + " WHERE " + visible + " ORDER BY m.id DESC LIMIT 128", (actor,)))
    cache = {row["id"]: row for row in recent}
    for term in sorted(primary | secondary):
        for row in db.execute(select + " JOIN memory_terms t ON t.memory_id=m.id "
                              "WHERE t.term=? AND " + visible + " ORDER BY t.memory_id DESC LIMIT 40", (term, actor)):
            cache.setdefault(row["id"], row)
    pinned = recent[:4]
    pinned_ids = {row["id"] for row in pinned}
    indexed = [(row, set(terms(row["content"], 192))) for row in cache.values()]
    frequencies = Counter(term for _, words in indexed for term in words)

    def score(item):
        row, words = item
        signal = sum(math.log1p(len(indexed) / frequencies[term]) for term in words & primary)
        context = sum(math.log1p(len(indexed) / frequencies[term]) for term in words & secondary)
        return signal, context, row["id"]

    relevant = [row for row, _ in sorted(indexed, key=score, reverse=True)
                if row["id"] not in pinned_ids][:4]
    ordered = relevant + pinned if primary else pinned + relevant
    return [{"event_id": row["event_id"], "kind": row["kind"], "content": row["content"][:420],
             "basis": memory_basis(row["kind"], row["origin"]), "recorded_at": row["utc"],
             "supports": json.loads(row["details"]).get("evidence")} for row in ordered]


def known_evidence(db, event_id, *, actor):
    return db.execute(
        "SELECT 1 FROM events e WHERE e.id=? AND ("
        "EXISTS (SELECT 1 FROM event_witnesses w WHERE w.event_id=e.id AND w.actor=?) OR EXISTS "
        "(SELECT 1 FROM memories m JOIN memory_owners o ON o.memory_id=m.id WHERE m.event_id=e.id "
        "AND o.actor=? AND (e.origin!='visitor' OR m.kind='conversation')))",
        (event_id, actor, actor)
    ).fetchone() is not None
