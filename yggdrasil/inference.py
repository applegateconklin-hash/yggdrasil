"""One bounded local Ollama chat request at a time. No external inference routes."""

import http.client
import json
import re
import socket
import threading
import time
from typing import Protocol

MODEL_NAME = re.compile(r"(?:[\w][\w.-]{0,63}/)?[\w][\w.-]{0,120}:[\w.-]{1,48}", re.ASCII)
LOCAL_WEIGHTS = re.compile(r"^FROM\s+.*[/\\]blobs[/\\]sha256-([0-9a-f]{64})\b", re.IGNORECASE)


class InferenceError(RuntimeError):
    pass


class MalformedOutput(ValueError):
    pass


def permitted_model(name):
    return bool(isinstance(name, str) and MODEL_NAME.fullmatch(name) and ".." not in name
                and "cloud" not in name.casefold())


def has_local_weights(metadata):
    if (not isinstance(metadata, dict) or not metadata.get("model_info")
            or metadata.get("remote_model") or metadata.get("remote_host")):
        return False
    manifest = metadata.get("modelfile")
    if not isinstance(manifest, str):
        return False
    lines = [line.strip() for line in manifest.splitlines()]
    return (any(LOCAL_WEIGHTS.match(line) for line in lines)
            and not any(line.upper().startswith(("REMOTE ", "REMOTE_MODEL ", "REMOTE_HOST ")) for line in lines))


def local_weight_digest(metadata):
    modelfile = metadata.get("modelfile") if isinstance(metadata, dict) else None
    if not isinstance(modelfile, str):
        return None
    digests = {match.group(1).lower() for line in modelfile.splitlines()
               if (match := LOCAL_WEIGHTS.match(line.strip()))}
    return next(iter(digests)) if len(digests) == 1 else None


