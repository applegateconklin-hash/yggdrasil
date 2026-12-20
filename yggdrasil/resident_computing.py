"""Simulation-owned computer gateway for a single synthetic resident identity."""
from __future__ import annotations

from pathlib import Path
import sqlite3
import uuid

from resident_compute.adapter import AdapterError, ExecutionAdapterV1
from resident_compute.bridge import Principal, ResidentComputeBridgeV1
from resident_compute.player import MockPlayerAuthorization, OwnerGameBridgeV1
from resident_compute.runtime import Limits, WasiRuntime


class GinnungagapComputerGatewayV1:
    """Narrow adapter boundary; identity always comes from the selected Store."""
    contract_version = 1

    def __init__(self, store, installation_id: str, runtime_incarnation: str, *, runtime=None,
                 limits=None, result_bytes=6000, execution_allowed=False, configuration=None,
                 admission=None):
        self.installation_id = installation_id
        self.world_id = store.world_id
        self.resident_id = store.resident_id
        self.runtime_incarnation = runtime_incarnation
        configuration = configuration or {}
        permissions = configuration.get("creative_permissions", {})
        self.projects_enabled = permissions.get("projects", True)
        self.programming_enabled = configuration.get("programming_enabled", True)
        self.documentation_enabled = configuration.get("documentation_access", True)
        root = Path(store.path).resolve().parent / "resident-computing"
        root.mkdir(parents=True, exist_ok=True)
        limits = limits or Limits()
        if isinstance(runtime, WasiRuntime):
            # Runtime objects carry host-enforced Wasmtime limits and an active
            # process counter. Give each world a private runtime view so its
            # persisted resource configuration is effective without changing
            # limits or accounting for another world sharing the asset paths.
            runtime = WasiRuntime(runtime.wasmtime, runtime.python_wasm, runtime.python_lib, limits)
        request_id = "ginnungagap-environment-v1"
        self.adapter = ExecutionAdapterV1.create_environment(
            root, installation_id, self.world_id, self.resident_id, runtime=runtime,
            limits=limits, disposable=False, request_id=request_id, runtime_incarnation=None)
        self.admission = admission
        if admission is not None:
            self.adapter.configure_admission(admission, installation_id=installation_id, world_id=self.world_id,
                                             resident_id=self.resident_id, runtime_incarnation=runtime_incarnation)
        self.bridge = ResidentComputeBridgeV1(
            self.adapter, Principal(installation_id, self.world_id, self.resident_id, runtime_incarnation),
            result_bytes=result_bytes)
        self.execution_enabled = bool(execution_allowed and runtime and runtime.available())
        self.owner_authorization = OwnerSessionAuthorization()
        owner_root = root / "owner-play"
        self.owner_games = GinnungagapOwnerGameGatewayV1(self.adapter, runtime, owner_root,
            runtime_incarnation, authorization=self.owner_authorization,
            sharing=PersistentMockGameSharing(owner_root / "published-games.sqlite3"),
            admission=admission, execution_enabled=self.execution_enabled)

    def inspect(self):
        state = self.bridge.observe()
        state["available_actions"] = sorted(self._allowed_operations())
        state["documentation_enabled"] = self.documentation_enabled
        if self.bridge.active_project:
            ctx = self.adapter.context("continuity-" + uuid.uuid4().hex, self.runtime_incarnation)
            facts = self.bridge.project_state.read(ctx, self.bridge.active_project)
            revisions = facts["revisions"]
            current_revision = next((item["id"] for item in revisions
                                     if item["sha256"] == facts["source_project_sha256"]), None)
            state["project_continuity"] = {
                "contract": "ProjectStateV1", "project_id": facts["project"]["id"],
                "project_status": facts["project"]["status"],
                "resident_authored_purpose": facts["resident_authored_purpose"],
                "last_edited_file": facts["last_edited_file"],
                "current_revision_id": current_revision,
                "last_successful_execution": facts["last_successful_execution"],
                "recent_execution_results": [{key: value for key, value in item.items()
                    if key in {"execution_id", "entry", "state", "completed_successfully", "error_excerpt"}}
                    for item in facts["execution_attempts"][-4:]],
                "saved_progress": facts["game_authored_saves"][-8:],
                "recent_lifecycle": facts["lifecycle_events"][-8:],
                "previous_revisions": revisions[-8:],
                "project_sha256": facts["source_project_sha256"]}
        return {"contract_version": 1, "world_id": self.world_id,
                "resident_id": self.resident_id, "environment_id": self.adapter.meta["environment_id"],
                "runtime_incarnation": self.runtime_incarnation,
                "execution_enabled": self.execution_enabled, "state": state}

    def summary(self):
        """Return a small at-a-glance projection for ordinary observations."""
        if self.bridge.active_project:
            ctx = self.adapter.context("summary-" + uuid.uuid4().hex, self.runtime_incarnation)
            project = self.adapter._project(self.bridge.active_project)
            files = self.adapter._list_files(self.bridge.active_project)
            execution = None
            if self.bridge.last_execution:
                try:
                    execution = self.adapter.inspect_execution(ctx, self.bridge.last_execution)
                except Exception:
                    execution = {"state": "unavailable"}
            return {"contract_version": 1, "world_id": self.world_id, "resident_id": self.resident_id,
                    "environment_id": self.adapter.meta["environment_id"],
                    "programming_enabled": self.programming_enabled,
                    "execution_enabled": self.execution_enabled,
                    "documentation_enabled": self.documentation_enabled,
                    "project": {"id": project["id"], "name": project["name"], "file_count": len(files),
                                "last_edited_file": self.bridge.current_file},
                    "execution": ({"id": execution["execution_id"], "state": execution["state"]}
                                  if execution else None)}
        return {"contract_version": 1, "world_id": self.world_id, "resident_id": self.resident_id,
                "environment_id": self.adapter.meta["environment_id"],
                "programming_enabled": self.programming_enabled, "execution_enabled": self.execution_enabled,
                "documentation_enabled": self.documentation_enabled, "project": None, "execution": None}

    def continuity_observation(self):
        """Return a compact factual project projection for a resident model frame."""
        ctx = self.adapter.context("continuity-observation-" + uuid.uuid4().hex, self.runtime_incarnation)
        bridge_state = self.bridge.observe()
        with self.adapter.lock:
            rows = [dict(row) for row in self.adapter.db.execute(
                "SELECT * FROM projects ORDER BY created_utc DESC,id DESC LIMIT 3")]
            purposes = {}
            statuses = {}
            for row in rows:
                project_id = row["id"]
                purpose_row = self.bridge._state.execute(
                    "SELECT value FROM bridge_state WHERE key=?",
                    (self.bridge._scope + "/purpose/" + project_id,)).fetchone()
                purposes[project_id] = purpose_row[0][:180] if purpose_row else None
                activity = self.adapter.db.execute(
                    "SELECT kind FROM project_activity WHERE project_id=? ORDER BY recorded_utc DESC,event_id DESC LIMIT 1",
                    (project_id,)).fetchone()
                statuses[project_id] = "abandoned" if activity and activity["kind"] == "abandoned" else (
                    "closed" if row["closed"] else "open")
        recent_projects = [{"id": row["id"], "name": row["name"],
                            "status": statuses[row["id"]], "authored_purpose": purposes[row["id"]]}
                           for row in rows]
        active_id = self.bridge.active_project
        if not active_id:
            return {"contract": "ProjectContinuityObservationV1", "contract_version": 1, "active_project": None,
                    "recent_projects": recent_projects}
        facts = self.bridge.project_state.read(ctx, active_id)
        revisions = facts["revisions"]
        current_revision = next((item["id"] for item in reversed(revisions)
                                 if item["sha256"] == facts["source_project_sha256"]), None)
        successful = facts["last_successful_execution"]
        outstanding_objectives = [{"id": item["id"], "text": item["text"][:160],
                                   "updated_utc": item["updated_utc"]}
                                  for item in facts["resident_authored_objectives"]
                                  if item["status"] == "open"][-4:]
        attempts = facts["execution_attempts"][-2:]
        relevant_error = next(({"execution_id": item["execution_id"],
                                "excerpt": item["error_excerpt"][-220:]}
                               for item in reversed(facts["execution_attempts"])
                               if item.get("error_excerpt")), None)
        recent_attempts = [{"execution_id": item["execution_id"], "entry": item["entry"],
                            "state": item["state"], "completed_successfully": item["completed_successfully"],
                            **({"error_excerpt": item["error_excerpt"][-220:]}
                               if item.get("error_excerpt") else {})} for item in attempts]
        if relevant_error and any(item["execution_id"] == relevant_error["execution_id"]
                                  for item in recent_attempts):
            relevant_error = None
        pending_input = bridge_state.get("pending_input_prompt")
        waiting_attempt = next((item for item in reversed(facts["execution_attempts"])
                                if item["state"] == "waiting_for_input"), None)
        if waiting_attempt:
            try:
                execution_id = waiting_attempt["execution_id"]
                run = self.adapter.inspect_execution(ctx, execution_id)
                if run["state"] == "waiting_for_input":
                    page = self.adapter.read_output(ctx, execution_id, after=0, budget=1024)
                    stdout = "".join(event["text"] for event in page["events"]
                                     if event["stream"] == "stdout")
                    pending_input = (stdout or self.bridge.recent_stdout).rsplit("\n", 1)[-1][-120:]
            except Exception:
                pass
        purpose = facts["resident_authored_purpose"]
        return {"contract": "ProjectContinuityObservationV1", "contract_version": 1,
            "active_project": {"id": facts["project"]["id"], "name": facts["project"]["name"],
                "status": facts["project"]["status"],
                "authored_purpose": purpose["text"][:180] if purpose else None},
            "last_edited_file": (facts["last_edited_file"]["path"] if facts["last_edited_file"] else None),
            "current_revision_id": current_revision,
            "last_successful_revision_id": successful.get("matching_revision_id") if successful else None,
            "outstanding_objectives": outstanding_objectives,
            "recent_execution_results": recent_attempts,
            "relevant_error": relevant_error,
            "pending_input": pending_input,
            "saved_progress": [{"path": item["path"], "revision_id": item["revision_id"]}
                               for item in facts["game_authored_saves"][-2:]],
            "previous_revisions": [{"id": item["id"], "label": item["label"], "sha256": item["sha256"][:16]}
                                   for item in revisions[-2:]],
            "recent_projects": [item for item in recent_projects if item["id"] != active_id]}

    def _allowed_operations(self):
        actions = set(ResidentComputeBridgeV1.ACTIONS)
        if not self.projects_enabled:
            actions -= {"project_create", "project_list", "project_open", "project_close", "project_abandon",
                        "project_objective", "project_facts", "file_create", "file_list", "file_read", "file_edit", "file_rename",
                        "file_delete", "revision_save", "revision_compare", "revision_restore"}
        if not self.programming_enabled:
            actions -= {"program_run", "program_input", "program_output", "program_status", "program_stop",
                        "program_suspend", "program_resume", "program_save"}
        if not self.documentation_enabled:
            actions -= {"reference_search", "reference_read"}
        return actions

    def dispatch(self, operation, arguments, request_id):
        if not isinstance(operation, str) or len(operation) > 40:
            return {"error": {"code": "invalid_operation", "message": "Choose a supported computer operation."}}
        if not isinstance(arguments, dict):
            return {"error": {"code": "invalid_arguments", "message": "Computer arguments must be an object."}}
        if operation in {"program_run", "program_resume"} and not self.execution_enabled:
            return {"error": {"code": "sandbox_unavailable",
                               "message": "Python execution is unavailable because no verified WASI runtime is attached."}}
        allowed = self._allowed_operations()
        if operation not in allowed:
            return {"error": {"code": "unsupported_operation", "message": "That computer operation is not supported."}}
        return self.bridge.dispatch(operation, arguments, request_id)

    def owner_action(self, owner_id, operation, arguments, request_id):
        """Application-only route; caller must pass its verified session controller ID."""
        if not isinstance(owner_id, str) or not 8 <= len(owner_id) <= 80:
            raise AdapterError("forbidden", "An authenticated owner session is required")
        if not isinstance(arguments, dict) or len(arguments) > 12:
            raise AdapterError("invalid_arguments", "Owner computing arguments are invalid")
        if not isinstance(request_id, str) or not 1 <= len(request_id) <= 80:
            raise AdapterError("invalid_request", "Owner request identity is invalid")
        self.owner_authorization.grant(owner_id)
        if operation == "summary":
            return {"world_id": self.world_id, "resident_id": self.resident_id,
                "environment_id": self.adapter.meta["environment_id"],
                "runtime_incarnation": self.runtime_incarnation,
                "execution_enabled": self.execution_enabled,
                "active_project_id": self.bridge.active_project}
        ctx = self.adapter.context(request_id, self.runtime_incarnation)
        if operation == "inspect-projects":
            return self.adapter.list_projects(ctx)
        if operation == "inspect-project":
            return self.bridge.project_state.read(ctx, arguments.get("project_id"))
        if operation == "read-source":
            start = arguments.get("start_line", 1)
            end = arguments.get("end_line", start + 39 if type(start) is int else 40)
            if (type(start) is not int or type(end) is not int or start < 1
                    or end < start or end - start > 99):
                raise AdapterError("invalid_range", "Source excerpt line range is invalid")
            return self.adapter.read_file(ctx, arguments.get("project_id"), arguments.get("path"),
                                          start_line=start, end_line=end, budget=4096)
        if operation == "publish":
            return self.owner_games.publish(request_id, arguments.get("project_id"),
                                            arguments.get("revision_id"), owner_id)
        if operation == "games":
            return self.owner_games.shared_games(request_id, owner_id)
        if operation == "start":
            if not self.execution_enabled:
                raise AdapterError("sandbox_unavailable", "Owner gameplay is disabled outside an explicitly enabled disposable laboratory world")
            return self.owner_games.start(request_id, arguments.get("project_id"),
                arguments.get("revision_id"), owner_id)
        session_id = arguments.get("session_id")
        if operation == "run":
            return self.owner_games.run(session_id, owner_id, arguments.get("entry", "main.py"))
        if operation == "input":
            return self.owner_games.input(session_id, owner_id, arguments.get("execution_id"),
                                          arguments.get("text"))
        if operation == "output":
            return self.owner_games.output(session_id, owner_id, arguments.get("execution_id"),
                arguments.get("after", 0), arguments.get("budget", 2048))
        if operation == "status":
            return self.owner_games.status(session_id, owner_id, arguments.get("execution_id"), request_id)
        if operation == "save":
            return self.owner_games.save(session_id, owner_id, arguments.get("execution_id"),
                                         arguments.get("path"))
        if operation == "resume":
            if not self.execution_enabled:
                raise AdapterError("sandbox_unavailable", "Owner gameplay is disabled outside an explicitly enabled disposable laboratory world")
            return self.owner_games.resume(session_id, owner_id, arguments.get("entry"),
                                           arguments.get("state_path"))
        if operation == "end":
            return self.owner_games.end(session_id, owner_id)
        raise AdapterError("unsupported_operation", "Owner computing operation is not supported")

    def close(self):
        self.owner_games.close()
        self.bridge.close()
        self.adapter.close_environment()


