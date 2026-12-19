"""An empty registry can launch and create its first selected world safely."""

from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import unittest

from tests.support import MockProvider
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.world_manager import WorldManager, checked_path, registry_path


class EmptyWorldLabTests(unittest.TestCase):
    def test_empty_bootstrap_refuses_an_existing_unregistered_database(self):
        with TemporaryDirectory() as folder:
            base = Path(folder) / "world.sqlite3"
            base.write_bytes(b"existing owner data")
            with self.assertRaisesRegex(RuntimeError, "cannot be hidden"):
                WorldManager(base, empty=True)
            self.assertEqual(base.read_bytes(), b"existing owner data")

    def test_empty_bootstrap_refuses_orphaned_saved_world_records(self):
        with TemporaryDirectory() as folder:
            base = Path(folder) / "world.sqlite3"
            with closing(WorldManager(base, empty=True)):
                pass
            with closing(sqlite3.connect(registry_path(base))) as db, db:
                identifier = "a" * 32
                db.execute("INSERT INTO saved_worlds VALUES(?,?,?,?,?,?,?)",
                           (identifier, "Orphan", "orphan", 1, "2026-01-01T00:00:00Z", None, None))
            with self.assertRaisesRegex(RuntimeError, "saved worlds but no selected"):
                WorldManager(base, empty=True)

    def test_empty_restart_and_first_world_creation(self):
        with TemporaryDirectory() as folder:
            base = Path(folder) / "new-install" / "world.sqlite3"
            base.parent.mkdir()
            with closing(WorldManager(base, empty=True)) as manager:
                self.assertFalse(base.exists())
                self.assertTrue(manager.describe()["empty"])
                self.assertEqual(manager.describe()["worlds"], [])
            with closing(WorldManager(base, empty=True)) as manager:
                self.assertTrue(manager.describe()["empty"])
                self.assertFalse(base.exists())
                profile = next(item for item in manager.profiles()
                               if item["name"] == "FULL COGNITIVE WORKSPACE — FRESH START")
                attached = []
                def factory(store):
                    return Simulation(store, MockProvider(), LocalArchive(), held=True)
                result = manager.execute("create", {"world": None, "revision": None, "confirm": True,
                    "name": "First world", "classification": "test", "terrain": "new",
                    "profile_id": profile["id"], "welcome_letter": True},
                    factory, lambda item: None, lambda sim, access: attached.append(sim))
                self.assertEqual(result["current"], result["created"])
                self.assertEqual(result["worlds"][0]["classification"], "test")
                self.assertTrue(manager.active.paused)
                self.assertIsNone(manager.active.snapshot()["identity"])
                self.assertTrue(checked_path(base, manager.selection()).exists())
                first_path = checked_path(base, manager.selection())
                self.assertFalse(base.exists())
                self.assertEqual(attached, [manager.active])
                second = manager.execute("create", {"world": result["created"],
                    "revision": manager.active.runtime_id, "confirm": True,
                    "name": "Second world", "classification": "test", "terrain": "new"},
                    factory, lambda item: None, lambda sim, access: attached.append(sim))["created"]
                manager.execute("switch", {"world": result["created"],
                    "revision": manager.active.runtime_id, "target": second},
                    factory, lambda item: None, lambda sim, access: attached.append(sim))
                manager.execute("delete", {"world": second,
                    "revision": manager.active.runtime_id, "target": result["created"], "confirm": True},
                    factory, lambda item: None, lambda sim, access: attached.append(sim))
                self.assertFalse(first_path.exists())
            with closing(WorldManager(base, empty=True)) as manager:
                self.assertEqual(manager.selection().id, second)
                self.assertTrue(checked_path(base, manager.selection()).exists())


if __name__ == "__main__":
    unittest.main()
