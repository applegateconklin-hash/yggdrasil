import json
import tempfile
import unittest
from pathlib import Path

from tools.analyze_sable_order_2x2 import CELLS, analyze
from tools.qualify_sable_reading_choices import condition_schedule


class SableOrderAnalysisTests(unittest.TestCase):
    def _write_run(self, root, *, bad_seed=False):
        root.mkdir()
        base = ["read_unread:book", "next_page:book", "idle"]
        summary = {"trials_executed": True, "snapshot_sha256": "a" * 64,
                   "state_variant": "source", "conditions": {
                       CELLS[0]: {"observation_order": base}},
                   "order_offset": 0,
                   "seed_block_order": [{"seed": seed,
                                         "conditions": [name for name, _ in condition_schedule(
                                             [(name, None) for name in CELLS], seed - 1, 0)]}
                                         for seed in (1, 2)]}
        (root / "public-summary.json").write_text(json.dumps(summary), encoding="utf-8")
        rows = []
        outcomes = {
            1: {CELLS[0]: "idle", CELLS[1]: "read_unread:book", CELLS[2]: "idle", CELLS[3]: "read_unread:book"},
            2: {CELLS[0]: "next_page:book", CELLS[1]: "next_page:book", CELLS[2]: "idle", CELLS[3]: "idle"},
        }
        for seed in (1, 2):
            for condition, _ in condition_schedule([(name, None) for name in CELLS], seed - 1, 0):
                reverse_observation = condition.startswith("observation_reversed")
                reverse_decoder = condition.endswith("decoder_reversed")
                observation_order = list(reversed(base)) if reverse_observation else base
                enum_order = list(reversed(base)) if reverse_decoder else base
                observation = json.dumps({"choices": dict.fromkeys(observation_order, "available")}, separators=(",", ":"))
                schema = {"anyOf": [{"type": "object", "properties": {"choice": {"enum": enum_order}}}]}
                request = {"model": "qwen3.8:27b", "observation": observation,
                           "output_schema": schema,
                           "options": {"num_ctx": 4096, "num_predict": 640,
                                       "temperature": 0.65, "seed": seed},
                           "observation_order": observation_order,
                           "decoder_enum_order": enum_order}
                payload = {"model": "qwen3.8:27b", "messages": [{"role": "system", "content": "sys"},
                                                                      {"role": "user", "content": observation}],
                           "format": schema, "think": False,
                           "options": {"num_ctx": 4096, "num_predict": 640,
                                       "temperature": 0.65, "seed": seed}}
                if bad_seed and seed == 1 and condition == CELLS[0]:
                    payload["options"]["seed"] = 999
                rows.append({"condition": condition, "request": request,
                             "attempts": [{"system": "sys", "valid": True,
                                           "response": {"choice": outcomes[seed][condition]},
                                           "actual_chat_payload": payload}]})
        (root / "private-requests.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows), encoding="utf-8")

    def test_paired_factor_effects_include_seed_matched_uncertainty(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "run"
            self._write_run(root)
            result = analyze([root])
            self.assertEqual(result["saved_state_runs"][0]["matched_seeds"], 2)
            self.assertEqual(result["effects"]["total_reading"]["observation_order"]["paired_blocks"], 2)
            self.assertIsNotNone(result["effects"]["total_reading"]["observation_order"]["bootstrap_95_percent_interval"])

    def test_actual_payload_seed_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "run"
            self._write_run(root, bad_seed=True)
            with self.assertRaisesRegex(ValueError, "Actual Ollama request"):
                analyze([root])

    def test_uncertainty_clusters_reused_seeds_across_related_states(self):
        with tempfile.TemporaryDirectory() as temporary:
            first = Path(temporary) / "state-a"
            second = Path(temporary) / "state-b"
            self._write_run(first)
            self._write_run(second)
            result = analyze([first, second])
            effect = result["effects"]["total_reading"]["observation_order"]
            self.assertEqual(effect["paired_blocks"], 2)
            self.assertEqual(effect["unit"], "paired seed cluster averaged across saved states")


if __name__ == "__main__":
    unittest.main()
