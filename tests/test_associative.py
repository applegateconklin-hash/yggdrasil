"""Synthetic resident-authored significance and privacy qualification."""

import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile
import sqlite3
from types import SimpleNamespace

from tests.support import MockProvider
from tools.mimir_accelerated import VirtualClock
from yggdrasil import associative, migrations, prospective
from yggdrasil.actions import schema
from yggdrasil.history_export import write_workbook
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


class AssociativeTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "world.sqlite3"
        self.store = Store(self.path)
        self.provider = MockProvider()
        self.sim = Simulation(self.store, self.provider, LocalArchive(), clock=VirtualClock(), controlled=True)
        self.addCleanup(self.sim.stop)
        self.drive("awaken", title="Alder", body="I am beginning.")
        with self.store.transaction() as db:
            state = self.store.state(db)
            state["config"].update(associative_memory=True, retries=0, interval=2)
            self.store.save(db, state)

    def drive(self, choice, **fields):
        self.provider.outputs.append({"choice": choice, **fields})
        self.sim.advance_to_ready()
        self.sim.controlled_decision()
        return self.store.db.execute("SELECT id FROM events WHERE origin='inhabitant' ORDER BY id DESC LIMIT 1").fetchone()[0]

    def test_found_stone_indifference_revision_release_and_restart(self):
        wording = "This ordinary stone reminds me of the first morning outside."
        event = self.drive("reflect", title="Stone", body=wording,
                           association={"operation": "create", "subject_type": "object",
                                        "subject_id": "stone-1", "wording": wording,
                                        "reason": "It recalls that morning.",
                                        "related": [{"type": "experience", "id": "first morning"}]})
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM associations").fetchone()[0], 1)
        state = self.store.state(self.store.db)
        shown, audit = associative.retrieve(self.store.db, state, self.store.resident_id,
                                            self.store.world_id, "I saw the stone-1 this morning")
        self.assertEqual(shown[0]["association_id"], event)
        self.assertTrue(audit[0]["selected"])
        self.drive("idle", association={"operation": "revise", "id": event,
                                         "wording": "The stone matters less now.",
                                         "reason": "The memory is still mine.", "uncertain": True,
                                         "related": []})
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM association_revisions").fetchone()[0], 2)
        self.assertEqual(self.store.db.execute("SELECT active,retired_event FROM association_links").fetchone()[0], 0)
        self.drive("rest", association={"operation": "release", "id": event,
                                         "wording": "I no longer want this association."})
        shown, _ = associative.retrieve(self.store.db, self.store.state(self.store.db), self.store.resident_id,
                                        self.store.world_id, "stone-1 first morning")
        self.assertEqual(shown, [])
        self.sim.stop()
        self.store.close()
        with closing(Store(self.path)) as reopened:
            self.assertEqual(reopened.db.execute("SELECT disposition FROM associations WHERE id=?", (event,)).fetchone()[0],
                             "released")
            self.assertEqual(reopened.db.execute("SELECT count(*) FROM association_revisions").fetchone()[0], 3)

    def test_no_automatic_attachment_and_private_context(self):
        self.drive("idle")
        self.drive("rest")
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM associations").fetchone()[0], 0)
        self.assertEqual(self.provider.calls[-1]["associative_memory"], [])
        self.assertFalse(associative.enabled({}))
        self.assertEqual(migrations.version(self.store.db), 20)

    def test_invalid_optional_memory_does_not_discard_ordinary_action(self):
        with self.store.transaction() as db:
            state = self.store.state(db)
            state["config"]["prospective_memory"] = True
            self.store.save(db, state)
        before = self.store.db.execute("SELECT count(*) FROM events WHERE origin='inhabitant'").fetchone()[0]
        event = self.drive("idle", prospective={"operation": "revise", "id": 999999},
                           association={"operation": "release", "id": 999999})
        self.assertEqual(self.store.db.execute(
            "SELECT count(*) FROM events WHERE origin='inhabitant'").fetchone()[0], before + 1)
        row = self.store.db.execute("SELECT kind,details FROM events WHERE id=?", (event,)).fetchone()
        self.assertEqual(row["kind"], "idle")
        rejected = json.loads(row["details"])["optional_memory_rejections"]
        self.assertEqual({item["field"] for item in rejected}, {"prospective", "association"})
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM associations").fetchone()[0], 0)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM prospective_intentions").fetchone()[0], 0)

    def test_unavailable_memory_ids_are_not_offered_to_the_model(self):
        fields = schema(["idle"], True, True, set(), set())["anyOf"][0]["properties"]
        self.assertEqual(fields["prospective"]["properties"]["operation"]["enum"], ["create"])
        self.assertNotIn("id", fields["prospective"]["properties"])
        self.assertEqual(fields["association"]["properties"]["operation"]["enum"], ["create"])
        self.assertNotIn("id", fields["association"]["properties"])
        fields = schema(["idle"], True, True, {11}, {22})["anyOf"][0]["properties"]
        self.assertEqual(fields["prospective"]["anyOf"][1]["properties"]["id"]["enum"], [11])
        self.assertEqual(fields["association"]["anyOf"][1]["properties"]["id"]["enum"], [22])

    def test_memory_operations_follow_visible_record_state(self):
        fields = schema(["idle"], True, True,
                        {11: "active", 12: "paused", 13: "abandoned", 14: "completed"},
                        {21: "active", 22: "released"})["anyOf"][0]["properties"]
        prospective_forms = fields["prospective"]["anyOf"]
        association_forms = fields["association"]["anyOf"]
        self.assertEqual(prospective_forms[1]["properties"]["id"]["enum"], [11])
        self.assertNotIn("resume", prospective_forms[1]["properties"]["operation"]["enum"])
        self.assertEqual(prospective_forms[2]["properties"]["id"]["enum"], [12])
        self.assertEqual(prospective_forms[2]["properties"]["operation"]["enum"],
                         ["revise", "abandon", "resume", "complete"])
        self.assertEqual(prospective_forms[3]["properties"]["id"]["enum"], [13])
        self.assertEqual(prospective_forms[3]["properties"]["operation"]["enum"], ["resume"])
        self.assertNotIn(14, prospective_forms[-1]["properties"]["related_id"]["enum"])
        self.assertEqual(association_forms[1]["properties"]["id"]["enum"], [21])
        self.assertEqual(association_forms[1]["properties"]["operation"]["enum"], ["revise", "release"])
        self.assertEqual(association_forms[2]["properties"]["id"]["enum"], [22])
        self.assertEqual(association_forms[2]["properties"]["operation"]["enum"], ["resume"])

    def test_invalid_state_operations_are_rejected_by_server(self):
        with self.store.transaction() as db:
            state = self.store.state(db)
            state["config"]["prospective_memory"] = True
            self.store.save(db, state)
        intention = self.drive("idle", prospective={"operation": "create", "wording": "Return later."})
        self.drive("idle", prospective={"operation": "abandon", "id": intention})
        with self.assertRaisesRegex(ValueError, "current state"):
            prospective.validate(self.store.db, self.store.resident_id,
                                 {"operation": "defer", "id": intention},
                                 action="idle", body="", tick=self.store.state(self.store.db)["tick"])
        association = self.drive("idle", association={"operation": "create", "subject_type": "idea",
                                 "subject_id": "rain", "wording": "Rain feels familiar."})
        self.drive("idle", association={"operation": "release", "id": association})
        with self.assertRaisesRegex(ValueError, "current state"):
            associative.validate(self.store.db, self.store.resident_id,
                                 {"operation": "revise", "id": association}, action="idle", body="")

    def test_actor_isolation_and_reflection_does_not_imply_significance(self):
        self.drive("reflect", title="A possibility", body="This object might matter one day, or might not.")
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM associations").fetchone()[0], 0)
        event = self.drive("idle", association={"operation": "create", "subject_type": "idea",
                                         "subject_id": "rain", "wording": "Rain feels familiar.",
                                         "reason": "I recall an earlier walk."})
        shown, _ = associative.retrieve(self.store.db, self.store.state(self.store.db),
                                        "another-resident", self.store.world_id, "rain familiar walk")
        self.assertEqual(shown, [])
        with self.assertRaises(ValueError):
            associative.validate(self.store.db, "another-resident", {"operation": "release", "id": event},
                                 action="idle", body="")

    def test_competing_context_and_exposure_audit(self):
        for index in range(4):
            self.drive("idle", association={"operation": "create", "subject_type": "idea",
                                             "subject_id": "home",
                                             "wording": f"Home {index} reminds me of a day.",
                                             "reason": "I remember it."})
        self.sim.advance_controlled(self.sim.clock() + 2 * associative.COOLDOWN_TICKS + 1)
        state = self.store.state(self.store.db)
        shown, audit = associative.retrieve(self.store.db, state, self.store.resident_id,
                                            self.store.world_id, "home memory")
        self.assertEqual(len(shown), 2)
        self.assertEqual(sum(item["reason"] == "exposure_limit" for item in audit), 2, audit)
        event = self.drive("rest")
        self.assertEqual(len(self.provider.calls[-1]["associative_memory"]), 2)
        rows = self.store.db.execute("SELECT included,selected_action FROM association_retrievals "
                                     "WHERE event_id=?", (event,)).fetchall()
        self.assertEqual(sum(row[0] for row in rows), 2)
        self.assertTrue(all(row[1] == "rest" for row in rows))

    def test_workbook_links(self):
        event = self.drive("idle", association={"operation": "create", "subject_type": "place",
                                             "subject_id": "home", "wording": "Home matters to me.",
                                             "reason": "It is familiar."})
        target = Path(self.temp.name) / "history.xlsx"
        write_workbook(self.store.db, target)
        with ZipFile(target) as archive:
            workbook = archive.read("xl/workbook.xml").decode()
            self.assertIn("Personal Significance", workbook)
            self.assertIn("Association Exposures", workbook)
            self.assertIn("Association Revisions", workbook)
            self.assertIn("Association Relationships", workbook)
            self.assertIn("Released Associations", workbook)
            self.assertIn(str(event), archive.read("xl/worksheets/sheet3.xml").decode())

    def test_schema19_staged_upgrade_and_rollback_do_not_invent_associations(self):
        self.sim.stop()
        source = Path(self.temp.name) / "legacy.sqlite3"
        with closing(Store(source)) as legacy:
            legacy.db.execute("DROP TABLE association_retrievals")
            legacy.db.execute("DROP TABLE association_links")
            legacy.db.execute("DROP TABLE association_revisions")
            legacy.db.execute("DROP TABLE associations")
            legacy.db.execute("DELETE FROM schema_migrations WHERE version=20")
            legacy.db.execute("PRAGMA user_version=19")
            legacy.db.commit()
            migrations.verify(legacy.db, expected=19, full=True)
        from tools.preserve import capture
        baseline = Path(self.temp.name) / "baseline"
        upgraded = Path(self.temp.name) / "upgraded"
        rollback = Path(self.temp.name) / "rollback"
        capture(source, baseline)
        capture(baseline / "world.sqlite3", upgraded, operation="upgrade")
        capture(baseline / "world.sqlite3", rollback, operation="rollback")
        with closing(sqlite3.connect(upgraded / "world.sqlite3")) as db:
            self.assertEqual(migrations.version(db), 20)
            self.assertEqual(db.execute("SELECT count(*) FROM associations").fetchone()[0], 0)
            migrations.verify(db, full=True)
        with closing(sqlite3.connect(rollback / "world.sqlite3")) as db:
            self.assertEqual(migrations.version(db), 19)
            migrations.verify(db, expected=19, full=True)

    def test_populated_collection_stays_bounded(self):
        for index in range(64):
            self.drive("idle", association={"operation": "create", "subject_type": "idea",
                                             "subject_id": "home", "wording": f"Home association {index}.",
                                             "reason": "A distinct personal description."})
        self.sim.advance_controlled(self.sim.clock() + 2 * associative.COOLDOWN_TICKS + 1)
        state = self.store.state(self.store.db)
        shown, audit = associative.retrieve(self.store.db, state, self.store.resident_id,
                                            self.store.world_id, "home")
        self.assertEqual(len(audit), 64)
        self.assertLessEqual(len(shown), associative.MAX_VISIBLE)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM associations").fetchone()[0], 64)
        self.drive("idle")
        self.assertLessEqual(len(self.provider.calls[-1]["associative_memory"]), associative.MAX_VISIBLE)
        self.assertEqual(self.store.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_two_residents_can_differ_on_one_subject_without_leakage(self):
        first = self.drive("idle", association={"operation": "create", "subject_type": "object",
                                              "subject_id": "shared-stone", "wording": "I value this stone.",
                                              "reason": "It recalls my walk."})
        second_actor = "synthetic-second-resident"
        with self.store.transaction() as db:
            state = self.store.state(db)
            db.execute("INSERT INTO actors VALUES (?, 'resident', NULL)", (second_actor,))
            event = self.store.event(db, state, "inhabitant", "reflect", "Synthetic second resident note.",
                                     witness=second_actor)
            item = associative.validate(db, second_actor,
                                        {"operation": "create", "subject_type": "object",
                                         "subject_id": "shared-stone", "wording": "I dislike this stone.",
                                         "reason": "It recalls a difficult walk."}, action="idle", body="")
            associative.persist(db, SimpleNamespace(resident_id=second_actor, world_id=self.store.world_id),
                                event, "fixture-second", item, action="idle")
        state = self.store.state(self.store.db)
        resident_a, _ = associative.retrieve(self.store.db, state, self.store.resident_id,
                                             self.store.world_id, "shared-stone walk")
        resident_b, _ = associative.retrieve(self.store.db, state, second_actor,
                                             self.store.world_id, "shared-stone walk")
        self.assertEqual(resident_a[0]["association_id"], first)
        self.assertNotEqual(resident_a[0]["wording"], resident_b[0]["wording"])
        self.assertEqual(len(resident_a), 1)
        self.assertEqual(len(resident_b), 1)

    def test_object_relocation_removal_and_analogical_link_do_not_claim_possession(self):
        with self.store.transaction() as db:
            state = self.store.state(db)
            creation = self.store.event(db, state, "world", "synthetic_object", "A made container exists.",
                                        witness=self.store.resident_id)
            db.execute("INSERT INTO world_items(id,actor,kind,asset,x,y,radius,title,text,event_id,updated_event) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       ("container-1", self.store.resident_id, "object", "box", 1, 2, 0,
                        "Container", "An empty container", creation, creation))
        association = self.drive("idle", association={"operation": "create", "subject_type": "object",
                                                    "subject_id": "container-1",
                                                    "wording": "This container reminds me of a future discovery.",
                                                    "reason": "I made it while wondering what I might find.",
                                                    "related": [{"type": "idea", "id": "future discovery"}]})
        with self.store.transaction() as db:
            db.execute("UPDATE world_items SET x=NULL,y=NULL WHERE id='container-1'")
        shown, _ = associative.retrieve(self.store.db, self.store.state(self.store.db), self.store.resident_id,
                                        self.store.world_id, "future discovery")
        self.assertEqual(shown[0]["association_id"], association)
        self.assertNotIn("available", json.dumps(shown).casefold())
        self.assertEqual(self.store.db.execute("SELECT x,y FROM world_items WHERE id='container-1'").fetchone()[:],
                         (None, None))

    def test_abandoned_intention_does_not_release_significance(self):
        with self.store.transaction() as db:
            state = self.store.state(db)
            state["config"]["prospective_memory"] = True
            self.store.save(db, state)
        body = "The garden matters to me. I intend to visit it after resting."
        event = self.drive("reflect", title="Garden", body=body,
                           association={"operation": "create", "subject_type": "place", "subject_id": "garden",
                                        "wording": "The garden matters to me.", "reason": "I feel at ease there."},
                           prospective={"operation": "create", "wording": "I intend to visit it after resting.",
                                        "trigger": "after resting"})
        self.drive("idle", prospective={"operation": "abandon", "id": event})
        self.assertEqual(self.store.db.execute("SELECT disposition FROM associations WHERE id=?", (event,)).fetchone()[0],
                         "active")
        self.assertEqual(self.store.db.execute("SELECT status FROM intentions WHERE id=?", (event,)).fetchone()[0],
                         "abandoned")


if __name__ == "__main__":
    unittest.main()
