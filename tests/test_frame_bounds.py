"""Exact UTF-8 bounds for derived cognition and authoritative observation."""

import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.support import MockProvider, until
from tools.mimir_accelerated import VirtualClock
from yggdrasil import cognitive
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import ObservationBudgetExceeded, Simulation
from yggdrasil.store import Store


def size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def observation(choices):
    return {
        "cognitive": {"episodic_memory": [
            {"source_event": n, "basis": "experienced", "content": "🌲" * 250}
            for n in range(12)]},
        "opportunities": {"here": [
            {"action": f"inspect:{n}", "basis": "directly_visible", "detail": "樹" * 30}
            for n in range(180)], "routes": [], "here_kind_counts": {"inspect": 180}},
        "messages": [{"id": 1, "pending": True, "body": "Please discuss the lantern.",
                      "basis": "communicated"},
                     {"id": 2, "pending": False, "body": "Earlier message.",
                      "basis": "communicated"}],
        "recent_events": [{"event_id": n, "summary": "🌲" * 80} for n in range(8)],
        "recent_outcomes": [{"outcome": "🌲" * 80} for _ in range(8)],
        "recalled_memory": [{"content": "🌲" * 150, "basis": "experienced"} for _ in range(8)],
        "current_reading_or_document": {"body": "🌲" * 1800, "basis": "encountered text"},
        "intentions": [{"note": "🌲" * 150} for _ in range(4)],
        "choices": choices,
    }


