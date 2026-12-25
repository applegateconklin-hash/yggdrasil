"""Owner-controlled disposable experiments, separate from every resident world."""

from contextlib import closing
from datetime import datetime, timezone
import base64
import binascii
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import time
from threading import Lock
from uuid import uuid4

import psutil

from .cognitive import SWITCHES
from .inference import Ollama, permitted_model
from .resource_governance import AdmissionRefused
from .store import FileLease
from .test_lab_clearance import (make_local_start_receipt, stable_gpu_baseline,
                                 utc_value, verify_local_start_receipt)


class ResourceAdmissionError(ValueError):
    """A run was refused before a disposable run record was created."""


FIXTURES = ("fresh", "journals", "reading", "projects", "intentions_v2")
TEST_LAB_API_VERSION = 4
KINDS = ("mock", "cpu", "gpu")
RUN_FILES = frozenset({"status.json", "config.json", "report.md", "results.json", "sha256.json",
                       "source_receipt.json", "profile.json", "forecast.json",
                       "clearance_receipt.json", "release.json", "resources.jsonl",
                       "gpu_baseline.json", "model-load.json",
                       "residency.jsonl",
                       "preflight-inference.jsonl", "sable-inference.jsonl"})
ARM_FILES = frozenset({"actions.csv", "actions.jsonl", "inference.jsonl", "result.json"})
SABLE_FILES = frozenset({"public-summary.json", "private-execution.jsonl"})
SABLE_BUNDLE_BYTES = 2 * 1024 * 1024
SCHEMA = """
CREATE TABLE IF NOT EXISTS configs (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, body TEXT NOT NULL,
  created TEXT NOT NULL, updated TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, config_id TEXT NOT NULL,
  created TEXT NOT NULL, state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS clearances (
  id TEXT PRIMARY KEY, run_id TEXT NOT NULL UNIQUE, request_id TEXT NOT NULL UNIQUE,
  config_id TEXT NOT NULL, body TEXT NOT NULL, used INTEGER NOT NULL DEFAULT 0
);
"""


def clean_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32}", value):
        raise ValueError("Invalid Test Lab identifier.")
    return value


def validate_config(value, *, mock_enabled=False):
    base_fields = {
        "name", "model", "device", "cpu_threads", "context", "tokens", "temperature",
        "thinking", "decisions", "fixture", "speed", "arms"
    }
    sable_fields = {"sable_bundle_id", "sable_window_end_utc"}
    if not isinstance(value, dict) or set(value) not in (base_fields, base_fields | sable_fields):
        raise ValueError("The experiment configuration is incomplete.")
    if not isinstance(value["name"], str) or not 1 <= len(value["name"].strip()) <= 80:
        raise ValueError("Name the experiment in 80 characters or fewer.")
    if value["device"] not in KINDS or (value["device"] == "mock" and not mock_enabled):
        raise ValueError("Choose an available local execution device.")
    model_valid = (value["model"] == "mock:fixture" if value["device"] == "mock"
                   else permitted_model(value["model"]))
    if not model_valid:
        raise ValueError("Choose an installed local model.")
    bounds = (("cpu_threads", 1, 32), ("context", 1024, 32768), ("tokens", 64, 4096),
              ("decisions", 1, 1000))
    for key, low, high in bounds:
        if type(value[key]) is not int or not low <= value[key] <= high:
            raise ValueError(f"{key} must be between {low} and {high}.")
    if type(value["temperature"]) not in (float, int) or not 0 <= value["temperature"] <= 2:
        raise ValueError("Temperature must be between 0 and 2.")
    if value["thinking"] not in (False, "low", "medium", "high") or type(value["thinking"]) not in (bool, str):
        raise ValueError("Choose a supported thinking mode.")
    saved_fixture = (isinstance(value["fixture"], str) and
                     re.fullmatch(r"saved:[0-9a-f]{32}", value["fixture"]))
    if (value["fixture"] not in FIXTURES and not saved_fixture) or value["speed"] not in ("fast", "normal"):
        raise ValueError("Choose a supported disposable fixture and speed.")
    arms = value["arms"]
    if not isinstance(arms, list) or not 1 <= len(arms) <= 4:
        raise ValueError("Use one to four comparison arms.")
    if len(arms) * value["decisions"] > 2000:
        raise ValueError("The total run budget is 2,000 accepted decisions.")
    seen = set()
    for arm in arms:
        allowed_arm = {"name", "opportunities", "cognitive", "habituation"}
        if not isinstance(arm, dict) or not allowed_arm <= set(arm) or set(arm) - allowed_arm - {"journal_limit", "correspondence"}:
            raise ValueError("An arm has an unsupported setting.")
        if arm.get("correspondence", "home_terminal") not in ("disabled", "home_terminal", "portable"):
            raise ValueError("Choose Disabled, Home terminal or Portable correspondence for each arm.")
        limit = arm.get("journal_limit")
        if limit is not None and (type(limit) is not int or not 0 <= limit <= 1000):
            raise ValueError("Journal allowance must be Unlimited or 0–1,000 completed entries per rolling world hour.")
        name = arm["name"]
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 32 or name in seen:
            raise ValueError("Give each arm a distinct short name.")
        seen.add(name)
        if type(arm["opportunities"]) is not bool or arm["habituation"] is not False:
            raise ValueError("Opportunity projection must be Boolean; habituation is unavailable in this build.")
        cognitive = arm["cognitive"]
        if not isinstance(cognitive, dict) or set(cognitive) != set(SWITCHES) or any(
                type(v) is not bool for v in cognitive.values()):
            raise ValueError("Supply all supported cognitive workspace switches as Booleans.")
    if "sable_bundle_id" in value:
        bundle_id = value["sable_bundle_id"]
        if not isinstance(bundle_id, str) or not re.fullmatch(r"[0-9a-f]{64}", bundle_id):
            raise ValueError("Import a hash-verified sealed Sable bundle before saving this experiment.")
        try:
            utc_value(value["sable_window_end_utc"])
        except (TypeError, ValueError) as exc:
            raise ValueError("Set the sealed comparison's planned stop cutoff as an ISO 8601 UTC timestamp.") from exc
        if (value["device"] != "gpu" or value["model"] != "qwen3.8:27b" or
                value["context"] != 4096 or value["tokens"] != 640 or
                value["temperature"] != 0.65 or value["thinking"] is not False or
                value["decisions"] != 48 or len(arms) != 2 or value["speed"] != "fast" or
                [arm["name"] for arm in arms] != ["Existing order", "Neutral order"]):
            raise ValueError("Sealed Sable comparison requires its exact 2 × 48 Qwen 27B GPU profile.")
        arm_settings = [{key: item for key, item in arm.items() if key != "name"} for arm in arms]
        normalized_arm_settings = [{
            "opportunities": arm["opportunities"], "habituation": arm["habituation"],
            "journal_limit": arm.get("journal_limit"),
            "correspondence": arm.get("correspondence", "home_terminal"),
            "cognitive": arm["cognitive"]} for arm in arms]
        sealed_arm_settings = {"opportunities": True, "habituation": False,
                               "journal_limit": None, "correspondence": "home_terminal",
                               "cognitive": dict.fromkeys(SWITCHES, False)}
        if (arm_settings[0] != arm_settings[1] or
                any(item != sealed_arm_settings for item in normalized_arm_settings)):
            raise ValueError("Sealed Sable requests do not apply per-arm world features; keep the identical neutral metadata defaults.")
    result = json.loads(json.dumps(value))
    for arm in result["arms"]:
        arm.setdefault("journal_limit", None)
        arm.setdefault("correspondence", "home_terminal")
    return result


