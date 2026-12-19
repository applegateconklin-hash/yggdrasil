"""Journal allowance applies to committed resident actions in world time."""

import tempfile
from contextlib import closing
from pathlib import Path
import unittest

from yggdrasil.actions import Actions, Rejected, journal_allowance, offer
from yggdrasil.knowledge import LocalArchive
from yggdrasil.store import Store


class JournalPolicyTests(unittest.TestCase):
    def test_zero_allowance_removes_only_journal_action(self):
        with tempfile.TemporaryDirectory() as folder, closing(Store(Path(folder) / "world.sqlite3")) as store:
            archive = LocalArchive()
            with store.transaction() as db:
                state = store.state(db)
                state["identity"] = {"id": store.resident_id, "name": "Alder", "description": "Here.",
                                     **{key: [] for key in ("interest", "preference", "goal", "project", "relationship")}}
                state["config"]["behavior"] = {"version": 1, "journal_limit": 0}
                choices = offer(state, db, store, archive)
                self.assertNotIn("reflect", choices)
                self.assertIn("idle", choices)
                self.assertIsNone(journal_allowance(db, state, store.resident_id)["next_tick"])
                with self.assertRaises(Rejected):
                    Actions(store, archive).execute(db, state, {"choice": "reflect", "title": "No",
                        "body": "A journal entry."}, "zero-policy-attempt", {})

    def test_rolling_allowance_rejection_and_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "world.sqlite3"
            archive = LocalArchive()
            with closing(Store(path)) as store:
                with store.transaction() as db:
                    state = store.state(db)
                    state["identity"] = {"id": store.resident_id, "name": "Alder", "description": "Here.",
                                         **{key: [] for key in ("interest", "preference", "goal", "project", "relationship")}}
                    state["config"]["behavior"] = {"version": 1, "journal_limit": 10}
                    store.save(db, state)
                for number in range(10):
                    with store.transaction() as db:
                        state = store.state(db)
                        state["tick"] = number * 60
                        Actions(store, archive).execute(db, state, {"choice": "reflect", "title": str(number),
                            "body": "A voluntary note."}, f"journal-{number}", {})
                        store.save(db, state)
                with store.transaction() as db:
                    state = store.state(db)
                    usage = journal_allowance(db, state, store.resident_id)
                    self.assertEqual((usage["used"], usage["remaining"], usage["next_tick"]), (10, 0, 3600))
                    self.assertNotIn("reflect", offer(state, db, store, archive))
                    self.assertIn("idle", offer(state, db, store, archive))
                    with self.assertRaises(Rejected):
                        Actions(store, archive).execute(db, state, {"choice": "reflect", "title": "Eleventh",
                            "body": "Another note."}, "journal-11", {})
                    self.assertEqual(db.execute("SELECT count(*) FROM events WHERE kind='reflect'").fetchone()[0], 10)
            with closing(Store(path, create=False)) as reopened:
                with reopened.transaction() as db:
                    state = reopened.state(db)
                    self.assertEqual(journal_allowance(db, state, reopened.resident_id)["remaining"], 0)
                    state["tick"] = 3600
                    self.assertEqual(journal_allowance(db, state, reopened.resident_id)["remaining"], 1)
                    self.assertIn("reflect", offer(state, db, reopened, archive))


if __name__ == "__main__":
    unittest.main()