class FrameBoundTests(unittest.TestCase):
    def test_memory_cue_and_pending_visitor_survive_combined_budget(self):
        with TemporaryDirectory() as root:
            with closing(Store(Path(root) / "combined.sqlite3", terrain_seed=0)) as store:
                provider = MockProvider([{"choice": "awaken", "title": "Alder",
                                          "body": "I am beginning here."}])
                sim = Simulation(store, provider, LocalArchive(),
                                 clock=VirtualClock(), controlled=True)
                sim.advance_to_ready()
                sim.controlled_decision()
                with store.transaction() as db:
                    state = store.state(db)
                    state["config"]["cognitive"] = {"memory": True, "working": True,
                                                      "curiosity": True, "intentions": True}
                    for n in range(30):
                        event = store.event(db, state, "world", "observe", f"Saw marker {n}.",
                                            witness=store.resident_id)
                        store.remember(db, event, "experience", f"Marker {n}: " + "fern " * 400)
                    direct = store.event(db, state, "world", "observe", "Saw a rareanchor shell.",
                                         witness=store.resident_id)
                    store.remember(db, direct, "experience", "The rareanchor shell lay beside the path.")
                    store.save(db, state)
                try:
                    visit = sim.visitor("enter", {})["visit"]
                    with store.transaction() as db:
                        state = store.state(db)
                        state["visitor"].update(x=255, y=240)
                        store.save(db, state)
                    message = sim.visitor("say", {"visit": visit,
                                                  "body": "What did you see near the rareanchor shell?"})["message"]
                    choices = {"idle": "Wait and observe.", "move:garden": "Go to Fern Garden.",
                               f"reply:{message}": "Reply to the visitor."}
                    with store.lock:
                        encoded = sim.observation(store.db, store.state(store.db), choices)
                    visible = json.loads(encoded)
                    self.assertLessEqual(len(encoded.encode("utf-8")), 7296)
                    self.assertEqual(set(visible["choices"]), set(choices))
                    self.assertTrue(any(row["id"] == message and row["pending"]
                                        for row in visible["messages"]))
                    self.assertTrue(any(row["source_event"] == direct for row in
                                        visible["cognitive"]["episodic_memory"]))
                    self.assertLessEqual(size(visible["cognitive"]), cognitive.FRAME_BYTES)
                finally:
                    sim.stop()

    @staticmethod
    def oversized_scene(simulation, captured=None):
        original = simulation.observation

        def injected(db, state, choices, *, remember_scene=False):
            visible = json.loads(original(db, state, choices, remember_scene=remember_scene))
            if captured is not None:
                captured["choices"] = set(choices)
                captured["messages"] = list(visible["messages"])
            visible["fixture_authoritative_context"] = "🌲" * 4000
            return Simulation.encode_observation(visible, state["config"])

        return original, injected

    def test_ordinary_scheduler_survives_preparation_overflow_and_recovers(self):
        with TemporaryDirectory() as root:
            store = Store(Path(root) / "ordinary.sqlite3", terrain_seed=0)
            with store.transaction() as db:
                state = store.state(db)
                state["config"].update(paused=True, retries=0, interval=2)
                store.save(db, state)
            provider = MockProvider([{"choice": "awaken", "title": "Alder",
                                      "body": "I am beginning here."}])
            sim = Simulation(store, provider, LocalArchive())
            try:
                sim.admin("step", {})
                until(lambda: sim.snapshot()["identity"] and
                      sim.snapshot()["identity"]["name"] == "Alder")
                visit = sim.visitor("enter", {})["visit"]
                with store.transaction() as db:
                    state = store.state(db)
                    state["visitor"].update(x=255, y=240)
                    store.save(db, state)
                message = sim.visitor("say", {"visit": visit, "body": "Have you seen the lantern?"})["message"]
                with store.lock:
                    before = store.db.execute(
                        "SELECT count(*) FROM events WHERE origin='inhabitant'").fetchone()[0]
                    before_tick = store.state(store.db)["tick"]
                perception = sim.previous_perception
                captured = {}
                original, injected = self.oversized_scene(sim, captured)
                sim.observation = injected
                sim.admin("step", {})
                until(lambda: sim.snapshot()["status"]["phase"] == "error")
                status = sim.snapshot()["status"]
                self.assertTrue(status["worker_alive"])
                self.assertFalse(status["busy"])
                self.assertIn("UTF-8 bytes", status["error"])
                self.assertIn("legal offers", status["error"])
                self.assertIs(sim.previous_perception, perception)
                self.assertEqual(len(provider.calls), 1)
                self.assertIn(f"reply:{message}", captured["choices"])
                self.assertTrue(any(item["id"] == message and item["pending"] for item in
                                    captured["messages"]))
                with store.lock:
                    self.assertEqual(store.state(store.db)["tick"], before_tick)
                    self.assertEqual(store.db.execute(
                        "SELECT count(*) FROM events WHERE origin='inhabitant'").fetchone()[0], before)
                    self.assertEqual(store.db.execute(
                        "SELECT count(*) FROM events WHERE kind='observation_overflow'").fetchone()[0], 1)
                    self.assertEqual(store.db.execute(
                        "SELECT pending FROM messages WHERE id=?", (message,)).fetchone()[0], 1)
                self.assertGreaterEqual(sim.next_due - sim.clock(), 59)
                sim.admin("resume", {})
                until(lambda: sim.repeated_observation_overflows == 2)
                self.assertTrue(sim.paused)
                with store.lock:
                    self.assertTrue(store.state(store.db)["config"]["paused"])
                    self.assertEqual(store.db.execute(
                        "SELECT count(*) FROM events WHERE kind='observation_overflow'").fetchone()[0], 2)
                sim.observation = original
                provider.outputs.append({"choice": f"reply:{message}", "body": "I saw it by the river."})
                sim.admin("step", {})
                until(lambda: len(provider.calls) == 2 and
                      sim.snapshot()["status"]["phase"] == "ready")
                self.assertTrue(sim.snapshot()["status"]["worker_alive"])
                self.assertIsNone(sim.snapshot()["status"]["error"])
                with store.lock:
                    self.assertEqual(store.db.execute(
                        "SELECT count(*) FROM events WHERE origin='inhabitant'").fetchone()[0], before + 1)
                    self.assertEqual(store.db.execute(
                        "SELECT pending FROM messages WHERE id=?", (message,)).fetchone()[0], 0)
            finally:
                sim.stop()

    def test_controlled_overflow_counts_no_decision_and_can_retry(self):
        with TemporaryDirectory() as root:
            store = Store(Path(root) / "controlled.sqlite3", terrain_seed=0)
            with store.transaction() as db:
                state = store.state(db)
                state["config"].update(paused=False, retries=0, interval=2)
                store.save(db, state)
            provider = MockProvider([{"choice": "awaken", "title": "Alder",
                                      "body": "I am beginning here."}])
            sim = Simulation(store, provider, LocalArchive(), clock=VirtualClock(), controlled=True)
            try:
                original, injected = self.oversized_scene(sim)
                sim.observation = injected
                sim.advance_to_ready()
                with self.assertRaises(ObservationBudgetExceeded):
                    sim.controlled_decision()
                self.assertEqual(provider.calls, [])
                self.assertFalse(sim.busy)
                self.assertIsNone(sim.previous_perception)
                with store.lock:
                    self.assertEqual(store.db.execute(
                        "SELECT count(*) FROM events WHERE origin='inhabitant'").fetchone()[0], 0)
                sim.observation = original
                sim.controlled_decision()
                self.assertEqual(len(provider.calls), 1)
                self.assertEqual(sim.snapshot()["identity"]["name"], "Alder")
            finally:
                sim.stop()

    def test_all_and_individual_switches_respect_exact_cognitive_bytes(self):
        with TemporaryDirectory() as root:
            with closing(Store(Path(root) / "frame.sqlite3")) as store:
                with store.transaction() as db:
                    state = store.state(db)
                    state["identity"] = {"id": store.resident_id, "name": "Alder"}
                    choices = {f"category{n}:object": "Inspect the object." for n in range(700)}
                    expected = set(choices)
                    for switches in ({}, {key: True for key in cognitive.SWITCHES},
                                     *({key: True} for key in cognitive.SWITCHES)):
                        state["config"]["cognitive"] = switches
                        frame = cognitive.project(db, state, choices, "South Gate")
                        self.assertLessEqual(size(frame), cognitive.FRAME_BYTES)
                        self.assertEqual(set(choices), expected)
                        for section in ("episodic_memory", "semantic_memory"):
                            self.assertTrue(all("basis" in row for row in frame.get(section, [])))

    def test_observation_trim_keeps_all_offers_pending_turn_and_basis(self):
        choices = {f"inspect:object-{n}": "Inspect this 🌲 object." for n in range(20)}
        observed = observation(choices)
        encoded = Simulation.encode_observation(observed, {"context": 4096, "tokens": 640})
        result = json.loads(encoded)
        self.assertLessEqual(len(encoded.encode("utf-8")), 7296)
        self.assertEqual(set(result["choices"]), set(choices))
        self.assertEqual(result["messages"][0]["body"], "Please discuss the lantern.")
        self.assertEqual(result["messages"][0]["basis"], "communicated")
        self.assertTrue(all("basis" in card for card in
                            result.get("opportunities", {}).get("here", [])))

    def test_irreducible_offer_list_fails_with_explicit_diagnostic(self):
        choices = {f"inspect:{n}-" + "x" * 72: "Inspect." for n in range(300)}
        observed = observation(choices)
        with self.assertRaisesRegex(ObservationBudgetExceeded,
                                    r"above the 7296-byte cap with 300 legal offers and 1 pending messages"):
            Simulation.encode_observation(observed, {"context": 4096, "tokens": 640})
        self.assertEqual(set(observed["choices"]), set(choices))
        self.assertEqual(observed["messages"][0]["body"], "Please discuss the lantern.")

    def test_installed_release_54_offer_fixture_fits_without_losing_actions(self):
        from tools.qualify_046_overflow_hotfix import build, installed_encoder

        frame, config = build()
        frame["activity_summary"]["synthetic_context_note"] = "x" * 1958
        self.assertGreater(size(frame), 7296)
        original = set(frame["choices"])
        packed = Simulation.encode_observation(frame, config)
        self.assertLessEqual(len(packed.encode("utf-8")), 7296)
        self.assertEqual(set(json.loads(packed)["choices"]), original)

        # The same failure mechanism also occurs from actual offered object IDs,
        # without adding a synthetic observation field.
        dense, config = build(raw=True, id_pad=83)
        with self.assertRaisesRegex(ObservationBudgetExceeded,
                                    "Observation is 7297 UTF-8 bytes.*54 legal offers"):
            installed_encoder()(json.loads(json.dumps(dense)), config)
        fixed = Simulation.encode_observation(dense, config)
        self.assertEqual(set(json.loads(fixed)["choices"]), set(dense["choices"]))
        self.assertLessEqual(len(fixed.encode()), 7296)
        _frame, _config, recovery = build(raw=True, id_pad=83, exercise_recovery=True)
        self.assertEqual(recovery["offered_actions_after_recovery"], 54)
        self.assertEqual(recovery["provider_calls_after_recovery"],
                         recovery["prior_provider_calls"] + 1)
        self.assertTrue(recovery["identity_preserved"])
        self.assertEqual(recovery["last_action"], "idle")

    def test_exact_observation_byte_boundary(self):
        base = {"messages": [], "recent_events": [], "recent_outcomes": [],
                "recalled_memory": [], "intentions": [], "current_reading_or_document": None,
                "choices": {"idle": ""}, "retained_context": ""}
        for target in (7295, 7296, 7297):
            frame = json.loads(json.dumps(base))
            frame["retained_context"] = "x" * (target - size(frame))
            self.assertEqual(size(frame), target)
            if target <= 7296:
                self.assertEqual(len(Simulation.encode_observation(frame, {"context": 4096,
                                                                          "tokens": 640}).encode()), target)
            else:
                with self.assertRaisesRegex(ObservationBudgetExceeded,
                                            "Observation is 7297 UTF-8 bytes"):
                    Simulation.encode_observation(frame, {"context": 4096, "tokens": 640})


if __name__ == "__main__":
    unittest.main()
