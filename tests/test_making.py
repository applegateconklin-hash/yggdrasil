from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.support import MockProvider, until
from yggdrasil.actions import Rejected, finish
from yggdrasil.archive import browse
from yggdrasil.ecology import habitat_for
from yggdrasil.knowledge import LocalArchive
from yggdrasil import making
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.world import PLACES


class MakingTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "making.sqlite3"
        # Seed 0 has a generated, reachable site at an outdoor place anchor.
        # An arbitrary new world can legitimately have none at those anchors.
        store = Store(self.path, terrain_seed=0)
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
        self.assertTrue({"Woodworking", "Carpentry", "Drawing fundamentals", "Gardening fundamentals"}
                        <= {book["subject"] for book in catalog})
        self.step({"choice": "browse"})
        self.step({"choice": "catalog_next"})
        self.step({"choice": "browse"})
        start = self.step({"choice": "read:library-001-ia-woodworkforbegin00grif"})
        self.assertGreater(start["activity"]["pages"], 2)
        self.assertEqual(start["activity"]["page"], 0)
        middle = self.step({"choice": "next_page:library-001-ia-woodworkforbegin00grif"})
        self.assertEqual(middle["activity"]["page"], 1)
        self.step({"choice": "bookmark:library-001-ia-woodworkforbegin00grif"})
        self.step({"choice": "reading_note:library-001-ia-woodworkforbegin00grif", "title": "Drawings at the bank",
                   "body": "Water levels are a confounder."})
        bookmarked = self.step({"choice": "open_bookmark:library-001-ia-woodworkforbegin00grif"})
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
                             "library-001-ia-woodworkforbegin00grif")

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

    def test_generated_world_can_have_no_material_at_place_anchors(self):
        # Seed 5 contains gatherable habitat elsewhere, but none within the
        # collection radius of an outdoor place anchor. That is a valid world.
        other = Store(self.path.with_name("empty-nearby.sqlite3"), terrain_seed=5)
        try:
            habitat = habitat_for(5)
            self.assertTrue(any(item["asset"] in making.GATHERABLE for item in habitat.instances))
            with other.lock:
                state = other.state(other.db)
                for place in PLACES:
                    state["place"] = place
                    self.assertEqual(making.close_sites(habitat, state, other.db), [])
        finally:
            other.close()