class OwnerSessionAuthorization:
    """Allow only controller IDs granted by the authenticated HTTP session gate."""
    def __init__(self):
        self._owners = set()

    def grant(self, owner_id):
        if not isinstance(owner_id, str) or not 8 <= len(owner_id) <= 80:
            raise AdapterError("forbidden", "An authenticated owner session is required")
        self._owners.add(owner_id)

    def authorize(self, owner_id, world_id, project_id, revision_id):
        if owner_id not in self._owners:
            raise AdapterError("forbidden", "Owner gameplay requires an authenticated application session")
        return True


class PersistentMockGameSharing:
    """World-scoped mock publication ledger that survives disposable service restarts."""
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS published_games(world_id TEXT, project_id TEXT, "
                        "revision_id TEXT, resident_id TEXT, PRIMARY KEY(world_id,project_id,revision_id))")

    def publish(self, world_id, resident_id, project_id, revision_id):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO published_games VALUES(?,?,?,?)",
                            (world_id, project_id, revision_id, resident_id))
        return {"published": True, "world_id": world_id, "project_id": project_id, "revision_id": revision_id}

    def contains(self, world_id, project_id, revision_id):
        return self.db.execute("SELECT 1 FROM published_games WHERE world_id=? AND project_id=? AND revision_id=?",
                               (world_id, project_id, revision_id)).fetchone() is not None

    def list(self, world_id):
        return [{"world_id": row[0], "project_id": row[1], "revision_id": row[2], "resident_id": row[3]}
                for row in self.db.execute("SELECT world_id,project_id,revision_id,resident_id FROM published_games "
                                           "WHERE world_id=? ORDER BY project_id,revision_id", (world_id,))]

    def close(self):
        self.db.close()


