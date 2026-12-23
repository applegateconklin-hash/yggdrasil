"""Wire controls keep the same ordinary choices while isolating mechanisms."""

import json
import unittest

from tools.qualify_048_live import CONFOUND_ARMS, control_frame, control_result
from yggdrasil.actions import schema
from yggdrasil.simulation import SYSTEM, PROSPECTIVE_GUIDANCE, ASSOCIATIVE_GUIDANCE


class ConfoundWireTests(unittest.TestCase):
    def test_eight_controls_preserve_offered_choices_and_isolate_changes(self):
        choices = {"idle": "Wait", "reflect": "Reflect", "intent_start": "Begin intention",
                   "intent_update:1": "Update intention", "read_unread:1": "Read"}
        observation = json.dumps({"messages": [], "recent_events": [], "recent_outcomes": [],
                                  "recalled_memory": [], "intentions": [], "choices": choices,
                                  "fixture_context": "x" * 3000})
        ordinary = schema(choices)
        config = {"context": 4096, "tokens": 640}
        frames = {arm: control_frame(arm, 0, SYSTEM, observation, ordinary, config)
                  for arm in CONFOUND_ARMS}
        for system, frame, form in frames.values():
            self.assertEqual(set(json.loads(frame)["choices"]), set(choices))
            self.assertEqual(set().union(*(set(part["properties"]["choice"]["enum"])
                                           for part in form["anyOf"])), set(choices))
        self.assertEqual(frames["B_candidate_disabled"], (SYSTEM, observation, ordinary))
        self.assertEqual(frames["C_instructions_only"][0],
                         SYSTEM + PROSPECTIVE_GUIDANCE + ASSOCIATIVE_GUIDANCE)
        self.assertEqual(frames["C_instructions_only"][1:], (observation, ordinary))
        self.assertEqual(frames["D_schema_only"][0:2], (SYSTEM, observation))
        self.assertNotEqual(frames["D_schema_only"][2], ordinary)
        self.assertEqual(frames["E_context_allocation_only"][0], SYSTEM)
        self.assertEqual(frames["E_context_allocation_only"][2], ordinary)
        self.assertLess(len(frames["E_context_allocation_only"][1]), len(observation))
        self.assertNotIn("prospective_memory", frames["E_context_allocation_only"][1])
        self.assertNotIn("associative_memory", frames["E_context_allocation_only"][1])
        legacy = frames["A_installed_compatible"][2]
        start = next(part for part in legacy["anyOf"] if "intent_start" in part["properties"]["choice"]["enum"])
        self.assertNotIn("trigger", start["properties"])

    def test_odd_seed_counterbalances_form_order_without_changing_content(self):
        observation = json.dumps({"choices": {"idle": "Wait", "reflect": "Reflect"}})
        form = schema(json.loads(observation)["choices"], True, True, set(), set())
        even = control_frame("H_combined", 0, SYSTEM, observation, form, {"context": 4096})[2]
        odd = control_frame("H_combined", 1, SYSTEM, observation, form, {"context": 4096})[2]
        self.assertEqual(odd["anyOf"], list(reversed(even["anyOf"])))

    def test_schema_only_keeps_ordinary_action_and_raw_proposal(self):
        raw = {"choice": "idle", "prospective": {"operation": "create", "wording": "Later"},
               "association": {"operation": "create", "wording": "A note"}}
        self.assertEqual(control_result("D_schema_only", raw), {"choice": "idle"})
        self.assertEqual(set(raw), {"choice", "prospective", "association"})
        self.assertIs(control_result("H_combined", raw), raw)


if __name__ == "__main__":
    unittest.main()