def decode(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise MalformedOutput("Duplicate output field.")
            result[key] = value
        return result

    if not isinstance(raw, str) or len(raw) > 12000:
        raise MalformedOutput("Model answer is missing or oversized.")
    try:
        value = json.loads(raw, object_pairs_hook=unique)
    except (ValueError, RecursionError) as exc:
        raise MalformedOutput("Model answer is not a valid JSON object.") from exc
    if not isinstance(value, dict):
        raise MalformedOutput("Model answer must be a JSON object.")
    return value


class Provider(Protocol):
    def complete(self, system, observation, schema, config) -> tuple[dict, dict]: ...
    def status(self) -> dict: ...
    def cancel(self) -> None: ...


class Ollama:
    def __init__(self, port=11434, *, cpu_threads=None, context_counter=None,
                 context_counter_model_sha256=None,
                 template_reserve_tokens=128):
        if cpu_threads is not None and (type(cpu_threads) is not int or not 1 <= cpu_threads <= 64):
            raise ValueError("Choose between 1 and 64 CPU inference threads.")
        self.port = port
        self.cpu_threads = cpu_threads
        if context_counter is not None and (not isinstance(context_counter_model_sha256, str)
                                            or not re.fullmatch(r"[0-9a-f]{64}",
                                                                context_counter_model_sha256)):
            raise ValueError("A token counter requires its exact lowercase model-layer SHA-256")
        self.context_counter = context_counter
        self.context_counter_model_sha256 = context_counter_model_sha256
        self.template_reserve_tokens = template_reserve_tokens
        self.lock = threading.Lock()
        self.generating = False
        self.generation_socket = None
        self.stopped = False
        self.checked = 0.0
        self.inventory = {}

    def request(self, path, payload=None, timeout=3, inference=False):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=min(timeout, 3) if inference else timeout)
        if inference:
            with self.lock:
                if self.stopped or self.generating:
                    raise InferenceError("Local generation is occupied or stopping.")
                self.generating = True
        try:
            if inference:
                connection.connect()
                with self.lock:
                    if self.stopped:
                        raise InferenceError("Local generation is stopping.")
                    # HTTPConnection releases its socket reference on Connection: close, even
                    # though the response body can still be waiting on that socket.
                    self.generation_socket = connection.sock
                    self.generation_socket.settimeout(timeout)
            connection.request("POST" if payload is not None else "GET", path,
                               json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None,
                               {"Content-Type": "application/json"})
            with connection.getresponse() as response:
                if response.status != 200:
                    raise InferenceError(f"Ollama {path} returned HTTP {response.status}.")
                raw = response.read(1_048_577)
                if len(raw) > 1_048_576:
                    raise InferenceError("Ollama response exceeded the application limit.")
            return json.loads(raw)
        except (OSError, ValueError, http.client.HTTPException) as exc:
            raise InferenceError(f"Ollama {path} failed ({type(exc).__name__}).") from exc
        finally:
            connection.close()
            if inference:
                with self.lock:
                    self.generation_socket = None
                    self.generating = False

    def status(self, refresh=False):
        with self.lock:
            if not refresh and time.monotonic() - self.checked < 12 and self.inventory:
                return self.inventory.copy()
        try:
            tags = self.request("/api/tags")["models"]
            models = sorted(item["name"] for item in tags if permitted_model(item.get("name"))
                            and not item.get("remote_model") and not item.get("remote_host"))
            result = {"reachable": True, "models": models}
        except (InferenceError, KeyError, TypeError) as exc:
            result = {"reachable": False, "models": [], "error": str(exc)}
        with self.lock:
            self.inventory = result
            self.checked = time.monotonic()
        return result.copy()

    def complete(self, system, observation, schema, config):
        model = config["model"]
        status = self.status()
        if not status["reachable"]:
            raise InferenceError(status.get("error", "Local Ollama is unavailable."))
        if model not in status["models"]:
            raise InferenceError(f"Model {model} is absent from the local inventory.")
        # Ollama can list a locally tagged proxy for a remote model. Check its manifest
        # directly before sending any world or conversation data.
        metadata = self.request("/api/show", {"model": model})
        if not has_local_weights(metadata):
            raise InferenceError("Selected model does not expose a local weight manifest.")
        if (self.context_counter is not None and
                local_weight_digest(metadata) != self.context_counter_model_sha256):
            raise InferenceError("Model tokenizer does not match the selected local weights.")
        options = (metadata.get("thinking") or {}).get("values", [])
        if "thinking" in config:
            think = config["thinking"]
        else:
            # Preserve the established legacy model profile for worlds created before
            # owner-selectable startup profiles (for example, Qwen's offered low mode).
            think = "low" if "low" in options and False not in options else False
        if think is not False and think not in options:
            raise InferenceError(f"Selected thinking mode {think!r} is unavailable for {model}.")
        generation_options = {"num_ctx": config["context"], "num_predict": config["tokens"],
                              "temperature": config.get("temperature", 0.65)}
        if self.cpu_threads is not None:
            generation_options.update(num_gpu=0, num_thread=self.cpu_threads)
        payload = {
            "model": model, "messages": [{"role": "system", "content": system},
                                          {"role": "user", "content": observation}],
            "stream": False, "think": think, "format": schema, "keep_alive": "15s" if config.get("quiet") else "2m",
            "options": generation_options,
        }
        if self.context_counter is not None:
            from .model_context_budget import ContextBudgetExceeded, fit_request
            try:
                payload, _ = fit_request(payload, self.context_counter,
                                         template_reserve=self.template_reserve_tokens)
            except (ContextBudgetExceeded, ValueError) as exc:
                raise InferenceError(f"Model request cannot fit its context: {exc}") from exc
            except Exception as exc:
                raise InferenceError("Model tokenizer is unavailable; chat request was not sent.") from exc
        result = self.request("/api/chat", payload, timeout=config["timeout"], inference=True)
        if not isinstance(result, dict) or not result.get("done"):
            raise MalformedOutput("Ollama returned an incomplete chat response.")
        message = result.get("message", {})
        content = message.get("content") if isinstance(message, dict) else None
        metrics = {key: result[key] for key in ("total_duration", "eval_count", "eval_duration", "prompt_eval_count")
                   if type(result.get(key)) is int}
        return decode(content), metrics

    def cancel(self):
        with self.lock:
            self.stopped = True
            if self.generation_socket is not None:
                try:
                    self.generation_socket.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
