"""Owner-controlled disposable experiments, separate from every resident world."""

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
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
from .store import FileLease
from .test_lab_clearance import (make_receipt, stable_gpu_baseline, utc_value,
                                validate_owner_window, verify_receipt)


FIXTURES = ("fresh", "journals", "reading", "projects", "intentions_v2")
TEST_LAB_API_VERSION = 2
KINDS = ("mock", "cpu", "gpu")
RUN_FILES = frozenset({"status.json", "config.json", "report.md", "results.json", "sha256.json",
                       "source_receipt.json", "profile.json", "forecast.json",
                       "clearance_receipt.json", "release.json", "resources.jsonl",
                       "gpu_baseline.json",
                       "residency.jsonl",
                       "preflight-inference.jsonl"})
ARM_FILES = frozenset({"actions.csv", "actions.jsonl", "inference.jsonl", "result.json"})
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
    if not isinstance(value, dict) or set(value) != {
        "name", "model", "device", "cpu_threads", "context", "tokens", "temperature",
        "thinking", "decisions", "fixture", "speed", "arms"
    }:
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
        if not isinstance(arm, dict) or set(arm) != {"name", "opportunities", "cognitive", "habituation"}:
            raise ValueError("An arm has an unsupported setting.")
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
    return json.loads(json.dumps(value))


