"""Offline, bounded client for the pinned local GGUF tokenizer probe."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import queue
import subprocess
import threading


class TokenizerUnavailable(RuntimeError):
    pass


class TokenizerProcess:
    def __init__(self, executable: Path, vocabulary: Path, vocabulary_sha256: str,
                 *, timeout_seconds: float = 10):
        if timeout_seconds <= 0:
            raise ValueError("Tokenizer timeout must be positive")
        self.timeout_seconds = timeout_seconds
        self._lock = threading.Lock()
        self._messages: queue.Queue[str | None] = queue.Queue()
        vocabulary = Path(vocabulary).resolve(strict=True)
        with vocabulary.open("rb") as source:
            actual = hashlib.file_digest(source, "sha256").hexdigest()
        if actual != vocabulary_sha256:
            raise TokenizerUnavailable("Tokenizer vocabulary digest does not match")
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        self.process = subprocess.Popen(
            [str(Path(executable).resolve(strict=True)), "--serve", str(vocabulary)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", bufsize=1, creationflags=flags)
        self._reader = threading.Thread(target=self._read_lines, daemon=True)
        self._reader.start()
        try:
            ready = self._next()
            if ready.get("ready") is not True or not isinstance(ready.get("tokenizer_backend"), str):
                raise TokenizerUnavailable("Tokenizer did not confirm readiness")
            self.backend = ready["tokenizer_backend"]
        except BaseException:
            self.close()
            raise

    def _read_lines(self):
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self._messages.put(line)
        self._messages.put(None)

    def _next(self):
        try:
            line = self._messages.get(timeout=self.timeout_seconds)
        except queue.Empty as exc:
            raise TokenizerUnavailable("Tokenizer response timed out") from exc
        if line is None:
            raise TokenizerUnavailable("Tokenizer process exited")
        try:
            result = json.loads(line)
        except ValueError as exc:
            raise TokenizerUnavailable("Tokenizer returned malformed JSON") from exc
        if not isinstance(result, dict):
            raise TokenizerUnavailable("Tokenizer returned a non-object response")
        return result

    def _request(self, payload: dict) -> dict:
        if self.process is None or self.process.poll() is not None or self.process.stdin is None:
            raise TokenizerUnavailable("Tokenizer process is unavailable")
        try:
            self.process.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self.process.stdin.flush()
        except OSError as exc:
            self._abort()
            raise TokenizerUnavailable("Tokenizer request failed") from exc
        try:
            result = self._next()
        except TokenizerUnavailable:
            self._abort()
            raise
        return result

    def __call__(self, text: str) -> int:
        if not isinstance(text, str) or len(text.encode("utf-8")) > 4 * 1024 * 1024:
            raise ValueError("Tokenizer input exceeds 4 MiB")
        with self._lock:
            result = self._request({"text": text})
            count = result.get("token_count")
            if type(count) is not int or count < 0:
                self._abort()
                raise TokenizerUnavailable("Tokenizer returned an invalid count")
            return count

    def _abort(self):
        if self.process is not None and self.process.poll() is None:
            try:
                self.process.terminate()
            except OSError:
                pass
        self.close()

    def close(self):
        process = getattr(self, "process", None)
        if process is None:
            return
        if process.stdin is not None:
            try:
                process.stdin.close()
            except OSError:
                pass
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)
        self.process = None

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()
