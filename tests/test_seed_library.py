import hashlib
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from yggdrasil.actions import Actions, offer
from yggdrasil.knowledge import CATALOG_PAGE, SEED_COUNT, SEED_MANIFEST_SHA256, LocalArchive
from yggdrasil.store import Store


RETIRED_IDS = {
    "book-light", "book-lever", "book-ledger", "book-questions",
    "book-edges", "book-rhythm", "book-leaf", "book-moth",
}


class SeedLibraryTests(unittest.TestCase):
    def setUp(self):
        self.archive = LocalArchive()

    def test_exact_expansion_is_the_only_seed_catalog_and_all_payloads_verify(self):
        manifest_path = Path(__file__).resolve().parents[1] / "yggdrasil" / "library_data" / "manifest.json"
        raw = manifest_path.read_bytes()
        manifest = json.loads(raw.decode("utf-8"))
        catalog = self.archive.browse()
        ids = {book["id"] for book in catalog}
        self.assertEqual(hashlib.sha256(raw).hexdigest(), SEED_MANIFEST_SHA256)
        self.assertEqual(manifest["release"], "vesper-library-expansion-001")
        self.assertEqual(manifest["distinct_books"], SEED_COUNT)
        self.assertEqual(len(catalog), SEED_COUNT)
        self.assertEqual(len(ids), SEED_COUNT)
        self.assertFalse(RETIRED_IDS & ids)
        self.assertTrue(all(book["difficulty"] == "Introductory" and book["author"]
                            and book["historical_note"] and book["license"].startswith("Public domain")
                            for book in catalog))
        for book in catalog:
            loaded = self.archive.read(book["id"])
            source = next(item for item in manifest["books"] if item["id"] == book["id"])
            self.assertEqual(hashlib.sha256(loaded["body"].encode("utf-8")).hexdigest(),
                             source["installed_sha256"], book["id"])
            self.assertTrue(loaded["body"].strip())
            self.assertEqual(loaded["content_sha256"], source["installed_sha256"])

    def test_catalog_search_and_direct_read_never_resolve_retired_seed_ids(self):
        for retired in RETIRED_IDS:
            self.assertIsNone(self.archive.read(retired))
        results = self.archive.search("The Long Arm A lever trades distance")
        self.assertFalse(RETIRED_IDS & {item["id"] for item in results})

    def test_browsing_and_reading_expose_bounded_passages_from_full_books(self):
        catalog = self.archive.browse()
        self.assertGreater(len(catalog), CATALOG_PAGE)
        book = catalog[0]
        first = self.archive.passage(book["id"], 0)
        self.assertEqual(first["offset"], 0)
        self.assertLessEqual(len(first["body"]), 1200)
        self.assertTrue(first["has_more"])
        next_passage = self.archive.passage(book["id"], 1200)
        self.assertEqual(next_passage["offset"], 1200)
        self.assertNotEqual(first["body"], next_passage["body"])

    def test_legacy_snapshot_references_are_preserved_but_not_offered_or_readable(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "legacy-fixture.sqlite3"
            store = Store(path)
            with store.transaction() as db:
                state = store.state(db)
                state["identity"] = {"id": "resident-1", "name": "Alder", "description": "A person.",
                                      **{key: [] for key in ("interest", "preference", "goal", "project", "relationship")}}
                state["recent_readings"] = ["book-lever"]
                state["activity"].update(kind="reading", label="Reading a retired work", resource="book-lever")
                event = store.event(db, state, "inhabitant", "read", "Historical read receipt.",
                                    choice="read:book-lever")
                store.remember(db, event, "discovery", "Historical book memory stays intact.")
                store.save(db, state)
                db.execute("INSERT INTO artifacts VALUES(?,?,?,?,?,?,?,?)",
                           ("creation-owner-doc", event, event, "write", "Owner document",
                            "Leave this artifact unchanged.", "Notes", 0))
            before_state = store.db.execute("SELECT state FROM world WHERE id=1").fetchone()[0]
            before_events = store.db.execute("SELECT id,kind,summary,details FROM events").fetchall()
            before_memories = store.db.execute("SELECT event_id,kind,content FROM memories").fetchall()
            before_artifact = store.db.execute("SELECT * FROM artifacts WHERE id='creation-owner-doc'").fetchone()
            state = store.state(store.db)
            choices = offer(state, store.db, store, self.archive)
            self.assertFalse(any(choice == f"read:{identifier}" for identifier in RETIRED_IDS for choice in choices))
            self.assertFalse(any(choice.startswith("read:") and choice.split(":", 1)[1] in RETIRED_IDS
                                 for choice in choices))
            self.assertIsNone(self.archive.read(state["activity"]["resource"]))
            with self.assertRaisesRegex(ValueError, "no longer available"):
                Actions(store, self.archive).execute(store.db, state,
                    {"choice": "read:book-lever"}, "legacy-forbidden-read", {})
            self.assertEqual(store.db.execute("SELECT state FROM world WHERE id=1").fetchone()[0], before_state)
            self.assertEqual(store.db.execute("SELECT id,kind,summary,details FROM events").fetchall(), before_events)
            self.assertEqual(store.db.execute("SELECT event_id,kind,content FROM memories").fetchall(), before_memories)
            self.assertEqual(store.db.execute("SELECT * FROM artifacts WHERE id='creation-owner-doc'").fetchone(),
                             before_artifact)
            store.close()

    def test_missing_or_changed_seed_assets_fail_closed_without_a_legacy_fallback(self):
        source = Path(__file__).resolve().parents[1] / "yggdrasil" / "library_data"
        with TemporaryDirectory() as directory:
            target = Path(directory) / "library"
            shutil.copytree(source, target)
            (target / "texts.zip").unlink()
            with self.assertRaisesRegex(RuntimeError, "no legacy fallback"):
                LocalArchive(target)
            shutil.copytree(source, target / "restored")
            manifest = json.loads((target / "restored" / "manifest.json").read_text(encoding="utf-8"))
            manifest["books"].pop()
            (target / "restored" / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "manifest failed its integrity check"):
                LocalArchive(target / "restored")


if __name__ == "__main__":
    unittest.main()
