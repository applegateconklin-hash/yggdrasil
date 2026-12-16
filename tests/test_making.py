from contextlib import closing
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tests.support import MockProvider, until
from yggdrasil.actions import Rejected, finish, offer
from yggdrasil.archive import browse
from yggdrasil.knowledge import CATALOG_PAGE, LocalArchive
from yggdrasil import making
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.world import PLACES


class MakingTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "making.sqlite3"
        store = Store(self.path)
        with store.transaction() as db:
            state = store.state(db)
            state["config"].update(paused=True, retries=0)
            store.save(db, state)
        self.provider = MockProvider()
        self.sim = Simulation(store, self.provider, LocalArchive())
        self.addCleanup(self.sim.stop)
        self.step({"choice": "awaken", "title": "Cedar", "body": "I live in Birch Crossing."})

    def step(self, action):
        revision = len(self.provider.calls)
        self.provider.outputs.append(action)
        self.sim.admin("step", {})
        until(lambda: len(self.provider.calls) > revision and not self.sim.snapshot()["status"]["busy"])
        return self.sim.snapshot()

    def relocate_fixture(self, place):
        with self.sim.condition, self.sim.store.transaction() as db:
            state = self.sim.world(db)
            state["place"] = place
            finish(state, "idle", "Ready at this test site")
            self.sim.store.save(db, state)

    def steward(self, action, x=-430, y=1087, **data):
        return self.sim.steward(action, {"parcel": "west-clearing", "x": x, "y": y} | data)["id"]

    def test_reading_pages_notes_and_authored_revisions(self):
        catalog = self.sim.archive.browse()
        self.assertGreaterEqual(len(catalog), 18)
        self.assertTrue({"Science", "Engineering", "Practical skills", "Literature", "Art", "Music", "History",
                         "Nature", "Philosophy"} <= {book["subject"] for book in catalog})
        self.step({"choice": "browse"})
        self.step({"choice": "catalog_next"})
        self.step({"choice": "search", "body": "Reading a Riverbank"})
        start = self.step({"choice": "read:book-river-lines"})
        self.assertGreater(start["activity"]["pages"], 2)
        self.assertEqual(start["activity"]["page"], 0)
        middle = self.step({"choice": "next_page:book-river-lines"})
        self.assertEqual(middle["activity"]["page"], 1)
        self.step({"choice": "bookmark:book-river-lines"})
        self.step({"choice": "reading_note:book-river-lines", "title": "Drawings at the bank",
                   "body": "Water levels are a confounder."})
        bookmarked = self.step({"choice": "open_bookmark:book-river-lines"})
        self.assertEqual(bookmarked["activity"]["page"], 1)

        drafted = self.step({"choice": "draft", "title": "A story by the gate", "body": "First draft."})
        identifier = drafted["creations"][0]["id"]
        self.assertTrue(identifier.startswith("draft-"))
        self.assertIsNone(self.sim.creation(identifier, visitor=True))
        self.step({"choice": f"revise:{identifier}", "title": "A story by the gate", "body": "Second draft, preserved."})
        self.step({"choice": f"finish_draft:{identifier}", "genre": "story", "shared": True})
        self.assertEqual(self.sim.creation(identifier, visitor=True)["kind"], "story")
        revisions = browse(self.sim.store, "versions", query="draft")["items"]
        self.assertTrue(any(row["excerpt"] == "First draft." for row in revisions))
        self.assertTrue(any(row["excerpt"] == "Second draft, preserved." for row in revisions))

        work = self.sim.steward("library", {"title": "Local weather notes", "subject": "Science",
            "body": "A fictional observation about April.\n\nA second page.", "provenance": "Owner test fixture",
            "license": "Original fixture text"})["id"]
        self.assertEqual(self.sim.archive.read(work)["license"], "Original fixture text")
        self.assertEqual(self.sim.archive.search("local weather notes")[0]["id"], work)
        with self.sim.store.lock:
            self.assertEqual(self.sim.store.db.execute("SELECT page,bookmark FROM reading_progress").fetchone()[1], 1)
            self.assertEqual(self.sim.store.db.execute("SELECT resource,page FROM reading_notes").fetchone()[0],
                             "book-river-lines")

    def test_catalog_shuffles_only_on_open_and_keeps_reading_progress(self):
        key = "book-river-lines"
        self.step({"choice": "search", "body": "Reading a Riverbank"})
        self.step({"choice": f"read:{key}"})
        self.step({"choice": f"next_page:{key}"})
        self.step({"choice": f"bookmark:{key}"})
        for index in range(CATALOG_PAGE + 1):
            self.sim.steward("library", {"title": f"Introductory Workshop Study {index}",
                "subject": "Imported shelf · Study " + str(index), "body": "A short workshop study.",
                "provenance": "Owner test fixture", "license": "Original fixture text"})
        all_ids = {book["id"] for book in self.sim.archive.browse()}

        with patch("yggdrasil.knowledge.shuffle", side_effect=Random(22).shuffle) as shuffle:
            first = self.step({"choice": "browse"})["activity"]["results"]
            first_ids = [book["id"] for book in first]
            self.assertEqual(len(first_ids), CATALOG_PAGE)
            self.assertNotIn(key, first_ids)
            self.assertEqual(len({book["subject"].partition(" · ")[0] for book in first}), CATALOG_PAGE)
            calls_at_open = shuffle.call_count
            self.assertGreater(calls_at_open, 0)

            visited = list(first_ids)
            self.step({"choice": "idle"})
            for _ in range(CATALOG_PAGE, len(all_ids), CATALOG_PAGE):
                page = self.step({"choice": "catalog_next"})["activity"]["results"]
                visited.extend(book["id"] for book in page)
            self.assertEqual(len(visited), len(all_ids))
            self.assertEqual(set(visited), all_ids)

            found = self.step({"choice": "search", "body": "Reading a Riverbank"})["activity"]["results"]
            self.assertIn(key, {book["id"] for book in found})
            resumed = self.step({"choice": f"read:{key}"})["activity"]
            self.assertEqual(resumed["page"], 1)
            self.step({"choice": f"next_page:{key}"})
            bookmarked = self.step({"choice": f"open_bookmark:{key}"})["activity"]
            self.assertEqual(bookmarked["page"], 1)
            self.assertEqual(shuffle.call_count, calls_at_open)

            reopened = self.step({"choice": "browse"})["activity"]["results"]
            self.assertNotEqual([book["id"] for book in reopened], first_ids)
            self.assertGreater(shuffle.call_count, calls_at_open)
            favorite = self.step({"choice": f"read:{key}"})["activity"]
            self.assertEqual((favorite["resource"], favorite["page"]), (key, 1))

        self.sim.stop()
        with closing(Store(self.path, create=False)) as reopened_store:
            self.assertEqual(reopened_store.state(reopened_store.db)["catalog_order"][:CATALOG_PAGE],
                             [book["id"] for book in reopened])
            self.assertEqual(tuple(reopened_store.db.execute(
                "SELECT page,bookmark FROM reading_progress WHERE resource=?", (key,)).fetchone()), (1, 1))

    def test_hidden_library_subject_preserves_books_and_bookmarks(self):
        item = self.sim.steward("library", {"title": "A local ethics primer",
            "subject": "Humanities · Philosophy · Local contributor", "body": "Ethics test entry.",
            "provenance": "Owner test fixture", "license": "Original fixture text"})["id"]
        self.step({"choice": "search", "body": "A local ethics primer"})
        self.step({"choice": f"read:{item}"})
        self.step({"choice": f"bookmark:{item}"})
        store = self.sim.store
        with store.transaction() as db:
            state = store.state(db)
            state["config"]["hidden_library_subjects"] = ["Philosophy"]
            store.save(db, state)
            offered = offer(state, db, store, self.sim.archive, research=self.sim.research)
            for choice in ("read", "next_page", "bookmark", "open_bookmark", "reading_note"):
                self.assertNotIn(f"{choice}:{item}", offered)
            self.assertIsNotNone(db.execute("SELECT id FROM library_works WHERE id=?", (item,)).fetchone())
            self.assertEqual(db.execute("SELECT bookmark FROM reading_progress WHERE resource=?", (item,)).fetchone()[0],
                             0)
        self.assertIsNone(self.sim.archive.read(item))
        self.assertIsNone(self.sim.archive.read("book-questions"))
        self.assertFalse(any(book["id"] == item for book in self.sim.archive.search("ethics primer")))
        self.assertFalse(any("philosophy" in book["subject"].casefold() for book in self.sim.archive.browse()))
        self.assertIsNotNone(LocalArchive().read("book-questions"))
        with store.transaction() as db:
            state = store.state(db)
            del state["config"]["hidden_library_subjects"]
            store.save(db, state)
        self.assertEqual(self.step({"choice": f"open_bookmark:{item}"})["activity"]["resource"], item)

    def test_import_only_catalog_keeps_import_with_an_original_subject(self):
        imported = self.sim.steward("library", {"title": "A new literature reader",
            "subject": "Humanities · Literature · Local contributor", "body": "Readable literature test.",
            "provenance": "Owner test fixture", "license": "Original fixture text"})["id"]
        self.step({"choice": "search", "body": "The Lamplighter's Visitor"})
        self.step({"choice": "read:book-moth"})
        self.step({"choice": "bookmark:book-moth"})
        store = self.sim.store
        with store.transaction() as db:
            state = store.state(db)
            state["config"]["local_imports_only"] = True
            store.save(db, state)
            self.assertIsNotNone(db.execute("SELECT bookmark FROM reading_progress WHERE resource='book-moth'").fetchone())
        self.assertEqual([book["id"] for book in self.sim.archive.browse()], [imported])
        self.assertEqual([book["id"] for book in self.sim.archive.search("literature")], [imported])
        self.assertIsNone(self.sim.archive.read("book-moth"))
        self.assertIsNotNone(self.sim.archive.read(imported))

    def test_crafting_place_plant_gift_proposal_and_restart(self):
        gift = self.steward("gift", kind="wood", units=3)
        seeds = self.steward("gift", -441, 995, kind="tree_seeds", units=1)
        note = self.steward("note", -306, 1100, title="A quiet place", body="I enjoy visiting the clearing.")
        with self.sim.store.lock:
            offered = making.nearby_items(self.sim.store.db, self.sim.store.state(self.sim.store.db))
        self.assertFalse(offered)
        self.relocate_fixture("west-clearing")
        self.step({"choice": f"read_note:{note}"})
        self.step({"choice": f"accept_gift:{gift}"})
        self.step({"choice": f"accept_gift:{seeds}"})
        planted = self.step({"choice": "plant:tree", "x": -426, "y": 1027})
        plant = next(item for item in planted["world_items"] if item["kind"] == "tree")
        self.step({"choice": f"tend:{plant['id']}"})
        self.step({"choice": f"tend:{plant['id']}"})
        self.step({"choice": f"tend:{plant['id']}"})
        self.relocate_fixture("workshop")
        self.step({"choice": "make:bench"})
        with self.sim.store.lock:
            owned = making.owned_items(self.sim.store.db, self.sim.store.resident_id)
        bench = next(item for item in owned if item["kind"] == "bench")
        self.relocate_fixture("west-clearing")
        placed = self.step({"choice": f"place_piece:{bench['id']}", "x": -437, "y": 1083})
        self.assertIn(bench["id"], {item["id"] for item in placed["world_items"]})
        rejected = self.step({"choice": f"place_piece:{bench['id']}", "x": -370, "y": 1050})
        self.assertEqual(rejected["events"][0]["kind"], "rejected")
        with self.assertRaises(Rejected):
            self.steward("place", -437, 1083, kind="bench")
        self.relocate_fixture("home")
        self.step({"choice": "proposal", "title": "A warm room for seeds", "body": "A greenhouse for winter notes.",
                   "building": "greenhouse"})
        proposal = self.sim.stewardship()["proposals"][0]
        self.assertEqual(proposal["status"], "pending")
        self.sim.steward("review", {"id": proposal["id"], "decision": "approved"})
        self.assertEqual(self.sim.stewardship()["proposals"][0]["status"], "approved")
        self.assertNotIn("greenhouse", {item["kind"] for item in self.sim.snapshot()["world_items"]})
        self.sim.stop()
        recovered = Simulation(Store(self.path, create=False), MockProvider(), LocalArchive())
        try:
            objects = recovered.snapshot()["world_items"]
            self.assertTrue(any(item["asset"] == "deciduous" and item["id"] == plant["id"] for item in objects))
            self.assertTrue(any(item["id"] == bench["id"] and item["x"] == -437 for item in objects))
            self.assertEqual(recovered.snapshot()["identity"]["name"], "Cedar")
        finally:
            recovered.stop()

    def test_generated_material_gathering_and_invalid_stewardship(self):
        instance = None
        for site in PLACES:
            self.relocate_fixture(site)
            with self.sim.store.lock:
                db = self.sim.store.db
                available = making.close_sites(self.sim.habitat, self.sim.store.state(db), db)
            if available:
                instance, material = available[0]
                break
        self.assertIsNotNone(instance)
        self.step({"choice": f"collect:{instance}"})
        failed = self.step({"choice": f"collect:{instance}"})
        self.assertEqual(failed["events"][0]["kind"], "rejected")
        with self.sim.store.lock:
            self.assertEqual(making.supplies(self.sim.store.db, self.sim.store.resident_id)[material], 1)
        for x, y in ((float("inf"), 0), (0, 0), (-370, 1050)):
            with self.assertRaises(Rejected):
                self.steward("plant", x, y, kind="tree")
