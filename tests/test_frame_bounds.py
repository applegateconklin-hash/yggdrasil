"""Exact UTF-8 bounds for derived cognition and authoritative observation."""

import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from yggdrasil import cognitive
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


if __name__ == "__main__":
    unittest.main()
