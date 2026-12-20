"""Explicit lifecycle for the selected-model tokenizer and Ollama request budget."""
from __future__ import annotations

import json
from pathlib import Path

from tools.ginnungagap.tokenizer_process import TokenizerProcess
from yggdrasil.inference import Ollama


class BudgetedOllama:
    """An opt-in Ollama provider whose complete() path always budgets its request.

    The caller supplies model-bound, project-local tokenizer assets. This helper
    is intentionally not selected by application service constructors: packaging
    and activation remain an explicit integration decision.
    """

    def __init__(self, provider: Ollama, tokenizer: TokenizerProcess, *, owns_tokenizer: bool):
        self.provider = provider
        self.tokenizer = tokenizer
        self._owns_tokenizer = owns_tokenizer

    @classmethod
    def from_counter(cls, counter, *, port: int, model_layer_sha256: str,
                     cpu_threads: int | None = None,
                     template_reserve_tokens: int = 128) -> "BudgetedOllama":
        """Bind an already-running verified counter to the real request path."""
        provider = Ollama(
            port, cpu_threads=cpu_threads, context_counter=counter,
            context_counter_model_sha256=model_layer_sha256,
            template_reserve_tokens=template_reserve_tokens)
        return cls(provider, counter, owns_tokenizer=False)

    @classmethod
    def from_assets(cls, *, port: int, model_layer_sha256: str,
                    tokenizer_executable: Path, vocabulary: Path,
                    vocabulary_sha256: str, cpu_threads: int | None = None,
                    template_reserve_tokens: int = 128) -> "BudgetedOllama":
        with Path(vocabulary).open("r", encoding="utf-8") as source:
            vocabulary_model_sha256 = json.load(source).get("model_layer_sha256")
        if vocabulary_model_sha256 != model_layer_sha256:
            raise ValueError("Tokenizer vocabulary belongs to a different model layer")
        tokenizer = TokenizerProcess(tokenizer_executable, vocabulary, vocabulary_sha256)
        try:
            provider = Ollama(
                port, cpu_threads=cpu_threads, context_counter=tokenizer,
                context_counter_model_sha256=model_layer_sha256,
                template_reserve_tokens=template_reserve_tokens)
        except BaseException:
            tokenizer.close()
            raise
        return cls(provider, tokenizer, owns_tokenizer=True)

    def __getattr__(self, name):
        return getattr(self.provider, name)

    def close(self):
        if self._owns_tokenizer:
            self.tokenizer.close()

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()
