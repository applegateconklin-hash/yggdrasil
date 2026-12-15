"""Knowledge providers return bounded resource records and cannot execute actions."""

import re
from dataclasses import asdict, dataclass
from typing import Protocol


@dataclass(frozen=True)
class Reading:
    id: str
    title: str
    subject: str
    body: str
    provenance: str = "Original YGGDRASIL seed text, Brokkr Engineering (Genesis)."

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


class LocalArchive:
    def browse(self):
        return [reading.summary() for reading in COLLECTION]

    def search(self, query):
        words = set(re.findall(r"\w+", query.casefold()))
        hits = []
        for item in COLLECTION:
            searchable = set(re.findall(r"\w+", f"{item.title} {item.subject} {item.body}".casefold()))
            if overlap := len(words & searchable):
                hits.append((overlap, item))
        hits.sort(key=lambda result: -result[0])
        return [item.summary() for _, item in hits[:8]]

    def read(self, resource_id):
        return next((asdict(item) for item in COLLECTION if item.id == resource_id), None)
