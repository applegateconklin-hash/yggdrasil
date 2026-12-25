import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
import sqlite3
import json
import time
import shutil
import io

from tools.analyze_sable_order_2x2 import _schema_shape
from tools.qualify_sable_neutral_order import (SCENARIOS, context_without_presentation_order,
                                                create_fresh_source, prepare_matched, scenario_fixture)
from tools.qualify_sable_reading_choices import (bounded_request_timeout, condition_schedule,
                                                  fixture, ordered_schema)
from tools.sable_neutral_bundle_runner import (analyze_paired_outcomes, execute_bundle,
                                               validate_bundle)
from tools.test_lab_worker import LabOllama
from yggdrasil.actions import schema
from yggdrasil.inference import Ollama
from yggdrasil.simulation import neutral_action_order


SNAPSHOT = Path(r"D:\YGGDRASIL\data\qualification\sable-reading-choices\sable-snapshot.sqlite3")


class SableDeadlineTests(unittest.TestCase):
    def test_inference_timeout_stays_before_restoration_margin(self):
        # cutoff=300 and restore margin=125 gives a no-new-request boundary at
        # 175. At 160, a 30 second configured timeout is bounded to 14 seconds.
        self.assertEqual(bounded_request_timeout(30, 300, now=160), 14)

    def test_request_is_refused_when_less_than_one_second_remains(self):
        with self.assertRaisesRegex(TimeoutError, "[Rr]estoration margin"):
            bounded_request_timeout(30, 300, now=174.1)


