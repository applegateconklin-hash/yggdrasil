"""Owner-controlled disposable experiments, separate from every resident world."""

from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
from threading import Lock
from uuid import uuid4

from .cognitive import SWITCHES
from .inference import Ollama, permitted_model
from .store import FileLease


FIXTURES = ("fresh", "journals", "reading", "projects", "intentions_v2")
KINDS = ("mock", "cpu", "gpu")
RUN_FILES = frozenset({"status.json", "config.json", "report.md", "results.json", "sha256.json"})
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
        self.lock = Lock()
        self.process = None
        self.active = None
        (self.root / "runs").mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in {0, 1}:
                raise RuntimeError("Test Lab index schema is newer than this application.")
            db.executescript(SCHEMA)
            if version == 0:
                db.execute("PRAGMA user_version=1")

    def worker_busy(self):
        try:
            lease = FileLease(self.root / "worker.lock")
        except OSError:
            return True
        lease.close()
        return False

    def connect(self):
        db = sqlite3.connect(self.root / "lab.sqlite3", timeout=3)
        db.row_factory = sqlite3.Row
        return db

    def capabilities(self):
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
        return result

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
            if config["device"] == "gpu":
                raise ValueError("GPU Start is closed until a calendar clearance bridge is configured.")
            if config["device"] != "mock":
                inventory = Ollama().status()
                if not inventory["reachable"]:
                    raise ValueError("Local Ollama is unavailable. Start Ollama, then retry Test Lab.")
                if config["model"] not in inventory["models"]:
                    raise ValueError("The selected model is not installed locally. No model will be downloaded.")
            identifier = uuid4().hex
            directory = self.root / "runs" / identifier
            directory.mkdir()
            (directory / "config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
            now = datetime.now(timezone.utc).isoformat()
            db.execute("INSERT INTO runs VALUES (?,?,?,?,?)", (identifier, request_id, config_id, now, "running"))
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            worker_env = os.environ.copy()
            if self.mock_enabled:
                worker_env["YGG_TEST_LAB_MOCK"] = "1"
            with (directory / "worker.log").open("wb") as output:
                self.process = subprocess.Popen([sys.executable, "-m", "tools.test_lab_worker", str(directory)],
                                                cwd=self.project, stdout=output, stderr=subprocess.STDOUT,
                                                creationflags=flags, env=worker_env)
            self.active = identifier
            ready = directory / "worker-ready"
            deadline = time.monotonic() + 3
            while not ready.is_file() and self.process.poll() is None and time.monotonic() < deadline:
                time.sleep(.02)
            if not ready.is_file():
                raise RuntimeError("The Test Lab worker did not acquire its exclusive lease. See worker.log.")
        return {"id": identifier, "duplicate": False}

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
