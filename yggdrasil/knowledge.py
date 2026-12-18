"""Knowledge providers return bounded resource records and cannot execute actions."""

import re
from dataclasses import asdict, dataclass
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


EXTRA = [Reading(key, title, subject, content.strip(), "Original MIDGARD library text, Brokkr Engineering.")
         for key, title, subject, content in ADDITIONS]
BUILTIN = {work.id: work for work in EXTRA}
CATALOG_PAGE = 8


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


class LocalArchive:
    def __init__(self, store=None):
        self.store = store

    def bind(self, store):
        self.store = store

    def records(self):
        material = list(BUILTIN.values())
        if self.store:
            with self.store.lock:
                material.extend(Reading(**dict(row)) for row in self.store.db.execute(
                    "SELECT id,title,subject,body,provenance,license FROM library_works ORDER BY rowid DESC LIMIT 240"))
        return material

    def browse(self):
        return [reading.summary() for reading in self.records()]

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
        if resource_id in BUILTIN:
            return asdict(BUILTIN[resource_id])
        if self.store:
            with self.store.lock:
                row = self.store.db.execute("SELECT id,title,subject,body,provenance,license FROM library_works WHERE id=?",
                                            (resource_id,)).fetchone()
                if row:
                    return dict(row)
        return None
