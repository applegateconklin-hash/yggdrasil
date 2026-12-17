"""Read-only production profile and fail-closed guards for a later GPU window."""

import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from time import monotonic, sleep

from tools.local_api import local_request
from tools.preserve import connect_readonly
from tools.release_switch import inspect_pair
from yggdrasil.desktop import windows_desktop
from yggdrasil.inference import Ollama


FIELDS = ("model", "interval", "timeout", "retries", "context", "tokens", "quiet")


def now():
    return datetime.now(timezone.utc)


def tag_digest(provider, model):
    response = provider.request("/api/tags", timeout=3)
    entry = next((row for row in response["models"] if row.get("model", row.get("name")) == model), None)
    if not entry or not isinstance(entry.get("digest"), str) or not entry["digest"]:
        raise RuntimeError("The installed local model tag could not be identified.")
    return entry["digest"]


def exact_options(configuration):
    return {field: configuration.get(field, False) if field == "quiet" else configuration[field] for field in FIELDS}


def capture_profile(shortcut):
    active = inspect_pair(shortcut)
    origin = f"http://127.0.0.1:{active['port']}"
    readiness = local_request(origin, "/api/ready")
    if not readiness["ready"] or readiness["world_id"] != active["world_id"]:
        raise RuntimeError("The current backend and installed Windows shortcut do not identify the same world.")
    with closing(connect_readonly(active["world"])) as db:
        configuration = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])["config"]
    options = exact_options(configuration)
    provider = Ollama(active["ollama_port"])
    resident = next((row for row in provider.request("/api/ps", timeout=3)["models"]
                     if row.get("model", row.get("name")) == options["model"]), None)
    if (not resident or not resident["size"] or resident["size_vram"] != resident["size"]
            or resident["context_length"] != options["context"]):
        raise RuntimeError("Take the GPU profile while the production model and context are fully resident.")
    return {"captured_utc": now().isoformat(), "world": active["world_id"],
            "port": active["port"], "ollama_port": active["ollama_port"], "runtime_fingerprint": active["runtime"],
            "options": options, "tag_digest": tag_digest(provider, options["model"]),
            "ollama_version": provider.request("/api/version", timeout=3)["version"],
            "gpu_reference": {field: resident[field] for field in ("size", "size_vram", "context_length")}}


class GPUWindow:
    def __init__(self, profile_path, window_path, measured_seconds):
        raw = Path(profile_path).read_bytes()
        self.profile = json.loads(raw)
        trial_options = self.profile.get("trial_options", self.profile["options"])
        if trial_options["model"] != self.profile["options"]["model"]:
            raise RuntimeError("The guarded and trial worlds must use the same installed model.")
        trial_reference = self.profile.get("trial_gpu_reference", self.profile["gpu_reference"])
        if (trial_reference["context_length"] != trial_options["context"]
                or trial_reference["size_vram"] != trial_reference["size"]):
            raise RuntimeError("The trial GPU reference must match its context and full residency.")
        authorization = json.loads(Path(window_path).read_text(encoding="utf-8"))
        if authorization["profile_sha256"] != hashlib.sha256(raw).hexdigest():
            raise RuntimeError("The authorized GPU window is for a different production configuration.")
        self.start = datetime.fromisoformat(authorization["start_utc"])
        self.end = datetime.fromisoformat(authorization["end_utc"])
        if self.start.utcoffset() != timedelta(0) or self.end.utcoffset() != timedelta(0):
            raise RuntimeError("Use UTC timestamps with an explicit time-zone offset.")
        current = now()
        if not self.start <= current or current + timedelta(seconds=measured_seconds + 900) > self.end:
            raise RuntimeError("The authorized GPU window is closed or too short for the measured arms and cleanup.")
        installed = inspect_pair(windows_desktop() / "YGGDRASIL.lnk")
        if (installed["runtime"] != self.profile["runtime_fingerprint"]
                or installed["world_id"] != self.profile["world"]):
            raise RuntimeError("The selected Windows deployment changed after profiling.")
        self.origin = f"http://127.0.0.1:{self.profile['port']}"
        self.production = Ollama(self.profile["ollama_port"])
        self.pid = self.check_production(require_idle=False)["pid"]
        if tag_digest(self.production, self.profile["options"]["model"]) != self.profile["tag_digest"]:
            raise RuntimeError("The production model tag no longer points to the recorded weights.")
        if self.production.request("/api/version", timeout=3)["version"] != self.profile["ollama_version"]:
            raise RuntimeError("The production Ollama version changed after profiling.")

    def check_production(self, *, require_idle):
        if now() > self.end:
            raise RuntimeError("The authorized GPU window ended.")
        ready = local_request(self.origin, "/api/ready")
        state = local_request(self.origin, "/api/state", mode="admin")
        status = state["status"]
        if (not ready["ready"] or ready["world_id"] != self.profile["world"]
                or ready["pid"] != getattr(self, "pid", ready["pid"]) or not status["paused"]
                or status["busy"] or status["stopping"] or exact_options(state["config"]) != self.profile["options"]):
            raise RuntimeError("The production world must stay paused in place on the verified configuration.")
        if require_idle and self.production.request("/api/ps", timeout=3)["models"]:
            raise RuntimeError("The production Ollama endpoint became active. The isolated GPU run is stopping.")
        return ready

    def wait_idle(self):
        deadline = monotonic() + 210
        while monotonic() < deadline:
            self.check_production(require_idle=False)
            if not self.production.request("/api/ps", timeout=3)["models"]:
                return
            sleep(2.0)
        raise RuntimeError("The production runner did not unload naturally within the window preflight.")

    def sample(self, provider):
        self.check_production(require_idle=True)
        models = provider.request("/api/ps", timeout=3)["models"]
        reference = self.profile.get("trial_gpu_reference", self.profile["gpu_reference"])
        trial_options = self.profile.get("trial_options", self.profile["options"])
        if len(models) > 1 or any(row.get("model", row.get("name")) != trial_options["model"]
                                  or any(row.get(field) != reference[field] for field in reference) for row in models):
            raise RuntimeError("The qualification runner does not match production GPU residency.")
        return bool(models)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New private JSON profile file.")
    parser.add_argument("--shortcut", type=Path)
    args = parser.parse_args()
    profile = capture_profile(args.shortcut or windows_desktop() / "YGGDRASIL.lnk")
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(profile, file, indent=2)
        file.write("\n")
    print("Recorded the verified local model and inference configuration. No GPU trial was launched.")


if __name__ == "__main__":
    main()