class NeutralActionOrderTests(unittest.TestCase):
    def test_seeded_order_is_reproducible_and_preserves_every_offer(self):
        choices = {f"action-{index:02d}": f"description-{index}" for index in range(56)}
        ordered = neutral_action_order(choices, seed=7, resident_id="resident-test", tick=120)
        repeat = neutral_action_order(choices, seed=7, resident_id="resident-test", tick=120)
        next_decision = neutral_action_order(choices, seed=7, resident_id="resident-test", tick=121)
        self.assertEqual(list(ordered), list(repeat))
        self.assertNotEqual(list(ordered), list(next_decision))
        self.assertEqual(set(ordered), set(choices))
        self.assertEqual(ordered, {key: choices[key] for key in ordered})

    def test_numeric_tick_representation_does_not_change_presentation_order(self):
        choices = {f"action-{index:02d}": f"description-{index}" for index in range(56)}
        integer_tick = neutral_action_order(choices, seed=7, resident_id="resident-test", tick=42)
        float_tick = neutral_action_order(choices, seed=7, resident_id="resident-test", tick=42.0)
        self.assertEqual(list(integer_tick), list(float_tick))

    def test_default_decoder_schema_keeps_original_first_seen_group_order(self):
        value = schema({"proposal": "Propose a building.", "idle": "Wait."})
        self.assertEqual([group["properties"]["choice"]["enum"] for group in value["anyOf"]],
                         [["proposal"], ["idle"]])

    def test_invalid_candidate_seed_fails_closed(self):
        with self.assertRaises(ValueError):
            neutral_action_order({"reflect": "Reflect."}, seed=True,
                                 resident_id="resident-test", tick=1)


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

    def test_observation_reversal_does_not_reorder_decoder_schema_groups(self):
        _, _, variants = fixture(SNAPSHOT)
        schemas = {name: ordered_schema(cell["observation"]["choices"], cell["enum_order"])
                   for name, cell in variants.items()}
        normal = "observation_normal__decoder_normal"
        observation_reversed = "observation_reversed__decoder_normal"
        decoder_reversed = "observation_normal__decoder_reversed"
        self.assertEqual(schemas[normal], schemas[observation_reversed])
        for name, value in schemas.items():
            self.assertEqual(_schema_shape(value), _schema_shape(schemas[normal]), name)
        normal_groups = schemas[normal]["anyOf"]
        reverse_groups = schemas[decoder_reversed]["anyOf"]
        self.assertEqual(len(normal_groups), len(reverse_groups))
        for left, right in zip(normal_groups, reverse_groups):
            self.assertEqual({k: v for k, v in left.items() if k != "properties"},
                             {k: v for k, v in right.items() if k != "properties"})
            self.assertEqual({k: v for k, v in left["properties"].items() if k != "choice"},
                             {k: v for k, v in right["properties"].items() if k != "choice"})
            self.assertEqual(right["properties"]["choice"]["enum"],
                             list(reversed(left["properties"]["choice"]["enum"])))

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

    def test_neutral_order_candidate_changes_order_only(self):
        baseline_config, baseline_choices, baseline = fixture(SNAPSHOT)
        candidate_config, candidate_choices, candidate = fixture(SNAPSHOT, action_order_seed=17)
        repeat_config, repeat_choices, repeat = fixture(SNAPSHOT, action_order_seed=17)
        base_doc = baseline["observation_normal__decoder_normal"]["observation"]
        candidate_cell = candidate["observation_normal__decoder_normal"]
        repeated_cell = repeat["observation_normal__decoder_normal"]
        candidate_doc = candidate_cell["observation"]
        self.assertEqual(candidate_config, baseline_config)
        self.assertEqual(repeat_config, baseline_config)
        self.assertEqual(set(candidate_choices), set(baseline_choices))
        self.assertEqual(candidate_choices, baseline_choices)
        self.assertNotEqual(list(candidate_doc["choices"]), list(base_doc["choices"]))
        self.assertEqual(candidate_doc["choices"], repeated_cell["observation"]["choices"])
        self.assertEqual({k: v for k, v in candidate_doc.items() if k != "choices"},
                         {k: v for k, v in base_doc.items() if k != "choices"})
        self.assertEqual(candidate_cell["enum_order"], list(baseline_choices))
        self.assertEqual(schema(candidate_choices), schema(baseline_choices))

    def test_workshop_state_is_prepared_on_disposable_copy(self):
        before = __import__("hashlib").sha256(SNAPSHOT.read_bytes()).hexdigest()
        _, choices, variants = fixture(SNAPSHOT, place_override="workshop")
        doc = variants["observation_normal__decoder_normal"]["observation"]
        self.assertEqual(doc["location"], "The Foundry")
        self.assertIn("craft", choices)
        self.assertIn("inspect:workbench", choices)
        self.assertEqual(before, __import__("hashlib").sha256(SNAPSHOT.read_bytes()).hexdigest())

    def test_candidate_reorders_choices_without_changing_opportunity_visibility(self):
        _, _, baseline = fixture(SNAPSHOT, advance_action="intent_start",
                                 advance_data={"title": "Map the woodland paths",
                                               "body": "Survey the north trail."})
        _, _, candidate = fixture(SNAPSHOT, action_order_seed=331,
                                  advance_action="intent_start",
                                  advance_data={"title": "Map the woodland paths",
                                                "body": "Survey the north trail."})
        left = baseline["observation_normal__decoder_normal"]["observation"]
        right = candidate["observation_normal__decoder_normal"]["observation"]
        self.assertEqual(left["choices"], right["choices"])
        self.assertNotEqual(list(left["choices"]), list(right["choices"]))
        self.assertEqual({key: value for key, value in left.items() if key != "choices"},
                         {key: value for key, value in right.items() if key != "choices"})

    def test_unfinished_project_fixture_uses_validated_resident_action(self):
        before = __import__("hashlib").sha256(SNAPSHOT.read_bytes()).hexdigest()
        _, choices, variants = fixture(
            SNAPSHOT, advance_action="intent_start",
            advance_data={"title": "Map the woodland paths", "body": "Survey the north trail."})
        doc = variants["observation_normal__decoder_normal"]["observation"]
        self.assertTrue(any(item.get("title") == "Map the woodland paths"
                            for item in doc.get("intentions", [])))
        self.assertTrue(any(key.startswith("intent_update:") for key in choices))
        self.assertEqual(before, __import__("hashlib").sha256(SNAPSHOT.read_bytes()).hexdigest())

    def test_companion_fixture_has_supported_interaction_choices(self):
        _, choices, variants = fixture(SNAPSHOT, place_override="garden")
        doc = variants["observation_normal__decoder_normal"]["observation"]
        self.assertTrue(doc.get("companion"))
        self.assertTrue(any(key.startswith("meet_companion:") for key in choices))

    def test_fresh_scenario_uses_ordinary_awakening_without_inherited_reading(self):
        original_hash = __import__("hashlib").sha256(SNAPSHOT.read_bytes()).hexdigest()
        with TemporaryDirectory(prefix="sable-fresh-fixture-test-") as temporary:
            fresh = create_fresh_source(SNAPSHOT, Path(temporary) / "fresh.sqlite3")
            _, choices, variants = scenario_fixture(SNAPSHOT, "fresh", source_override=fresh)
            doc = variants["observation_normal__decoder_normal"]["observation"]
            self.assertNotIn("awaken", choices)
            self.assertIsNone(doc.get("current_reading_or_document"))
            self.assertFalse(any(key.startswith(("read_unread:", "next_page:"))
                                 for key in choices))
            self.assertEqual(doc["identity"]["name"], "Alder")
            with closing(sqlite3.connect(fresh)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM reading_progress").fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT count(*) FROM local_passages").fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT count(*) FROM intentions").fetchone()[0], 0)
        self.assertEqual(original_hash, __import__("hashlib").sha256(SNAPSHOT.read_bytes()).hexdigest())

    def test_all_requested_scenarios_preserve_actions_and_candidate_only_reorders(self):
        with TemporaryDirectory(prefix="sable-scenario-fixtures-test-") as temporary:
            fresh = create_fresh_source(SNAPSHOT, Path(temporary) / "fresh.sqlite3")
            for name in SCENARIOS:
                with self.subTest(scenario=name):
                    source = fresh if name == "fresh" else None
                    baseline_config, baseline_choices, baseline = scenario_fixture(
                        SNAPSHOT, name, source_override=source)
                    candidate_config, candidate_choices, candidate = scenario_fixture(
                        SNAPSHOT, name, action_order_seed=515, source_override=source)
                    base_doc = baseline["observation_normal__decoder_normal"]["observation"]
                    candidate_doc = candidate["observation_normal__decoder_normal"]["observation"]
                    self.assertEqual(candidate_choices, baseline_choices)
                    self.assertEqual(candidate["observation_normal__decoder_normal"]["enum_order"],
                                     list(baseline_choices))
                    self.assertEqual(candidate_doc["choices"], base_doc["choices"])
                    self.assertNotEqual(list(candidate_doc["choices"]), list(base_doc["choices"]))
                    self.assertEqual({k: v for k, v in candidate_doc.items() if k != "choices"},
                                     {k: v for k, v in base_doc.items() if k != "choices"})
                    encoded = __import__("json").dumps(candidate_doc, ensure_ascii=False,
                                                       separators=(",", ":")).encode("utf-8")
                    budget = min(12_000, max(4_300,
                                 3 * (candidate_config["context"] - candidate_config["tokens"] - 1024)))
                    self.assertLessEqual(len(encoded), budget)
                    if name == "many_actions":
                        self.assertEqual(len(baseline_choices), 56)
                    if name == "workshop":
                        self.assertEqual(candidate_doc["location"], "The Foundry")
                    if name == "project":
                        self.assertTrue(candidate_doc.get("intentions"))
                    if name == "companion":
                        self.assertTrue(candidate_doc.get("companion"))

    def test_candidate_order_is_opt_in_and_default_fixture_remains_normal(self):
        config, choices, variants = fixture(SNAPSHOT)
        normal = variants["observation_normal__decoder_normal"]
        self.assertEqual(list(normal["observation"]["choices"]), list(choices))
        self.assertEqual(normal["enum_order"], list(choices))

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


