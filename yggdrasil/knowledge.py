"""Knowledge providers return bounded resource records and cannot execute actions."""

import json
import re
from dataclasses import asdict, dataclass
from random import shuffle
from typing import Protocol

from .library_texts import ADDITIONS


@dataclass(frozen=True)
class Reading:
    id: str
    title: str
    subject: str
    body: str
    provenance: str = "Original YGGDRASIL seed text, Brokkr Engineering (Genesis)."
    license: str = "Original project text. Rights retained by the author."

    def summary(self):
        return {"id": self.id, "title": self.title, "subject": self.subject}


class KnowledgeProvider(Protocol):
    def browse(self) -> list[dict]: ...
    def search(self, query: str) -> list[dict]: ...
    def read(self, resource_id: str) -> dict | None: ...


COLLECTION = [
    Reading("book-light", "Light at the Pond", "Science",
            "Look at a shallow pond from the side. The bottom appears closer than it is because light changes direction as it moves between water and air. Move around the pond and look again. The change in apparent depth is a clue that what you see depends on where you stand. An investigation starts by keeping track of what changed between one view and the next."),
    Reading("book-lever", "The Long Arm", "Engineering",
            "A lever trades distance for force. Extend the distance from your hand to the pivot and less force is needed to turn it, but your hand travels farther. A door makes this easy to test. Push near its hinges and then near the handle. On the workbench, try using small weights to balance a ruler across a rounded support."),
    Reading("book-ledger", "Reading an Old Ledger", "History",
            "Imagine finding a market ledger with columns for grain, repairs, and candles. The totals may tell you less than the lines somebody crossed out. Dates show the rhythm of trade. Empty columns raise a different question: was nothing sold, or was no one there to write it down? Compare the ledger with another record before treating either as the whole story."),
    Reading("book-questions", "A Question That Changes", "Philosophy",
            "Two walkers disagree about which path is best. One likes shade, the other wants a view. Before settling the dispute they can ask what makes a path good. Even if they agree about every tree and hill, they may still care about different properties. Naming those properties makes it possible to understand the disagreement and sometimes to choose a path together."),
    Reading("book-edges", "Drawing with Edges", "Art",
            "Place two objects against a window. Sketch only the boundary between them and the brighter glass. Some edges will merge while others stay sharp. Turn the page over and draw the shape of the light instead. Comparing the drawings can reveal an arrangement you missed while concentrating on the objects themselves."),
    Reading("book-rhythm", "The Space Between Notes", "Music",
            "Tap four steady beats. Leave the third beat silent and keep counting through it. The gap has a place in the rhythm even though you hear nothing there. Try tapping the same figure against a second person who marks all four beats. Where the patterns meet is part of the composition. A rest can carry expectation without producing a sound."),
    Reading("book-leaf", "After a Leaf Falls", "Nature",
            "A fallen leaf changes as it spends time on a damp garden floor. Small animals break it into pieces. Fungi and other microorganisms break down parts of the material. Some of its matter enters the soil; some returns to the air. Compare a leaf under a hedge with one on a sunny path and ask how moisture might account for the difference."),
    Reading("book-moth", "The Lamplighter's Visitor", "Literature",
            "At dusk the lamplighter paused at the last post. A moth rested on the glass, folded small as a letter. She waited for it to leave. While she waited, windows lit along the lane, one after another. By the time the moth flew away, the lane was bright enough to walk. She lit the lamp anyway and took the long way home."),
]


EXTRA = [Reading(key, title, subject, content.strip(), "Original MIDGARD library text, Brokkr Engineering.")
         for key, title, subject, content in ADDITIONS]
BUILTIN = {work.id: work for work in (*COLLECTION, *EXTRA)}
CATALOG_PAGE = 8
STORED_WORK_LIMIT = 240


