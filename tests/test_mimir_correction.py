import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.support import MockProvider, until
from yggdrasil.actions import offer
from yggdrasil.knowledge import LocalArchive
from yggdrasil.opportunities import LOCAL_KINDS
from yggdrasil.opportunities import project as project_opportunities
from yggdrasil.perception import describe
from yggdrasil.simulation import SYSTEM, Simulation
from yggdrasil.store import Store


class MimirCorrectionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "world.sqlite3"
        self.open_world()
        self.step("awaken", title="Hawthorn", body="An independent resident.")

    def open_world(self):
        self.store = Store(self.path)
        with self.store.transaction() as db:
            state = self.store.state(db)
            state["config"]["paused"] = True
            self.store.save(db, state)
        self.provider = MockProvider()
        self.archive = LocalArchive()
        self.sim = Simulation(self.store, self.provider, self.archive)
        self.addCleanup(self.sim.stop)

    def step(self, choice, **fields):
        observed = len(self.provider.calls)
        self.provider.outputs.append({"choice": choice, **fields})
        self.sim.admin("step", {})
        until(lambda: len(self.provider.calls) > observed and not self.sim.snapshot()["status"]["busy"])
        event = self.sim.snapshot()["events"][0]
        self.assertEqual(event["details"].get("choice"), choice, event)
        return event

    def observation(self):
        with self.store.transaction() as db:
            state = self.sim.world(db)
            choices = offer(state, db, self.store, self.archive, self.sim.habitat,
                            self.sim.presence, self.sim.research, self.sim.ecology.animals)
            return json.loads(self.sim.observation(db, state, choices))

    def test_reflection_remains_available_without_crowding_memory(self):
        with self.store.transaction() as db:
            state = self.sim.world(db)
            event = self.store.event(db, state, "inhabitant", "inspect", "Hearth observation")
            self.store.remember(db, event, "experience", "At the Hearth I inspected a metal tool.")
        body = "At the Hearth I considered the same familiar subject and wrote the same complete note."
        for index in range(5):
            self.step("reflect", title=f"Hearth notes {index}", body=body)
        context = self.observation()
        self.assertIn("reflect", context["choices"])
        self.assertIn("move:library", context["choices"])
        self.assertEqual(sum(r["category"] == "journal" for r in context["recalled_memory"]), 1)
        self.assertIn(event, {r["event_id"] for r in context["recalled_memory"]})
        self.assertEqual(next(r for r in context["recent_outcomes"] if r["action"] == "reflect")["recent_count"], 5)
        with self.store.lock:
            self.assertEqual(self.store.db.execute("SELECT count(*) FROM artifacts WHERE kind='reflect'").fetchone()[0], 5)

    def test_reading_can_revisit_or_progress_after_an_interruption(self):
        self.step("browse")
        self.assertFalse(self.step("browse")["details"]["catalog_result"]["changed"])
        key = self.archive.browse()[0]["id"]
        first = self.step("read:" + key)
        self.assertIn("Opened book", first["display"])
        self.assertIn("Passage 1", first["display"])
        self.step("reflect", title="A thought", body="An interruption between two reading sessions.")
        second = self.step("read:" + key)
        self.assertEqual((first["details"]["page"], second["details"]["page"]), (1, 1))
        self.assertFalse(second["details"]["new_passage"])
        self.assertIn("Revisited previously read passage", second["display"])
        continuation = self.observation()["choices"]
        self.assertIn("read_unread:" + key, continuation)
        self.assertIn("page 2", continuation["read_unread:" + key])

        # Introduce a second passage through normal authored-library storage.
        with self.store.transaction() as db:
            state = self.sim.world(db)
            event = self.store.event(db, state, "owner", "library_add", "Added a qualification work.")
            db.execute("INSERT INTO library_works VALUES (?,?,?,?,?,?,?)",
                       ("fixture-pages", "Multi-part salt lantern", "Care", "Part one.\n\nPart two.", "Fixture",
                        "Test", event))
            state["recent_readings"].append("fixture-pages")
            self.store.save(db, state)
        opening = self.step("read:fixture-pages")
        self.assertIn("Opened book", opening["display"])
        self.assertIn("Passage 1 of 2", opening["display"])
        pending = self.observation()["choices"]
        self.assertIn("pages without reading", pending["read:fixture-pages"])
        self.assertIn("read_unread:fixture-pages", pending)
        self.step("idle")
        self.sim.stop()
        self.open_world()
        advanced = self.step("read_unread:fixture-pages")
        self.assertEqual(advanced["details"]["page"], 2)
        self.assertTrue(advanced["details"]["new_passage"])
        self.assertIn("Completed book", advanced["display"])
        self.assertIn("100% encountered", advanced["display"])
        self.assertIn("all pages have reading", self.observation()["choices"]["read:fixture-pages"])

    def test_route_and_nearby_objects_reach_bounded_model_context(self):
        self.assertIn("Walking through the crossing opens routes", SYSTEM)
        with self.store.transaction() as db:
            state = self.sim.world(db)
            state["config"].update(context=4096, tokens=640)
            self.store.save(db, state)
        context = self.observation()
        self.assertEqual(context["location"], "The Hearth")
        self.assertIn("move:library", context["choices"])
        self.assertIn("inspect:bed", context["choices"])
        self.assertIn("bed", {item["id"] for item in context["direct"]["objects"]})
        self.assertLessEqual(len(json.dumps(context, ensure_ascii=False, separators=(",", ":")).encode()), 7296)
        self.step("inspect:bed")
        self.step("move:library")
        self.assertEqual(self.sim.snapshot()["activity"]["kind"], "moving")

    def test_opportunities_are_grounded_and_preserve_action_contract(self):
        context = self.observation()
        routes = {item["action"]: item for item in context["opportunities"]["routes"]}
        here = {item["action"]: item for item in context["opportunities"]["here"]}
        self.assertEqual(routes["move:library"]["basis"], "known_route")
        self.assertIn("Shelves", routes["move:library"]["map_description"])
        inspected_choice = next(key for key in here if key.startswith("inspect:"))
        self.assertEqual(here[inspected_choice]["basis"], "directly_visible")
        self.assertNotIn("inspect:workbench", here)
        self.assertNotIn("make:bench", context["choices"])
        self.assertTrue(all(item["action"] in context["choices"] for item in (*routes.values(), *here.values())))
        offered_kinds = {choice.partition(":")[0] for choice in context["choices"]} & LOCAL_KINDS
        self.assertEqual(set(context["opportunities"]["here_kind_counts"]), offered_kinds)
        self.assertEqual({choice.partition(":")[0] for choice in here}, offered_kinds)
        inspected = self.step(inspected_choice)
        again = self.observation()
        card = next(item for item in again["opportunities"]["here"] if item["action"] == inspected_choice)
        self.assertEqual(card["last_committed_event"], inspected["id"])
        self.assertFalse(card["target_changed_since_last_view"])
        self.assertIn("reflect", again["choices"])

    def test_projection_toggle_changes_only_observation_section(self):
        enabled = self.observation()
        self.sim.opportunities_enabled = False
        disabled = self.observation()
        self.assertNotIn("opportunities", disabled)
        self.assertEqual(disabled, {key: value for key, value in enabled.items() if key != "opportunities"})

    def test_local_card_sampling_does_not_depend_on_offer_order(self):
        with self.store.transaction() as db:
            state = self.sim.world(db)
            choices = offer(state, db, self.store, self.archive, self.sim.habitat,
                            self.sim.presence, self.sim.research, self.sim.ecology.animals)
            scene = describe(state, self.sim.habitat, self.sim.ecology.animals)
            first = project_opportunities(db, state, choices, scene, {}, None)
            reverse = project_opportunities(db, state, dict(reversed(list(choices.items()))), scene, {}, None)
        self.assertEqual(first["here"], reverse["here"])
        self.assertEqual(first["here_kind_counts"], reverse["here_kind_counts"])

    def test_workbench_recipe_card_requires_real_stock(self):
        self.step("move:workshop")
        self.step("inspect:workbench")
        context = self.observation()
        self.assertNotIn("make:bench", context["choices"])
        self.assertIn("inspect:workbench", context["choices"])
        with self.store.transaction() as db:
            db.execute("INSERT INTO inventory(actor,material,units) VALUES (?,?,?)",
                       (self.store.resident_id, "wood", 3))
        stocked = self.observation()
        self.assertIn("make:bench", stocked["choices"])
        self.assertIn("make:bench", {item["action"] for item in stocked["opportunities"]["here"]})
        self.assertIn("make:birdhouse", {item["action"] for item in stocked["opportunities"]["here"]})

    def test_voluntary_intention_has_durable_status_and_observed_progress(self):
        draft = self.step("draft", title="Weather notes", body="An initial outline.")
        artifact = f"draft-{draft['id']}"
        plan = self.step("intent_start", title="Develop the notes", body="Revise the draft.",
                         link="artifact:" + artifact)
        key = "intent_update:" + str(plan["id"])
        change = self.step("revise:" + artifact, title="Weather notes", body="A revised outline.")
        self.step(key, status="paused")
        self.sim.stop()
        self.open_world()
        saved = self.observation()["intentions"][0]
        self.assertEqual(saved["status"], "paused")
        self.assertEqual(saved["progress"], {"kind": "draft", "event_id": change["id"]})
        self.step(key, status="active")
        self.step(key, status="abandoned")
        self.assertEqual(self.observation()["intentions"][0]["status"], "abandoned")
        self.assertEqual(self.sim.snapshot()["identity"]["name"], "Hawthorn")

    def test_diagnostics_are_optional_and_exclude_authored_text(self):
        self.assertFalse(self.sim.diagnostics.path.exists())
        original = self.observation()
        self.sim.admin("decision-diagnostics", {"enabled": True})
        self.assertEqual(self.observation(), original)
        private = "An authored sentence for the journal only."
        committed = self.step("reflect", title="Private", body=private)
        rows = until(lambda: self.sim.diagnostics.records() or None)
        self.assertEqual(rows[0]["event_id"], committed["id"])
        self.assertEqual(rows[0]["outcome"], "committed")
        self.assertEqual(rows[0]["attempts"][0]["selected_action"], "reflect")
        self.assertNotIn(private, json.dumps(rows))
        self.sim.admin("decision-diagnostics", {"enabled": False})
        self.step("idle")
        self.assertEqual(self.sim.diagnostics.records(), rows)
        self.assertIn("not directly visible", self.observation()["sky_outside"]["basis"])