class GinnungagapOwnerGameGatewayV1:
    """Owner gameplay over immutable resident revisions with player-scoped saves."""
    contract_version = 1

    def __init__(self, adapter, runtime, root, runtime_incarnation, *, authorization=None, sharing=None,
                 admission=None, execution_enabled=False):
        self.adapter = adapter
        self.runtime = runtime
        self.runtime_incarnation = runtime_incarnation
        self.admission = admission
        self.execution_enabled = bool(execution_enabled)
        self.authorization = authorization or MockPlayerAuthorization(allowed=False)
        self.sharing = sharing or PersistentMockGameSharing(Path(root) / "published-games.sqlite3")
        self.bridge = OwnerGameBridgeV1(adapter, Path(root) / "owner-sessions", runtime,
                                        self.authorization, self.sharing)

    def _ctx(self, request_id):
        return self.adapter.context(request_id, self.runtime_incarnation)

    def publish(self, request_id, project_id, revision_id, owner_id):
        self.authorization.authorize(owner_id, self.adapter.meta["world_id"], project_id, revision_id)
        return self.bridge.publish(self._ctx(request_id), project_id, revision_id)

    def shared_games(self, request_id, owner_id):
        self.authorization.authorize(owner_id, self.adapter.meta["world_id"], "", "")
        return self.bridge.shared_games(self._ctx(request_id))

    def start(self, request_id, project_id, revision_id, owner_id):
        self.authorization.authorize(owner_id, self.adapter.meta["world_id"], project_id, revision_id)
        if not self.execution_enabled or self.runtime is None or not self.runtime.available():
            raise RuntimeError("Sandbox unavailable; owner gameplay cannot start without genuine CPython-WASI.")
        return self.bridge.start(self._ctx(request_id), project_id, revision_id, owner_id)

    def _owned_session(self, session_id, owner_id):
        self.authorization.authorize(owner_id, self.adapter.meta["world_id"], "", "")
        session = self.bridge._session(session_id)
        if session[2] != owner_id:
            raise AdapterError("forbidden", "Owner gameplay session belongs to another owner")
        return session

    def run(self, session_id, owner_id, entry="main.py"):
        self._owned_session(session_id, owner_id)
        if self.admission is not None:
            environment, _, _, _ = self.bridge._session(session_id)
            environment.configure_admission(
                self.admission, installation_id=self.adapter.meta["installation_id"],
                world_id=self.adapter.meta["world_id"], resident_id="owner-" + owner_id,
                runtime_incarnation=self.runtime_incarnation)
        return self.bridge.run(session_id, entry)

    def input(self, session_id, owner_id, execution_id, text):
        self._owned_session(session_id, owner_id)
        return self.bridge.input(session_id, execution_id, text)

    def status(self, session_id, owner_id, execution_id, request_id="owner-status"):
        self._owned_session(session_id, owner_id)
        environment, _, _, _ = self.bridge._session(session_id)
        return environment.inspect_execution(environment.context(request_id), execution_id)

    def output(self, session_id, owner_id, execution_id, after=0, budget=2048):
        self._owned_session(session_id, owner_id)
        return self.bridge.output(session_id, execution_id, after=after, budget=budget)

    def save(self, session_id, owner_id, execution_id, path):
        self._owned_session(session_id, owner_id)
        return self.bridge.save(session_id, execution_id, path)

    def resume(self, session_id, owner_id, entry, state_path):
        self._owned_session(session_id, owner_id)
        return self.bridge.resume(session_id, entry, state_path)

    def end(self, session_id, owner_id):
        self._owned_session(session_id, owner_id)
        return self.bridge.end(session_id)

    def close(self):
        for session_id in list(self.bridge.sessions):
            self.bridge.end(session_id)
        self.sharing.close()