def initialize(db):
    db.execute("""CREATE TABLE library_works (
        id TEXT PRIMARY KEY, title TEXT NOT NULL, subject TEXT NOT NULL, body TEXT NOT NULL,
        provenance TEXT NOT NULL, license TEXT NOT NULL, event_id INTEGER NOT NULL REFERENCES events(id)
    )""")
    db.execute("""CREATE TABLE reading_progress (
        actor TEXT NOT NULL, resource TEXT NOT NULL, page INTEGER NOT NULL CHECK(page>=0),
        bookmark INTEGER, updated_event INTEGER NOT NULL REFERENCES events(id),
        PRIMARY KEY(actor, resource)
    )""")
    db.execute("""CREATE TABLE reading_notes (
        artifact TEXT PRIMARY KEY REFERENCES artifacts(id), resource TEXT NOT NULL, page INTEGER NOT NULL
    )""")


def pages(work):
    return [part.strip() for part in re.split(r"\n\s*\n", work["body"]) if part.strip()] or [work["body"]]


def discovery_order(catalog, read_ids):
    subjects = {}
    for book in catalog:
        shelf = book["subject"].partition(" · ")[0].strip().casefold()
        unread, familiar = subjects.setdefault(shelf, ([], []))
        (familiar if book["id"] in read_ids else unread).append(book["id"])
    for unread, familiar in subjects.values():
        shuffle(unread)
        shuffle(familiar)

    order = []
    while subjects:
        shelves = list(subjects)
        shuffle(shelves)
        shelves.sort(key=lambda shelf: not subjects[shelf][0])
        for shelf in shelves:
            unread, familiar = subjects[shelf]
            order.append((unread or familiar).pop())
            if not unread and not familiar:
                del subjects[shelf]
    return order


def visible_subject(subject, hidden):
    labels = subject.split(" · ", 2)[:2]
    return hidden.isdisjoint(label.strip().casefold() for label in labels)


class LocalArchive:
    def __init__(self, store=None):
        self.store = store

    def bind(self, store):
        self.store = store

    def catalog_policy(self):
        if not self.store:
            return True, set()
        with self.store.lock:
            row = self.store.db.execute("SELECT json_extract(state, '$.config') FROM world WHERE id=1").fetchone()
        config = json.loads(row[0])
        labels = config.get("hidden_library_subjects", [])
        hidden = {item.strip().casefold() for item in labels if isinstance(item, str)} if isinstance(labels, list) else set()
        return config.get("local_imports_only") is not True, hidden

    def records(self):
        include_builtins, hidden = self.catalog_policy()
        material = list(BUILTIN.values()) if include_builtins else []
        if self.store:
            with self.store.lock:
                material.extend(Reading(**dict(row)) for row in self.store.db.execute(
                    "SELECT id,title,subject,body,provenance,license FROM library_works ORDER BY rowid DESC LIMIT ?",
                    (STORED_WORK_LIMIT,)))
        return [item for item in material if visible_subject(item.subject, hidden)]

    def browse(self):
        include_builtins, hidden = self.catalog_policy()
        catalog = [reading.summary() for reading in BUILTIN.values()] if include_builtins else []
        if self.store:
            with self.store.lock:
                catalog.extend(dict(row) for row in self.store.db.execute(
                    "SELECT id,title,subject FROM library_works ORDER BY rowid DESC LIMIT ?",
                    (STORED_WORK_LIMIT,)))
        return [item for item in catalog if visible_subject(item["subject"], hidden)]

    def search(self, query):
        words = set(re.findall(r"\w+", query.casefold()))
        hits = []
        for item in self.records():
            title = set(re.findall(r"\w+", item.title.casefold()))
            searchable = set(re.findall(r"\w+", f"{item.subject} {item.body}".casefold()))
            if overlap := len(words & (title | searchable)):
                hits.append((overlap + len(title & words), item))
        hits.sort(key=lambda result: -result[0])
        return [item.summary() for _, item in hits[:CATALOG_PAGE]]

    def read(self, resource_id):
        include_builtins, hidden = self.catalog_policy()
        work = None
        if resource_id in BUILTIN:
            if include_builtins:
                work = asdict(BUILTIN[resource_id])
        elif self.store:
            with self.store.lock:
                row = self.store.db.execute("SELECT id,title,subject,body,provenance,license FROM library_works WHERE id=?",
                                            (resource_id,)).fetchone()
                if row:
                    work = dict(row)
        if work and visible_subject(work["subject"], hidden):
            return work
        return None
