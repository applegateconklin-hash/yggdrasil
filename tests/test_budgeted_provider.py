from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from tools.ginnungagap.budgeted_provider import BudgetedOllama


class BudgetedProviderTests(unittest.TestCase):
    def test_assets_bind_exact_counter_and_close_worker(self):
        counter = Mock()
        provider = Mock()
        with tempfile.TemporaryDirectory() as temporary:
            vocabulary = Path(temporary) / "vocab.json"
            vocabulary.write_text(json.dumps({"model_layer_sha256": "a" * 64}), encoding="utf-8")
            with patch("tools.ginnungagap.budgeted_provider.TokenizerProcess",
                       return_value=counter) as tokenizer_factory, \
                 patch("tools.ginnungagap.budgeted_provider.Ollama",
                       return_value=provider) as provider_factory:
                bound = BudgetedOllama.from_assets(
                    port=1234, model_layer_sha256="a" * 64,
                    tokenizer_executable=Path("probe.exe"), vocabulary=vocabulary,
                    vocabulary_sha256="b" * 64, cpu_threads=2, template_reserve_tokens=96)

        tokenizer_factory.assert_called_once_with(Path("probe.exe"), vocabulary, "b" * 64)
        provider_factory.assert_called_once_with(
            1234, cpu_threads=2, context_counter=counter,
            context_counter_model_sha256="a" * 64, template_reserve_tokens=96)
        bound.complete("system", "{}", {}, {"model": "synthetic"})
        provider.complete.assert_called_once_with("system", "{}", {}, {"model": "synthetic"})
        bound.close()
        counter.close.assert_called_once_with()

    def test_assets_reject_vocabulary_for_another_model_before_start(self):
        with tempfile.TemporaryDirectory() as temporary:
            vocabulary = Path(temporary) / "vocab.json"
            vocabulary.write_text(json.dumps({"model_layer_sha256": "b" * 64}), encoding="utf-8")
            with patch("tools.ginnungagap.budgeted_provider.TokenizerProcess") as tokenizer_factory:
                with self.assertRaisesRegex(ValueError, "different model layer"):
                    BudgetedOllama.from_assets(
                        port=1234, model_layer_sha256="a" * 64,
                        tokenizer_executable=Path("probe.exe"), vocabulary=vocabulary,
                        vocabulary_sha256="c" * 64)
            tokenizer_factory.assert_not_called()

    def test_counter_closes_if_provider_construction_fails(self):
        counter = Mock()
        with tempfile.TemporaryDirectory() as temporary:
            vocabulary = Path(temporary) / "vocab.json"
            vocabulary.write_text(json.dumps({"model_layer_sha256": "a" * 64}), encoding="utf-8")
            with patch("tools.ginnungagap.budgeted_provider.TokenizerProcess",
                       return_value=counter), \
                 patch("tools.ginnungagap.budgeted_provider.Ollama",
                       side_effect=ValueError("bad config")):
                with self.assertRaisesRegex(ValueError, "bad config"):
                    BudgetedOllama.from_assets(
                        port=1234, model_layer_sha256="a" * 64,
                        tokenizer_executable=Path("probe.exe"), vocabulary=vocabulary,
                        vocabulary_sha256="b" * 64)
        counter.close.assert_called_once_with()

    def test_borrowed_counter_remains_owned_by_caller(self):
        counter = Mock()
        with patch("tools.ginnungagap.budgeted_provider.Ollama") as provider_factory:
            bound = BudgetedOllama.from_counter(
                counter, port=1234, model_layer_sha256="a" * 64)
        provider_factory.assert_called_once_with(
            1234, cpu_threads=None, context_counter=counter,
            context_counter_model_sha256="a" * 64, template_reserve_tokens=128)
        bound.close()
        counter.close.assert_not_called()


if __name__ == "__main__":
    unittest.main()
