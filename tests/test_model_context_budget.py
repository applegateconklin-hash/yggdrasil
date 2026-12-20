"""Required project facts survive deterministic full-request pruning."""
import json
import unittest

from yggdrasil.model_context_budget import ContextBudgetExceeded, fit_request
from yggdrasil.inference import InferenceError, Ollama
from unittest.mock import patch


def payload(context=2000):
    observation = {"choices": {"project_open": "Open the current project"},
                   "activity_summary": "optional " * 1000,
                   "messages": [{"body": "pending", "pending": True}],
                   "computer": {"project_continuity": {
                       "active_project": {"id": "project-1", "authored_purpose": "Build a game"},
                       "current_revision_id": "revision-1", "last_edited_file": "main.py",
                       "saved_progress": [{"path": "save.json", "revision_id": "revision-1"}],
                       "recent_execution_results": [{"execution_id": "e1"}, {"execution_id": "e2"}]}}}
    return {"model": "fixture", "messages": [{"role": "system", "content": "instructions"},
            {"role": "user", "content": json.dumps(observation, separators=(",", ":"))}],
            "format": {"type": "object"}, "options": {"num_ctx": context, "num_predict": 100}}


class ModelContextBudgetTests(unittest.TestCase):
    def test_pruning_keeps_pending_turn_action_and_project_continuity(self):
        fitted, receipt = fit_request(payload(), lambda text: len(text), template_reserve=50)
        observation = json.loads(fitted["messages"][1]["content"])
        self.assertLessEqual(receipt["wire_tokens"], receipt["limit"])
        self.assertIn("activity_summary", receipt["removed"])
        self.assertEqual(observation["choices"], {"project_open": "Open the current project"})
        self.assertEqual(observation["messages"][0]["body"], "pending")
        continuity = observation["computer"]["project_continuity"]
        self.assertEqual(continuity["active_project"]["authored_purpose"], "Build a game")
        self.assertEqual(continuity["current_revision_id"], "revision-1")
        self.assertEqual(continuity["saved_progress"][0]["path"], "save.json")

    def test_refuses_when_required_fields_cannot_fit(self):
        with self.assertRaises(ContextBudgetExceeded):
            fit_request(payload(context=350), lambda text: len(text), template_reserve=50)

    def test_requires_a_valid_counter(self):
        with self.assertRaises(ValueError):
            fit_request(payload(), None)
        with self.assertRaises(ValueError):
            fit_request(payload(), lambda text: -1)

    def test_provider_refuses_oversized_request_before_chat(self):
        model = "test:local"
        metadata = {"model_info": {"fixture": True},
                    "modelfile": "FROM C:/fixture/blobs/sha256-" + "a" * 64}
        provider = Ollama(context_counter=lambda text: len(text),
                          context_counter_model_sha256="a" * 64, template_reserve_tokens=50)
        config = {"model": model, "context": 350, "tokens": 100, "timeout": 120}
        observation = payload(context=350)["messages"][1]["content"]
        with patch.object(provider, "request", side_effect=[{"models": [{"name": model}]}, metadata]) as request:
            with self.assertRaisesRegex(InferenceError, "cannot fit"):
                provider.complete("instructions", observation,
                                  {"type": "object"}, config)
        self.assertEqual(request.call_count, 2)

    def test_provider_refuses_failed_tokenizer_before_chat(self):
        model = "test:local"
        metadata = {"model_info": {"fixture": True},
                    "modelfile": "FROM C:/fixture/blobs/sha256-" + "a" * 64}
        def failed_counter(_text):
            raise OSError("tokenizer process exited")
        provider = Ollama(context_counter=failed_counter,
                          context_counter_model_sha256="a" * 64)
        config = {"model": model, "context": 4096, "tokens": 100, "timeout": 120}
        observation = payload()["messages"][1]["content"]
        with patch.object(provider, "request", side_effect=[{"models": [{"name": model}]}, metadata]) as request:
            with self.assertRaisesRegex(InferenceError, "tokenizer is unavailable"):
                provider.complete("instructions", observation, {"type": "object"}, config)
        self.assertEqual(request.call_count, 2)

    def test_provider_refuses_tokenizer_for_other_model_before_chat(self):
        model = "test:local"
        metadata = {"model_info": {"fixture": True},
                    "modelfile": "FROM C:/fixture/blobs/sha256-" + "a" * 64}
        provider = Ollama(context_counter=lambda text: len(text),
                          context_counter_model_sha256="b" * 64)
        config = {"model": model, "context": 4096, "tokens": 100, "timeout": 120}
        observation = payload()["messages"][1]["content"]
        with patch.object(provider, "request", side_effect=[{"models": [{"name": model}]}, metadata]) as request:
            with self.assertRaisesRegex(InferenceError, "does not match"):
                provider.complete("instructions", observation, {"type": "object"}, config)
        self.assertEqual(request.call_count, 2)


if __name__ == "__main__":
    unittest.main()