class TestLab:
    def __init__(self, root, *, mock_enabled=False, project=None):
        self.root = Path(root).resolve()
        self.project = Path(project or Path(__file__).resolve().parent.parent).resolve()
        self.mock_enabled = mock_enabled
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
            if not isinstance(data, dict) or set(data) != {"config", "end_utc", "attestations"}:
                raise ValueError("Supply the current unsaved experiment settings and owner window fields.")
            config = validate_config(data["config"], mock_enabled=self.mock_enabled)
            checks.append(self._check("Configuration", "READY", "Experiment settings pass validation."))
        except (ValueError, TypeError) as exc:
            checks.append(self._check("Configuration", "BLOCKED", str(exc)))
        if config is None:
            checks.extend((self._check("Model and service", "UNKNOWN", "Blocked until a valid configuration is supplied."),
                           self._check("Worker and lease", "UNKNOWN", "Could not evaluate without valid settings.")))
            return self._readiness_result(observed, expires, checks, None)

        try:
            if config["fixture"].startswith("saved:"):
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
            try:
                if data["end_utc"] is None:
                    raise ValueError("Choose a GPU window end time and confirm the owner attestations.")
                validate_owner_window(data["end_utc"], data["attestations"], now=observed)
                checks.append(self._check("Owner window and attestations", "READY",
                                          "The supplied owner attestations and window satisfy receipt rules. This preview did not issue or reserve a receipt.",
                                          {"end_utc": data["end_utc"], "attestations": data["attestations"]}))
            except (ValueError, TypeError) as exc:
                checks.append(self._check("Owner window and attestations", "BLOCKED",
                                          str(exc), "Set a valid current window and affirm all required owner checks before Start."))
        else:
            checks.append(self._check("GPU preflight", "UNKNOWN", "Not applicable to this CPU/mock configuration."))
            checks.append(self._check("Owner window and attestations", "UNKNOWN",
                                      "Not required for this CPU/mock configuration."))
        return self._readiness_result(observed, expires, checks, model_profile)

    @staticmethod
    def _readiness_result(observed, expires, checks, profile):
        blockers = [check for check in checks if check["state"] == "BLOCKED" and not check.get("start_only")]
        unknown = [check for check in checks if check["state"] == "UNKNOWN" and not check.get("start_only")
                   and check["name"] not in {"GPU preflight", "Owner window and attestations"}]
        aggregate = "BLOCKED" if blockers else "UNKNOWN" if unknown else "READY"
        return {"state": aggregate, "observed_utc": observed.isoformat(),
                "expires_utc": datetime.fromtimestamp(expires, timezone.utc).isoformat(),
                "model_profile": profile, "checks": checks,
                "summary": ("Recheck required conditions at Start; this preview is not authorization."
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
        return {"fixtures": list(FIXTURES) + saved, "features": {key: True for key in SWITCHES} | {
                    "opportunities": True, "habituation": False},
                "models": models["models"], "ollama_reachable": models["reachable"],
                "mock_available": self.mock_enabled, "gpu_calendar_bridge": False,
                "gpu_owner_attested": True, "can_clear_gpu": owner_gpu,
                "limits": {"arms": 4, "decisions": 1000, "total_decisions": 2000,
                           "context": 32768, "tokens": 4096}}

    def configs(self):
        with closing(self.connect()) as db:
            return [{"id": row["id"], **json.loads(row["body"])} for row in db.execute(
                "SELECT id,body FROM configs ORDER BY updated DESC LIMIT 100")]

    def save(self, data):
        body = validate_config(data.get("config"), mock_enabled=self.mock_enabled)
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

    def runs(self):
        with closing(self.connect()) as db:
            rows = db.execute("SELECT id,config_id,created,state FROM runs ORDER BY created DESC LIMIT 50").fetchall()
        return [{**dict(row), "status": self.status(row["id"])} for row in rows]

    def status(self, identifier):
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
            temporary.replace(path)
        elif (identifier != self.active and result.get("state") in {"starting", "running", "paused"}
              and not self.worker_busy()):
            result["state"] = "INTERRUPTED"
            result["error"] = "The prior Test Lab worker stopped; partial evidence was retained."
            path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        result["exports_available"] = [name for name in sorted(RUN_FILES)
                                       if (path.parent / name).is_file()]
        return result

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
        identifier = clean_id(identifier)
        if type(arm) is not int or not 1 <= arm <= 4 or type(after) is not int or after < 0:
            raise ValueError("Invalid Test Lab action cursor.")
        path = self.root / "runs" / identifier / f"arm-{arm}" / "actions.jsonl"
        if not path.is_file():
            return {"actions": []}
        with path.open(encoding="utf-8") as source:
            rows = [json.loads(line) for line in source if line.strip()]
        return {"actions": [row for row in rows if row["event_id"] > after][-50:]}

    def authorize_gpu(self, data):
        if not isinstance(data, dict) or set(data) != {"config_id", "request_id", "end_utc", "attestations"}:
            raise ValueError("A GPU clearance needs the exact saved configuration and owner confirmations.")
        config_id, request_id = clean_id(data["config_id"]), clean_id(data["request_id"])
        with self.lock, closing(self.connect()) as db, db:
            row = db.execute("SELECT body FROM configs WHERE id=?", (config_id,)).fetchone()
            if row is None:
                raise ValueError("Save the GPU experiment configuration first.")
            config = validate_config(json.loads(row[0]), mock_enabled=self.mock_enabled)
            if config["device"] != "gpu":
                raise ValueError("Owner clearance applies only to an exact GPU configuration.")
            if db.execute("SELECT 1 FROM clearances WHERE request_id=?", (request_id,)).fetchone():
                raise ValueError("This GPU clearance request has already been issued.")
            receipt = make_receipt(self.root, config=config, config_id=config_id,
                                   request_id=request_id, run_id=uuid4().hex,
                                   end_utc=data["end_utc"], acknowledgments=data["attestations"],
                                   now=utc_value(os.environ["YGG_TEST_LAB_SYNTHETIC_NOW"])
                                   if self.synthetic_gpu else None)
            db.execute("INSERT INTO clearances VALUES (?,?,?,?,?,0)",
                       (receipt["id"], receipt["run_id"], request_id, config_id, json.dumps(receipt)))
        return {key: value for key, value in receipt.items() if key != "signature"}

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
            receipt = None
            if config["device"] == "gpu":
                if "clearance_id" not in data:
                    raise ValueError("GPU clearance is required before Start.")
                clearance_id = clean_id(data.get("clearance_id"))
                clearance = db.execute("SELECT body,used FROM clearances WHERE id=?", (clearance_id,)).fetchone()
                if clearance is None or clearance["used"]:
                    raise ValueError("GPU clearance is unavailable or was already used.")
                receipt = json.loads(clearance["body"])
                verify_receipt(self.root, receipt, config=config, run_id=receipt["run_id"],
                               request_id=request_id,
                               now=utc_value(os.environ["YGG_TEST_LAB_SYNTHETIC_NOW"])
                               if self.synthetic_gpu else None)
                if receipt["config_id"] != config_id:
                    raise ValueError("GPU clearance belongs to a different saved configuration.")
                if not self.synthetic_gpu:
                    try:
                        stable_gpu_baseline()
                    except RuntimeError as exc:
                        raise ValueError(f"GPU Start refused: {exc}") from exc
            elif set(data) != {"config_id", "request_id"}:
                raise ValueError("CPU and mock experiments do not accept GPU clearance data.")
            if config["device"] != "mock" and not self.synthetic_gpu:
                inventory = Ollama().status()
                if not inventory["reachable"]:
                    raise ValueError("Local Ollama is unavailable. Start Ollama, then retry Test Lab.")
                if config["model"] not in inventory["models"]:
                    raise ValueError("The selected model is not installed locally. No model will be downloaded.")
            identifier = receipt["run_id"] if receipt else uuid4().hex
            directory = self.root / "runs" / identifier
            directory.mkdir()
            (directory / "config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
            if receipt:
                (directory / "clearance.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
                (directory / "clearance_receipt.json").write_text(json.dumps(
                    {key: value for key, value in receipt.items() if key != "signature"}, indent=2) + "\n",
                    encoding="utf-8")
                db.execute("UPDATE clearances SET used=1 WHERE id=? AND used=0", (receipt["id"],))
            now = datetime.now(timezone.utc).isoformat()
            db.execute("INSERT INTO runs VALUES (?,?,?,?,?)", (identifier, request_id, config_id, now, "running"))
            # The worker independently verifies the consumed receipt. Publish
            # both records before it starts; waiting for ready inside an open
            # SQLite transaction would make this run invisible to that check.
            db.commit()
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            worker_env = os.environ.copy()
            worker_env["YGG_TEST_LAB_ROOT"] = str(self.root.resolve())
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
                raise ValueError(message) from exc
            self.active = identifier
            ready = directory / "worker-ready"
            deadline = time.monotonic() + (15 if receipt else 3)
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
                raise ValueError(message)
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
        temporary.replace(path)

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

    def export(self, identifier, item):
        identifier = clean_id(identifier)
        parts = item.split("/")
        if len(parts) == 1 and parts[0] in RUN_FILES:
            path = self.root / "runs" / identifier / parts[0]
        elif len(parts) == 2 and re.fullmatch(r"arm-[1-4]", parts[0]) and parts[1] in ARM_FILES:
            path = self.root / "runs" / identifier / parts[0] / parts[1]
        else:
            raise ValueError("Unsupported Test Lab export.")
        if not path.is_file():
            raise ValueError("That result is not available yet.")
        return path