@unittest.skipUnless(SNAPSHOT.is_file(), "private event-3842 snapshot is not present")
class SealedNeutralBundleRunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory(prefix="sable-paired-runner-")
        root = Path(cls.temporary.name) / "data" / "qualification"
        cls.bundle = root / "sealed"
        cls.bundle.parent.mkdir(parents=True)
        cls.prepared = prepare_matched(SNAPSHOT, cls.bundle, repeats=8)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    class Guard:
        def __init__(self):
            self.checks = 0

        def check(self):
            self.checks += 1

    class Provider:
        def __init__(self, *, corrupt=False):
            self.calls = 0
            self.last_chat_payload = None
            self.corrupt = corrupt

        def complete(self, system, observation, output_schema, config):
            self.calls += 1
            self.last_chat_payload = {
                "model": config["model"],
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": observation}],
                "stream": False, "think": config["thinking"],
                "format": output_schema, "keep_alive": "2m",
                "options": {"num_ctx": config["context"], "num_predict": config["tokens"],
                            "temperature": config["temperature"], "seed": config["seed"]}}
            if self.corrupt:
                self.last_chat_payload["options"]["temperature"] = 0.7
            first = next(iter(json.loads(observation)["choices"]))
            return {"choice": first}, {"eval_count": 1, "prompt_eval_count": 1}

    def test_bundle_validation_and_exact_96_request_execution(self):
        summary, rows = validate_bundle(self.bundle)
        self.assertEqual(len(rows), 96)
        self.assertEqual(len({(row["scenario"], row["repeat"]) for row in rows}), 48)
        provider, guard = self.Provider(), self.Guard()
        out = Path(self.temporary.name) / "data" / "qualification" / "executed"
        result = execute_bundle(self.bundle, out, provider=provider, guard=guard,
                                cutoff_epoch=time.time() + 60, restore_margin=0)
        self.assertEqual(result["state"], "COMPLETE")
        self.assertEqual(result["accepted"], 96)
        self.assertEqual(result["invalid_responses"], 0)
        self.assertEqual(provider.calls, 96)
        self.assertEqual(guard.checks, 192)
        self.assertEqual(result["actions"]["existing_order"]["accepted"], 48)
        self.assertEqual(result["actions"]["neutral_order"]["accepted"], 48)
        self.assertEqual(result["bundle_sha256"], summary["private_requests_sha256"])
        effects = result["paired_category_effects"]
        self.assertEqual(effects["complete_pairs"], 48)
        self.assertEqual(effects["seed_cluster_count"], 8)
        self.assertEqual(effects["by_state"]["fresh"]["complete_pairs"], 8)

    def test_worker_scoped_output_pause_and_progress_hooks(self):
        import hashlib
        from unittest.mock import patch
        from tools import sable_neutral_bundle_runner as runner
        run_root = Path(self.temporary.name) / "data" / "qualification" / "worker-run"
        run_root.mkdir()
        provider, guard = self.Provider(), self.Guard()
        before, progress = [], []
        summary_raw = (self.bundle / "public-summary.json").read_bytes()
        requests_raw = (self.bundle / "private-matched-requests.jsonl").read_bytes()
        summary = json.loads(summary_raw)
        with patch.multiple(runner,
                            APPROVED_SUMMARY_SHA256=hashlib.sha256(summary_raw).hexdigest(),
                            APPROVED_REQUESTS_SHA256=hashlib.sha256(requests_raw).hexdigest(),
                            APPROVED_SOURCE_SNAPSHOT_SHA256=summary["source_snapshot_sha256"]):
            result = execute_bundle(self.bundle, run_root / "sable-evidence", provider=provider, guard=guard,
                                    cutoff_epoch=time.time() + 60, restore_margin=0,
                                    permitted_output_root=run_root,
                                    before_request=lambda: before.append(True),
                                    on_progress=lambda ordinal, total, row, attempt:
                                        progress.append((ordinal, total, row["condition"], attempt["valid"])),
                                    require_approved=True)
        self.assertEqual(result["state"], "COMPLETE")
        self.assertEqual(len(before), 96)
        self.assertEqual(len(progress), 96)
        self.assertEqual(progress[-1][0:2], (96, 96))
        self.assertTrue((run_root / "sable-evidence" / "private-execution.jsonl").is_file())
        with self.assertRaisesRegex(ValueError, "direct Sable evidence child"):
            execute_bundle(self.bundle, run_root / "elsewhere" / "sable-evidence", provider=self.Provider(),
                           guard=self.Guard(), cutoff_epoch=time.time() + 60, restore_margin=0,
                           permitted_output_root=run_root)

    def test_restoration_margin_refuses_before_any_provider_call_and_seals_partial(self):
        provider, guard = self.Provider(), self.Guard()
        out = Path(self.temporary.name) / "data" / "qualification" / "refused"
        result = execute_bundle(self.bundle, out, provider=provider, guard=guard,
                                cutoff_epoch=time.time() + 1, restore_margin=120)
        self.assertEqual(result["state"], "BLOCKED")
        self.assertEqual(provider.calls, 0)
        self.assertTrue((out / "private-execution.jsonl").is_file())
        self.assertEqual(result["accepted"], 0)

    def test_actual_wire_payload_mismatch_stops_pair_runner(self):
        provider, guard = self.Provider(corrupt=True), self.Guard()
        out = Path(self.temporary.name) / "data" / "qualification" / "mismatch"
        result = execute_bundle(self.bundle, out, provider=provider, guard=guard,
                                cutoff_epoch=time.time() + 60, restore_margin=0)
        self.assertEqual(result["state"], "BLOCKED")
        self.assertEqual(result["inference_errors"], 1)
        self.assertEqual(provider.calls, 1)

    def test_bundle_hash_mismatch_is_rejected_before_provider_use(self):
        corrupted = Path(self.temporary.name) / "data" / "qualification" / "corrupted"
        shutil.copytree(self.bundle, corrupted)
        path = corrupted / "private-matched-requests.jsonl"
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "hash"):
            validate_bundle(corrupted)

    def test_lab_transport_seed_is_opt_in_and_payload_is_captured(self):
        from unittest.mock import patch
        config = {"device": "gpu", "model": "qwen3.8:27b", "context": 4096,
                  "tokens": 640, "temperature": 0.65, "thinking": False}
        payload = {"model": config["model"], "stream": False,
                   "options": {"num_ctx": 4096, "num_predict": 640,
                               "temperature": 0.65, "seed": 17}}
        ordinary = LabOllama(11434, config, io.StringIO())
        with self.assertRaisesRegex(RuntimeError, "saved model profile"):
            ordinary.request("/api/chat", payload)
        seeded = LabOllama(11434, config, io.StringIO(), allow_seeded_requests=True)
        with patch("yggdrasil.inference.Ollama.request", return_value={"done": True}):
            seeded.request("/api/chat", payload)
        self.assertEqual(seeded.last_chat_payload["options"], payload["options"])
        self.assertFalse(seeded.last_chat_payload["think"])

    def test_effect_estimator_clusters_reused_seed_across_states(self):
        outcomes = []
        for repeat in range(8):
            for scenario in ("fresh", "reading", "workshop", "project", "companion", "many_actions"):
                outcomes.extend((
                    {"scenario": scenario, "repeat": repeat, "condition": "existing_order",
                     "outcome": "selected", "category": "read_unread"},
                    {"scenario": scenario, "repeat": repeat, "condition": "neutral_order",
                     "outcome": "selected", "category": "movement"}))
        effects = analyze_paired_outcomes(outcomes, "a" * 64)
        self.assertEqual(effects["complete_pairs"], 48)
        self.assertEqual(effects["seed_cluster_count"], 8)
        self.assertEqual(effects["overall"]["movement"]["risk_difference_percentage_points"], 100.0)
        self.assertEqual(effects["overall"]["read_unread"]["risk_difference_percentage_points"], -100.0)
        self.assertEqual(effects["by_state"]["project"]["categories"]["movement"]["paired_seeds"], 8)


if __name__ == "__main__":
    unittest.main()
