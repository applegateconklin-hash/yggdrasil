import unittest
from pathlib import Path

from tools.qualify_sable_reading_choices import condition_schedule, fixture, ordered_schema
from yggdrasil.actions import schema
from yggdrasil.inference import Ollama


SNAPSHOT = Path(r"D:\YGGDRASIL\data\qualification\sable-reading-choices\sable-snapshot.sqlite3")


@unittest.skipUnless(SNAPSHOT.is_file(), "private event-3842 snapshot is not present")
class SableOrderFixtureTests(unittest.TestCase):
    def test_condition_order_is_interleaved_and_balanced_per_seed(self):
        ordered = [(name, {}) for name in (
            "observation_normal__decoder_normal",
            "observation_reversed__decoder_normal",
            "observation_normal__decoder_reversed",
            "observation_reversed__decoder_reversed")]
        for offset in range(4):
            positions = {name: [] for name, _ in ordered}
            for seed_index in range(8):
                block = condition_schedule(ordered, seed_index, offset)
                for position, (name, _) in enumerate(block):
                    positions[name].append(position)
            for values in positions.values():
                self.assertEqual([values.count(position) for position in range(4)], [2, 2, 2, 2])

    def test_two_by_two_keeps_actions_words_and_context_identical(self):
        config, choices, variants = fixture(SNAPSHOT)
        self.assertEqual(len(choices), 56)
        self.assertEqual(len(variants), 4)
        baseline = variants["observation_normal__decoder_normal"]["observation"]
        base_words = baseline["choices"]
        base_context = {k: v for k, v in baseline.items() if k != "choices"}
        for cell in variants.values():
            self.assertEqual(set(cell["observation"]["choices"]), set(choices))
            self.assertEqual(cell["observation"]["choices"], base_words)
            self.assertEqual({k: v for k, v in cell["observation"].items() if k != "choices"}, base_context)
            self.assertEqual(set(cell["enum_order"]), set(choices))

    def test_factors_change_only_their_declared_order_surface(self):
        _, choices, variants = fixture(SNAPSHOT)
        normal = variants["observation_normal__decoder_normal"]
        rev_obs = variants["observation_reversed__decoder_normal"]
        rev_enum = variants["observation_normal__decoder_reversed"]
        both = variants["observation_reversed__decoder_reversed"]
        self.assertEqual(list(normal["observation"]["choices"]), list(normal["enum_order"]))
        self.assertEqual(list(rev_obs["observation"]["choices"]), list(reversed(normal["enum_order"])))
        self.assertEqual(rev_enum["observation"]["choices"], normal["observation"]["choices"])
        self.assertEqual(rev_enum["enum_order"], list(reversed(normal["enum_order"])))
        self.assertEqual(list(both["observation"]["choices"]), list(reversed(normal["enum_order"])))
        self.assertEqual(both["enum_order"], list(reversed(normal["enum_order"])))
        for cell in variants.values():
            encoded = ordered_schema(cell["observation"]["choices"], cell["enum_order"])
            position = {choice: index for index, choice in enumerate(cell["enum_order"])}
            for group in encoded["anyOf"]:
                serialized = group["properties"]["choice"]["enum"]
                self.assertEqual(serialized, sorted(serialized, key=position.__getitem__))

    def test_second_disposable_state_uses_a_legal_next_page_action(self):
        _, source_choices, source = fixture(SNAPSHOT)
        next_page = "next_page:library-001-pg-20763"
        self.assertIn(next_page, source_choices)
        _, derived_choices, derived = fixture(SNAPSHOT, next_page)
        self.assertEqual(set(derived_choices), set(source_choices))
        base_doc = source["observation_normal__decoder_normal"]["observation"]
        derived_doc = derived["observation_normal__decoder_normal"]["observation"]
        self.assertEqual(derived_doc["current_reading_or_document"]["page"],
                         base_doc["current_reading_or_document"]["page"] + 1)
        self.assertEqual(derived_doc["recent_outcomes"][0]["action"], next_page)
        self.assertEqual(derived_doc["recent_outcomes"][0]["new_passage"], True)

    def test_paired_seed_reaches_actual_ollama_chat_options(self):
        class CapturingOllama(Ollama):
            def __init__(self):
                super().__init__()
                self.chat_payload = None

            def request(self, path, payload=None, timeout=3, inference=False):
                if path == "/api/tags":
                    return {"models": [{"name": "qwen3.8:27b"}]}
                if path == "/api/show":
                    return {"model_info": {"fixture": True},
                            "modelfile": "FROM /models/blobs/sha256-" + "a" * 64,
                            "thinking": {"values": [False]}}
                if path == "/api/chat":
                    self.chat_payload = payload
                    return {"done": True, "message": {"content": '{"choice":"idle"}'}}
                raise AssertionError(path)

        provider = CapturingOllama()
        provider.complete("system", "observation", {"type": "object"},
                          {"model": "qwen3.8:27b", "context": 4096, "tokens": 640,
                           "timeout": 30, "thinking": False, "seed": 7})
        self.assertIsNotNone(provider.chat_payload)
        self.assertEqual(provider.chat_payload["options"]["seed"], 7)


if __name__ == "__main__":
    unittest.main()