class TestLab:
    def __init__(self, root, *, mock_enabled=False, project=None, resources=None):
        self.root = Path(root).resolve()
        self.project = Path(project or Path(__file__).resolve().parent.parent).resolve()
        self.mock_enabled = mock_enabled
        self.resources = resources
        self.resource_reservation = None
        self.synthetic_gpu = mock_enabled and os.environ.get("YGG_TEST_LAB_SYNTHETIC_GPU") == "1"
        self.lock = Lock()
        self.process = None
        self.active = None
        (self.root / "runs").mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in {0, 1, 2}:
                raise RuntimeError("Test Lab index schema is newer than this application.")
            db.executescript(SCHEMA)
            if version < 2:
                db.execute("PRAGMA user_version=2")

    def worker_busy(self):
        lock_path = self.root / "worker.lock"
        if not lock_path.exists():
            return False
        try:
            if lock_path.stat().st_size == 0:
                return False
        except OSError:
            return True
        try:
            lease = FileLease(lock_path)
        except OSError:
            return True
        lease.close()
        return False

    def worker_owner(self):
        path = self.root / "worker-owner.json"
        try:
            if self._is_reparse(path):
                return None
            record = json.loads(path.read_text(encoding="utf-8"))
            process = psutil.Process(record["pid"])
            if not process.is_running() or abs(process.create_time() - record["created_at"]) > 0.01:
                return None
            return record
        except (OSError, ValueError, TypeError, KeyError, psutil.Error):
            return None

    @staticmethod
    def _check(name, state, summary, detail=None, *, start_only=False):
        result = {"name": name, "state": state, "summary": summary}
        if detail:
            result["detail"] = detail
        if start_only:
            result["start_only"] = True
        return result

    def readiness(self, data):
        """Read-only readiness snapshot. Start repeats every authoritative safety check."""
        observed = datetime.now(timezone.utc)
        expires = observed.timestamp() + 15
        checks = []
        config = None
        try:
            if not isinstance(data, dict) or set(data) != {"config"}:
                raise ValueError("Supply the current unsaved experiment settings.")
            config = validate_config(data["config"], mock_enabled=self.mock_enabled)
            checks.append(self._check("Configuration", "READY", "Experiment settings pass validation."))
        except (ValueError, TypeError) as exc:
            checks.append(self._check("Configuration", "BLOCKED", str(exc)))
        if config is None:
            checks.extend((self._check("Model and service", "UNKNOWN", "Blocked until a valid configuration is supplied."),
                           self._check("Worker and lease", "UNKNOWN", "Could not evaluate without valid settings.")))
            return self._readiness_result(observed, expires, checks, None)

        try:
            if "sable_bundle_id" in config:
                bundle_path = self._sable_bundle_path(config["sable_bundle_id"])
                from tools.sable_neutral_bundle_runner import validate_approved_bundle
                summary, rows = validate_approved_bundle(bundle_path)
                bundle_raw = ((bundle_path / "public-summary.json").read_bytes() + b"\0" +
                              (bundle_path / "private-matched-requests.jsonl").read_bytes())
                if hashlib.sha256(bundle_raw).hexdigest() != config["sable_bundle_id"] or len(rows) != 96:
                    raise ValueError("The sealed Sable bundle identity does not match its imported files.")
                checks.append(self._check("Sealed Sable request bundle", "READY",
                                          "The complete hash-verified 96-request bundle is present; Start rechecks it in the worker.",
                                          {"bundle_id": config["sable_bundle_id"],
                                           "request_sha256": summary["private_requests_sha256"],
                                           "requests": len(rows)}))
                remaining = utc_value(config["sable_window_end_utc"]).timestamp() - time.time()
                window_state = "READY" if 120 < remaining <= 3600 else "BLOCKED"
                checks.append(self._check("Configured stop cutoff and restore margin", window_state,
                                          "The configured cutoff leaves more than 120 seconds and no more than one hour. This does not reserve GPU time or verify owner authorization." if window_state == "READY" else
                                          "Set a stop cutoff at least 120 seconds and no more than one hour ahead. This does not reserve GPU time or verify owner authorization.",
                                          {"seconds_to_end": round(remaining, 1), "restore_margin_seconds": 120,
                                           "owner_authorization_verified": False}))
            elif config["fixture"].startswith("saved:"):
                fixture_id = clean_id(config["fixture"].removeprefix("saved:"))
                previous = self.root / "runs" / fixture_id
                fixture_file = previous / "fixture.sqlite3"
                status_file = previous / "status.json"
                if (self._is_reparse(previous) or self._is_reparse(fixture_file) or self._is_reparse(status_file)
                        or previous.resolve(strict=True).parent != (self.root / "runs").resolve(strict=True)):
                    raise ValueError("Saved fixture path is redirected or outside the Test Lab run root.")
                prior = json.loads(status_file.read_text(encoding="utf-8"))
                if prior.get("state") != "COMPLETE" or not fixture_file.is_file():
                    raise ValueError("Choose a saved fixture from a completed experiment.")
                with fixture_file.open("rb") as source:
                    fixture_sha = hashlib.file_digest(source, "sha256").hexdigest()
                if fixture_sha != prior.get("fixture_sha256"):
                    raise ValueError("Saved fixture SHA-256 check failed; restore its original run evidence.")
                checks.append(self._check("Disposable fixture", "READY",
                                          "The saved fixture is complete and its SHA-256 matches its sealed status record.",
                                          {"run_id": fixture_id, "fixture_sha256": fixture_sha}))
            else:
                checks.append(self._check("Disposable fixture", "READY",
                                          f"The {config['fixture']} disposable fixture is supported and initialized only by the worker after Start."))
        except (OSError, ValueError, TypeError) as exc:
            checks.append(self._check("Disposable fixture", "BLOCKED", str(exc)))

        model_profile = (f"{config['model']} · {config['context']} context · {config['tokens']} output · "
                         f"temperature {config['temperature']} · thinking {config['thinking']}")
        if config["device"] == "mock":
            checks.append(self._check("Model and local service", "READY",
                                      "Deterministic mock provider selected; no local model service is needed.",
                                      model_profile))
        else:
            try:
                inventory = Ollama().status(refresh=True)
                if not inventory.get("reachable"):
                    checks.append(self._check("Model and local service", "BLOCKED",
                                              "Local Ollama is not reachable. Start the installed local Ollama service, then recheck.",
                                              inventory.get("error", "No local inventory response.")))
                elif config["model"] not in inventory.get("models", []):
                    checks.append(self._check("Model and local service", "BLOCKED",
                                              "The selected model is not installed locally. Install it manually or select an installed model; Test Lab never downloads models.",
                                              model_profile))
                else:
                    checks.append(self._check("Model and local service", "READY",
                                              "Ollama is reachable and the selected local model tag is installed.",
                                              model_profile))
            except Exception as exc:
                checks.append(self._check("Model and local service", "UNKNOWN",
                                          "The local model inventory could not be verified. Recheck Ollama before Start.",
                                          f"{type(exc).__name__}: {exc}"))
        if config["device"] in {"cpu", "gpu"}:
            checks.append(self._check("Exact model manifest and digest", "UNKNOWN",
                                      "Local-weight manifest and exact model digest are verified again at Start before inference.",
                                      model_profile, start_only=True))

        try:
            memory = psutil.virtual_memory()
            checks.append(self._check("Host memory", "READY",
                                      f"{memory.available // (1024 * 1024)} MiB available of {memory.total // (1024 * 1024)} MiB.",
                                      "Reported for planning; no separate host-memory threshold is added here."))
        except Exception as exc:
            checks.append(self._check("Host memory", "UNKNOWN", "Host memory telemetry is unavailable.",
                                      f"{type(exc).__name__}: {exc}"))
        try:
            running_process = self.process is not None and self.process.poll() is None
            leased = self.worker_busy()
            if running_process or leased:
                checks.append(self._check("Active worker and lease", "BLOCKED",
                                          "Another Test Lab worker owns or is acquiring the worker lease. Wait for it to finish or cancel it from its run controls."))
            else:
                checks.append(self._check("Active worker and lease", "READY",
                                          "No active local worker or held Test Lab lease was found."))
        except Exception as exc:
            checks.append(self._check("Active worker and lease", "UNKNOWN",
                                      "The worker lease could not be verified; Start will fail closed if it remains unavailable.",
                                      f"{type(exc).__name__}: {exc}"))

        if config["device"] == "gpu":
            diagnostics = {}
            try:
                snapshot = stable_gpu_baseline(diagnostics=diagnostics)
                metrics = {key: snapshot[key] for key in (
                    "gpu_percent", "vram_free_mib", "vram_total_mib", "compute_pids",
                    "compute_names", "primary_models", "quiet_samples")}
                checks.append(self._check("GPU baseline and workloads", "READY",
                                          "Three stable samples passed the existing utilization, free-VRAM, process-identity and primary-Ollama residency guards.",
                                          metrics))
            except (RuntimeError, OSError, ValueError) as exc:
                samples = diagnostics.get("samples", [])
                latest = next((sample for sample in reversed(samples) if sample), {})
                checks.append(self._check("GPU baseline and workloads", "BLOCKED",
                                          "The existing fail-closed GPU preflight refused this sample. Resolve the reported condition and recheck.",
                                          {"reason": f"{type(exc).__name__}: {exc}", **latest}))
        else:
            checks.append(self._check("GPU preflight", "UNKNOWN", "Not applicable to this CPU/mock configuration."))
        return self._readiness_result(observed, expires, checks, model_profile)

    @staticmethod
    def _readiness_result(observed, expires, checks, profile):
        blockers = [check for check in checks if check["state"] == "BLOCKED" and not check.get("start_only")]
        unknown = [check for check in checks if check["state"] == "UNKNOWN" and not check.get("start_only")
                   and check["name"] != "GPU preflight"]
        aggregate = "BLOCKED" if blockers else "UNKNOWN" if unknown else "READY"
        return {"state": aggregate, "observed_utc": observed.isoformat(),
                "expires_utc": datetime.fromtimestamp(expires, timezone.utc).isoformat(),
                "model_profile": profile, "checks": checks,
                "summary": ("Preview only; GPU telemetry, model and lease are revalidated at Start."
                            if aggregate == "READY" else "Resolve BLOCKED checks before Start."
                            if aggregate == "BLOCKED" else "Some checks could not be verified; Start remains fail-closed.")}

    def connect(self):
        db = sqlite3.connect(self.root / "lab.sqlite3", timeout=3)
        db.row_factory = sqlite3.Row
        return db

    def capabilities(self, *, owner_gpu=False):
        models = Ollama().status()
        with closing(self.connect()) as db:
            saved = ["saved:" + row["id"] for row in db.execute(
                "SELECT id FROM runs ORDER BY created DESC LIMIT 50")
                if (self.root / "runs" / row["id"] / "fixture.sqlite3").is_file()
                and self.status(row["id"]).get("state") == "COMPLETE"]
        return {"fixtures": list(FIXTURES) + saved, "sable_bundle_import": True,
                "features": {key: True for key in SWITCHES} | {
                    "opportunities": True, "habituation": False},
                "models": models["models"], "ollama_reachable": models["reachable"],
                "mock_available": self.mock_enabled, "gpu_calendar_bridge": False,
                "can_start_gpu": owner_gpu,
                "run_root": str(self.root / "runs") if owner_gpu else None,
                "limits": {"arms": 4, "decisions": 1000, "total_decisions": 2000,
                           "context": 32768, "tokens": 4096}}

    def configs(self):
        with closing(self.connect()) as db:
            return [{"id": row["id"], **json.loads(row["body"])} for row in db.execute(
                "SELECT id,body FROM configs ORDER BY updated DESC LIMIT 100")]

    def config_device(self, identifier):
        identifier = clean_id(identifier)
        with closing(self.connect()) as db:
            row = db.execute("SELECT body FROM configs WHERE id=?", (identifier,)).fetchone()
        if row is None:
            raise ValueError("Save the experiment configuration first.")
        return validate_config(json.loads(row[0]), mock_enabled=self.mock_enabled)["device"]

    def _sable_bundle_path(self, bundle_id):
        if not isinstance(bundle_id, str) or not re.fullmatch(r"[0-9a-f]{64}", bundle_id):
            raise ValueError("The sealed Sable bundle identity is invalid.")
        root = self.root / "sable-bundles"
        target = root / bundle_id
        try:
            if self._is_reparse(root) or not root.is_dir() or self._is_reparse(target) or not target.is_dir():
                raise ValueError("The sealed Sable bundle is unavailable or redirected.")
            if target.resolve(strict=True).parent != root.resolve(strict=True):
                raise ValueError("The sealed Sable bundle is outside its designated Test Lab folder.")
            for name in ("public-summary.json", "private-matched-requests.jsonl"):
                candidate = target / name
                if self._is_reparse(candidate) or not candidate.is_file():
                    raise ValueError("The sealed Sable bundle is incomplete or redirected.")
        except OSError as exc:
            raise ValueError("The sealed Sable bundle path could not be verified safely.") from exc
        return target

    def import_sable_bundle(self, data):
        """Import and verify the two sealed inputs; this does not contact a model."""
        if not isinstance(data, dict) or set(data) != {"public_summary_b64", "private_requests_b64"}:
            raise ValueError("Supply the public summary and private request file from one sealed Sable bundle.")
        try:
            summary_raw = base64.b64decode(data["public_summary_b64"], validate=True)
            requests_raw = base64.b64decode(data["private_requests_b64"], validate=True)
        except (binascii.Error, ValueError, TypeError) as exc:
            raise ValueError("The sealed Sable bundle upload is not valid base64.") from exc
        if not summary_raw or not requests_raw or len(summary_raw) > 128 * 1024 or len(requests_raw) > SABLE_BUNDLE_BYTES:
            raise ValueError("The sealed Sable bundle files are empty or exceed their size limits.")
        root = self.root / "sable-bundles"
        root.mkdir(exist_ok=True)
        if self._is_reparse(root):
            raise ValueError("The sealed Sable bundle folder is redirected.")
        bundle_id = hashlib.sha256(summary_raw + b"\0" + requests_raw).hexdigest()
        staging = root / (".import-" + uuid4().hex)
        target = root / bundle_id
        staging.mkdir()
        try:
            (staging / "public-summary.json").write_bytes(summary_raw)
            (staging / "private-matched-requests.jsonl").write_bytes(requests_raw)
            from tools.sable_neutral_bundle_runner import validate_approved_bundle
            summary, rows = validate_approved_bundle(staging)
            if summary.get("private_requests_sha256") != hashlib.sha256(requests_raw).hexdigest() or len(rows) != 96:
                raise ValueError("The sealed Sable request digest or prepared request count is inconsistent.")
            if target.exists():
                self._sable_bundle_path(bundle_id)
                existing_summary = (target / "public-summary.json").read_bytes()
                existing_requests = (target / "private-matched-requests.jsonl").read_bytes()
                if hashlib.sha256(existing_summary + b"\0" + existing_requests).hexdigest() != bundle_id:
                    raise ValueError("An existing sealed Sable bundle has changed; it was preserved.")
            else:
                staging.replace(target)
        finally:
            if staging.exists():
                shutil.rmtree(staging)
        return {"bundle_id": bundle_id, "request_sha256": summary["private_requests_sha256"],
                "requests": len(rows), "pairs": len(rows) // 2,
                "scenarios": sorted(summary["scenarios"]), "verified": True}

    def save(self, data):
        body = validate_config(data.get("config"), mock_enabled=self.mock_enabled)
        if "sable_bundle_id" in body:
            bundle_path = self._sable_bundle_path(body["sable_bundle_id"])
            from tools.sable_neutral_bundle_runner import validate_approved_bundle
            validate_approved_bundle(bundle_path)
        identifier = data.get("id")
        if identifier is not None:
            clean_id(identifier)
        else:
            identifier = uuid4().hex
        now = datetime.now(timezone.utc).isoformat()
        with self.lock, closing(self.connect()) as db, db:
            if data.get("id") and not db.execute("SELECT 1 FROM configs WHERE id=?", (identifier,)).fetchone():
                raise ValueError("The saved configuration is unavailable.")
            db.execute("INSERT INTO configs VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                       "name=excluded.name,body=excluded.body,updated=excluded.updated",
                       (identifier, body["name"], json.dumps(body), now, now))
        return {"id": identifier, "config": body}

    def duplicate(self, data):
        identifier = clean_id(data.get("id"))
        with closing(self.connect()) as db:
            row = db.execute("SELECT body FROM configs WHERE id=?", (identifier,)).fetchone()
        if row is None:
            raise ValueError("The saved configuration is unavailable.")
        body = json.loads(row[0])
        body["name"] = (body["name"][:74] + " copy")[:80]
        return self.save({"config": body})

    def delete_config(self, identifier):
        """Remove an editable preset while retaining every recorded run snapshot."""
        identifier = clean_id(identifier)
        with self.lock, closing(self.connect()) as db, db:
            row = db.execute("SELECT id FROM configs WHERE id=?", (identifier,)).fetchone()
            if row is None:
                raise ValueError("The saved configuration is unavailable.")
            retained = db.execute("SELECT COUNT(*) FROM runs WHERE config_id=?", (identifier,)).fetchone()[0]
            db.execute("DELETE FROM configs WHERE id=?", (identifier,))
        return {"id": identifier, "deleted": True, "runs_retained": retained}

    def runs(self):
        with closing(self.connect()) as db:
            rows = db.execute("SELECT id,config_id,created,state FROM runs ORDER BY created DESC LIMIT 50").fetchall()
        return [{**dict(row), "status": self.status(row["id"])} for row in rows]

    def status(self, identifier):
        if self.resources is not None:
            self.resources.reconcile()
        identifier = clean_id(identifier)
        path = self.root / "runs" / identifier / "status.json"
        if not path.is_file():
            return {"state": "starting"}
        result = json.loads(path.read_text(encoding="utf-8"))
        if (identifier == self.active and self.process is not None and self.process.poll() is not None
                and result.get("state") in {"starting", "running", "paused"}):
            result["state"] = "INTERRUPTED"
            result["error"] = "The experiment process stopped before final sealing; partial files were retained."
            result["ended_utc"] = datetime.now(timezone.utc).isoformat()
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            for attempt in range(5):
                try:
                    temporary.replace(path)
                    break
                except PermissionError:
                    if attempt == 4:
                        raise
                    time.sleep(.025 * (2 ** attempt))
        elif (result.get("state") in {"running", "paused"}
              and (self.worker_owner() or {}).get("run_id") != identifier):
            result["state"] = "INTERRUPTED"
            result["error"] = "No verified worker lease owns this run; partial evidence was retained."
            path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        def regular_file(candidate):
            try:
                return candidate.is_file() and not self._is_reparse(candidate)
            except OSError:
                return False
        available = [name for name in sorted(RUN_FILES) if regular_file(path.parent / name)]
        for index in range(1, 5):
            folder = path.parent / f"arm-{index}"
            try:
                safe_folder = folder.is_dir() and not self._is_reparse(folder)
            except OSError:
                safe_folder = False
            if safe_folder:
                available.extend(f"arm-{index}/{name}" for name in sorted(ARM_FILES)
                                 if regular_file(folder / name))
        sable_folder = path.parent / "sable-evidence"
        try:
            safe_sable = sable_folder.is_dir() and not self._is_reparse(sable_folder)
        except OSError:
            safe_sable = False
        if safe_sable:
            available.extend(f"sable-evidence/{name}" for name in sorted(SABLE_FILES)
                             if regular_file(sable_folder / name))
        result["exports_available"] = available
        return result

    def authorize_gpu(self, data):
        """Issue one signed receipt for an authenticated local owner Start."""
        if not isinstance(data, dict) or set(data) != {"config_id", "request_id"}:
            raise ValueError("A local GPU Start must identify its saved configuration and request.")
        config_id, request_id = clean_id(data["config_id"]), clean_id(data["request_id"])
        with self.lock, closing(self.connect()) as db, db:
            existing_run = db.execute("SELECT id FROM runs WHERE request_id=?", (request_id,)).fetchone()
            if existing_run:
                raise ValueError("This GPU Start request already has a recorded run.")
            row = db.execute("SELECT body FROM configs WHERE id=?", (config_id,)).fetchone()
            if row is None:
                raise ValueError("Save the GPU experiment configuration first.")
            config = validate_config(json.loads(row[0]), mock_enabled=self.mock_enabled)
            if config["device"] != "gpu":
                raise ValueError("Single-use GPU authorization applies only to a saved GPU configuration.")
            prior = db.execute("SELECT id,run_id,config_id,body,used FROM clearances WHERE request_id=?",
                               (request_id,)).fetchone()
            if prior:
                if prior["config_id"] != config_id or prior["used"]:
                    raise ValueError("This one-use GPU authorization was already used or belongs to another configuration.")
                receipt = json.loads(prior["body"])
                verify_local_start_receipt(self.root, receipt, config=config, config_id=config_id,
                                           run_id=prior["run_id"], request_id=request_id)
                return {"id": prior["id"], "run_id": prior["run_id"], "duplicate": True}
            run_id = uuid4().hex
            receipt = make_local_start_receipt(self.root, config=config, config_id=config_id,
                                               request_id=request_id, run_id=run_id)
            db.execute("INSERT INTO clearances VALUES (?,?,?,?,?,0)",
                       (receipt["id"], run_id, request_id, config_id, json.dumps(receipt)))
        return {"id": receipt["id"], "run_id": run_id, "duplicate": False}

    def start_owner(self, data):
        """Local authenticated owner path; paired Test Lab clients cannot call it."""
        if not isinstance(data, dict) or set(data) != {"config_id", "request_id"}:
            raise ValueError("Experiment Start accepts only its saved configuration and request ID.")
        request_id = clean_id(data.get("request_id"))
        with closing(self.connect()) as db:
            prior = db.execute("SELECT id FROM runs WHERE request_id=?", (request_id,)).fetchone()
        if prior:
            return self.start(data)
        config_id = clean_id(data.get("config_id"))
        if self.config_device(config_id) != "gpu":
            return self.start(data)
        receipt = self.authorize_gpu({"config_id": config_id, "request_id": request_id})
        return self.start({"config_id": config_id, "request_id": request_id,
                           "clearance_id": receipt["id"]})

    def delete_run(self, identifier):
        """Remove one sealed disposable run and its indexed history row."""
        identifier = clean_id(identifier)
        with self.lock:
            return self._delete_run_locked(identifier)

    @staticmethod
    def _is_reparse(path):
        info = path.lstat()
        return path.is_symlink() or bool(getattr(info, "st_file_attributes", 0) & 0x400)

    def _checked_run_directory(self, identifier):
        root = self.root / "runs"
        if self._is_reparse(root) or not root.is_dir():
            raise ValueError("The designated experiment folder is unavailable or redirected.")
        target = root / identifier
        try:
            if self._is_reparse(target) or not target.is_dir():
                raise ValueError("The experiment folder is unavailable or redirected.")
            if target.resolve(strict=True).parent != root.resolve(strict=True):
                raise ValueError("The experiment path is outside its designated folder.")
            for current, directories, files in os.walk(target, followlinks=False):
                for name in directories + files:
                    entry = Path(current) / name
                    if self._is_reparse(entry):
                        raise ValueError("Experiment cleanup refused a symlink or junction in its evidence tree.")
        except OSError as exc:
            raise ValueError("The experiment path could not be verified safely.") from exc
        return target

    def _run_referenced(self, db, identifier):
        fixture = "saved:" + identifier
        for row in db.execute("SELECT body FROM configs"):
            try:
                config = json.loads(row["body"])
            except (TypeError, ValueError):
                continue
            if config.get("fixture") == fixture:
                return True
        for other in db.execute("SELECT id FROM runs WHERE id<>?", (identifier,)):
            config_file = self._checked_run_directory(other["id"]) / "config.json"
            try:
                other_config = json.loads(config_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if other_config.get("fixture") == fixture:
                return True
        return False

    def _delete_run_locked(self, identifier):
        if identifier == self.active and self.process is not None and self.process.poll() is None:
            raise ValueError("Stop or cancel this experiment and wait for the worker before deleting it.")
        if self.worker_busy():
            raise ValueError("Wait until the Test Lab worker has released its run before deleting experiments.")
        directory = self._checked_run_directory(identifier)
        with closing(self.connect()) as db:
            row = db.execute("SELECT state FROM runs WHERE id=?", (identifier,)).fetchone()
            if row is None:
                raise ValueError("The experiment is unavailable.")
            state = self.status(identifier).get("state", row["state"])
            if state in {"starting", "running", "paused"}:
                raise ValueError("Only stopped experiments can be deleted.")
            if self._run_referenced(db, identifier):
                raise ValueError("This experiment is a saved fixture for another run; delete dependent runs first.")
            runs_root = directory.parent
            quarantine = runs_root / (".deleting-" + identifier + "-" + uuid4().hex)
            directory.rename(quarantine)
            try:
                with db:
                    db.execute("DELETE FROM clearances WHERE run_id=?", (identifier,))
                    db.execute("DELETE FROM runs WHERE id=?", (identifier,))
            except BaseException:
                quarantine.rename(directory)
                raise
        try:
            shutil.rmtree(quarantine)
        except OSError as exc:
            raise RuntimeError("History was removed, but quarantined evidence cleanup failed: " + str(quarantine)) from exc
        return {"id": identifier, "deleted": True}

    def cleanup_runs(self):
        """Delete terminal unreferenced runs; preserve active and fixture dependencies."""
        deleted, retained = [], []
        with self.lock, closing(self.connect()) as db:
            identifiers = [row[0] for row in db.execute("SELECT id FROM runs ORDER BY created")]
        for identifier in identifiers:
            try:
                with self.lock:
                    self._delete_run_locked(identifier)
                deleted.append(identifier)
            except ValueError as exc:
                retained.append({"id": identifier, "reason": str(exc)})
        for identifier in list(item["id"] for item in retained):
            try:
                with self.lock:
                    self._delete_run_locked(identifier)
                deleted.append(identifier)
                retained = [item for item in retained if item["id"] != identifier]
            except ValueError as exc:
                retained = [item for item in retained if item["id"] != identifier]
                retained.append({"id": identifier, "reason": str(exc)})
        return {"deleted": deleted, "retained": retained}

    def actions(self, identifier, arm, after=0):
        from .reading_events import display
        identifier = clean_id(identifier)
        if type(arm) is not int or not 1 <= arm <= 4 or type(after) is not int or after < 0:
            raise ValueError("Invalid Test Lab action cursor.")
        path = self.root / "runs" / identifier / f"arm-{arm}" / "actions.jsonl"
        if not path.is_file():
            return {"actions": []}
        with path.open(encoding="utf-8") as source:
            rows = [json.loads(line) for line in source if line.strip()]
        return {"actions": [row | {"display": display(row["kind"], row["summary"], row.get("details"))}
                            for row in rows if row["event_id"] > after][-50:]}

    def start(self, data):
        request_id = clean_id(data.get("request_id"))
        config_id = clean_id(data.get("config_id"))
        with self.lock, closing(self.connect()) as db, db:
            duplicate = db.execute("SELECT id FROM runs WHERE request_id=?", (request_id,)).fetchone()
            if duplicate:
                return {"id": duplicate[0], "duplicate": True}
            if self.process is not None and self.process.poll() is None:
                raise ValueError("A Test Lab experiment is already running.")
            if self.worker_busy():
                raise ValueError("A Test Lab worker from another host session is still running.")
            row = db.execute("SELECT body FROM configs WHERE id=?", (config_id,)).fetchone()
            if row is None:
                raise ValueError("Save the experiment configuration first.")
            config = validate_config(json.loads(row[0]), mock_enabled=self.mock_enabled)
            if "sable_bundle_id" in config:
                remaining = utc_value(config["sable_window_end_utc"]).timestamp() - time.time()
                if not 120 < remaining <= 3600:
                    raise ValueError("The sealed comparison stop cutoff must have more than 120 seconds and no more than one hour remaining at Start.")
                bundle_path = self._sable_bundle_path(config["sable_bundle_id"])
                from tools.sable_neutral_bundle_runner import validate_approved_bundle
                summary, rows = validate_approved_bundle(bundle_path)
                bundle_raw = ((bundle_path / "public-summary.json").read_bytes() + b"\0" +
                              (bundle_path / "private-matched-requests.jsonl").read_bytes())
                if hashlib.sha256(bundle_raw).hexdigest() != config["sable_bundle_id"] or len(rows) != 96:
                    raise ValueError("The sealed Sable request bundle changed after configuration save.")
            receipt = None
            if config["device"] == "gpu":
                if set(data) != {"config_id", "request_id", "clearance_id"}:
                    raise ValueError("A single-use local GPU owner receipt is required before Start.")
                clearance_id = clean_id(data.get("clearance_id"))
                clearance = db.execute("SELECT id,run_id,config_id,body,used FROM clearances WHERE id=?",
                                       (clearance_id,)).fetchone()
                if clearance is None or clearance["used"]:
                    raise ValueError("Single-use local GPU owner receipt is unavailable or already used.")
                if clearance["config_id"] != config_id:
                    raise ValueError("Single-use local GPU owner receipt belongs to a different saved configuration.")
                receipt = json.loads(clearance["body"])
                verify_local_start_receipt(self.root, receipt, config=config, config_id=config_id,
                                           run_id=clearance["run_id"], request_id=request_id)
                if not self.synthetic_gpu:
                    try:
                        stable_gpu_baseline()
                    except RuntimeError as exc:
                        raise ValueError(f"GPU Start refused: {exc}") from exc
            elif set(data) != {"config_id", "request_id"}:
                raise ValueError("Experiment Start accepts only its saved configuration and request ID.")
            if config["device"] != "mock" and not self.synthetic_gpu:
                inventory = Ollama().status()
                if not inventory["reachable"]:
                    raise ValueError("Local Ollama is unavailable. Start Ollama, then retry Test Lab.")
                if config["model"] not in inventory["models"]:
                    raise ValueError("The selected model is not installed locally. No model will be downloaded.")
            reservation = None
            if self.resources is not None:
                try:
                    reservation = self.resources.reserve("testlab-" + uuid4().hex, "test_lab", "test-lab")
                except AdmissionRefused as exc:
                    raise ResourceAdmissionError(f"Resource admission refused this experiment: {exc}") from exc
            identifier = receipt["run_id"] if receipt else uuid4().hex
            directory = self.root / "runs" / identifier
            directory.mkdir()
            (directory / "config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
            if receipt:
                (directory / "clearance.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
                (directory / "clearance_receipt.json").write_text(json.dumps(
                    {key: value for key, value in receipt.items() if key != "signature"}, indent=2) + "\n",
                    encoding="utf-8")
            now = datetime.now(timezone.utc).isoformat()
            db.execute("INSERT INTO runs VALUES (?,?,?,?,?)", (identifier, request_id, config_id, now, "running"))
            if receipt:
                updated = db.execute("UPDATE clearances SET used=1 WHERE id=? AND used=0", (receipt["id"],))
                if updated.rowcount != 1:
                    raise ValueError("Single-use local GPU owner receipt was already consumed.")
            # Publish the run before the worker starts so history and control
            # endpoints can observe it during readiness.
            db.commit()
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            worker_env = os.environ.copy()
            worker_env["YGG_TEST_LAB_ROOT"] = str(self.root.resolve())
            launch_token = secrets.token_urlsafe(32)
            (directory / "launch.json").write_text(json.dumps({
                "token_sha256": hashlib.sha256(launch_token.encode("utf-8")).hexdigest(),
                "run_id": identifier, "config_id": config_id, "request_id": request_id,
                "config_sha256": hashlib.sha256(
                    json.dumps(config, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest(),
            }), encoding="utf-8")
            worker_env["YGG_TEST_LAB_LAUNCH_TOKEN"] = launch_token
            if self.mock_enabled:
                worker_env["YGG_TEST_LAB_MOCK"] = "1"
            try:
                with (directory / "worker.log").open("wb") as output:
                    self.process = subprocess.Popen([sys.executable, "-m", "tools.test_lab_worker", str(directory)],
                                                    cwd=self.project, stdout=output, stderr=subprocess.STDOUT,
                                                    creationflags=flags, env=worker_env)
            except (OSError, ValueError) as exc:
                message = f"Test Lab worker could not be spawned ({type(exc).__name__}): {exc}"
                self._write_pre_ready_failure(directory, config, "SPAWN_FAILED", message)
                db.execute("UPDATE runs SET state='BLOCKED' WHERE id=?", (identifier,))
                db.commit()
                if reservation:
                    self.resources.release(reservation["id"])
                raise ValueError(message) from exc
            self.active = identifier
            # Bind the reservation to the child as soon as Popen returns. A
            # parent/backend crash during the readiness window must not make a
            # still-live disposable worker disappear from host accounting.
            if reservation and self.process.poll() is None:
                try:
                    process = psutil.Process(self.process.pid)
                    self.resources.activate(reservation["id"], process.pid, process.create_time(), identifier)
                    self.resource_reservation = reservation["id"]
                except Exception as exc:
                    self.process.terminate()
                    try:
                        self.process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        self.process.kill()
                        self.process.wait(timeout=3)
                    self.resources.release(reservation["id"])
                    raise ValueError(f"Resource reservation could not bind to the Test Lab worker: {exc}") from exc
            ready = directory / "worker-ready"
            deadline = time.monotonic() + 15
            while not ready.is_file() and self.process.poll() is None and time.monotonic() < deadline:
                time.sleep(.02)
            if not ready.is_file():
                timed_out = self.process.poll() is None
                return_code = self.process.poll()
                if timed_out:
                    self.process.terminate()
                    try:
                        return_code = self.process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        self.process.kill()
                        return_code = self.process.wait(timeout=3)
                log_path = directory / "worker.log"
                log_lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
                if timed_out:
                    code = "READINESS_TIMEOUT"
                    fallback = "Test Lab worker timed out before readiness."
                else:
                    code = "PROCESS_EXITED_BEFORE_READY"
                    fallback = f"Test Lab worker exited before readiness (exit code {return_code})."
                if log_lines:
                    fallback += f" Worker log: {log_lines[-1].strip()}"
                message = self._write_pre_ready_failure(directory, config, code, fallback)
                db.execute("UPDATE runs SET state='BLOCKED' WHERE id=?", (identifier,))
                db.commit()
                if reservation:
                    self.resources.release(reservation["id"])
                raise ValueError(message)
            if reservation and self.process.poll() is not None:
                self.resources.release(reservation["id"])
        return {"id": identifier, "duplicate": False}

    @staticmethod
    def _write_pre_ready_failure(directory, config, code, fallback):
        """Preserve a worker's structured refusal instead of replacing it with a parent guess."""
        for filename in ("status.json", "results.json"):
            path = directory / filename
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError, TypeError):
                continue
            if isinstance(record, dict) and record.get("state") in {"BLOCKED", "FAILED", "ERROR"} \
                    and isinstance(record.get("error"), str) and record["error"].strip():
                if filename != "status.json":
                    TestLab._atomic_json(directory / "status.json", record)
                return f"Test Lab worker {record['state'].lower()} before readiness: {record['error']}"
        state = {"state": "BLOCKED", "failure_code": code, "failure_phase": "before_readiness",
                 "error": fallback, "config": config, "completed": 0,
                 "requested": config["decisions"], "arms": [],
                 "ended_utc": datetime.now(timezone.utc).isoformat()}
        TestLab._atomic_json(directory / "status.json", state)
        TestLab._atomic_json(directory / "results.json", state)
        return fallback

    @staticmethod
    def _atomic_json(path, value):
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for attempt in range(5):
            try:
                temporary.replace(path)
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(.025 * (2 ** attempt))

    def control(self, identifier, command):
        identifier = clean_id(identifier)
        if command not in {"pause", "resume", "cancel", "emergency-stop"}:
            raise ValueError("Unsupported Test Lab control.")
        with self.lock:
            if identifier != self.active or self.process is None or self.process.poll() is not None:
                raise ValueError("That experiment is no longer running.")
            if command == "emergency-stop":
                self.process.terminate()
            else:
                path = self.root / "runs" / identifier / "control.json"
                temporary = path.with_suffix(".tmp")
                temporary.write_text(json.dumps({"command": command}) + "\n", encoding="utf-8")
                temporary.replace(path)
        return {"id": identifier, "requested": command}

    def remote_control(self, identifier, command):
        """Control a leased run across management-process restarts without signaling it."""
        identifier = clean_id(identifier)
        if command not in {"pause", "resume", "cancel"}:
            raise ValueError("Unsupported remote Test Lab control.")
        if not self.worker_busy():
            raise ValueError("No Test Lab worker lease is active. Refresh the run history.")
        owner = self.worker_owner()
        if not owner or owner.get("run_id") != identifier:
            raise ValueError("The active Test Lab lease belongs to another or unverified run.")
        status = self.status(identifier)
        if status.get("state") not in {"starting", "running", "paused"}:
            raise ValueError("That experiment is no longer active.")
        if command == "pause" and status.get("state") == "paused":
            return {"id": identifier, "requested": "pause", "already_applied": True}
        if command == "resume" and status.get("state") != "paused":
            raise ValueError("Only a paused experiment can be resumed.")
        path = self._checked_run_directory(identifier) / "control.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"command": command}) + "\n", encoding="utf-8")
        temporary.replace(path)
        return {"id": identifier, "requested": command, "worker_lease_verified": True}

    def export(self, identifier, item):
        identifier = clean_id(identifier)
        parts = item.split("/")
        if len(parts) == 1 and parts[0] in RUN_FILES:
            path = self.root / "runs" / identifier / parts[0]
        elif len(parts) == 2 and re.fullmatch(r"arm-[1-4]", parts[0]) and parts[1] in ARM_FILES:
            path = self.root / "runs" / identifier / parts[0] / parts[1]
        elif len(parts) == 2 and parts[0] == "sable-evidence" and parts[1] in SABLE_FILES:
            path = self.root / "runs" / identifier / parts[0] / parts[1]
        else:
            raise ValueError("Unsupported Test Lab export.")
        run_root = self.root / "runs"
        try:
            cursor = path
            while cursor == run_root or cursor.is_relative_to(run_root):
                if self._is_reparse(cursor):
                    raise ValueError("Symlink or junction Test Lab artifacts cannot be exported.")
                if cursor == run_root:
                    break
                cursor = cursor.parent
            canonical_run = (run_root / identifier).resolve(strict=True)
            canonical_path = path.resolve(strict=True)
        except FileNotFoundError:
            raise ValueError("That result is not available yet.")
        if not canonical_path.is_relative_to(canonical_run) or not path.is_file():
            raise ValueError("That result is not available within this run.")
        return path
