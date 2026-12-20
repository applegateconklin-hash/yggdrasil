"""Simulation-owned computer gateway for a single synthetic resident identity."""
from __future__ import annotations

from pathlib import Path
import sqlite3
import uuid

from resident_compute.adapter import ExecutionAdapterV1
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

    def _allowed_operations(self):
        actions = set(ResidentComputeBridgeV1.ACTIONS)
        if not self.projects_enabled:
            actions -= {"project_create", "project_list", "project_open", "project_close", "project_abandon",
                        "project_facts", "file_create", "file_list", "file_read", "file_edit", "file_rename",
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

    def close(self):
        self.bridge.close()
        self.adapter.close_environment()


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
    """Explicit synthetic owner-play gateway; authorization provider is mock-only."""
    contract_version = 1

    def __init__(self, adapter, runtime, root, runtime_incarnation, *, authorization=None, sharing=None,
                 admission=None):
        self.adapter = adapter
        self.runtime = runtime
        self.runtime_incarnation = runtime_incarnation
        self.admission = admission
        self.authorization = authorization or MockPlayerAuthorization(allowed=False)
        self.sharing = sharing or PersistentMockGameSharing(Path(root) / "published-games.sqlite3")
        self.bridge = OwnerGameBridgeV1(adapter, Path(root) / "owner-sessions", runtime,
                                        self.authorization, self.sharing)

    def _ctx(self, request_id):
        return self.adapter.context(request_id, self.runtime_incarnation)

    def publish(self, request_id, project_id, revision_id):
        return self.bridge.publish(self._ctx(request_id), project_id, revision_id)

    def shared_games(self, request_id):
        return self.bridge.shared_games(self._ctx(request_id))

    def start(self, request_id, project_id, revision_id, synthetic_owner_id):
        if self.runtime is None or not self.runtime.available():
            raise RuntimeError("Sandbox unavailable; owner gameplay cannot start without genuine CPython-WASI.")
        return self.bridge.start(self._ctx(request_id), project_id, revision_id, synthetic_owner_id)

    def run(self, session_id, entry="main.py"):
        if self.admission is not None:
            environment, _, owner_id, _ = self.bridge._session(session_id)
            environment.configure_admission(
                self.admission, installation_id=self.adapter.meta["installation_id"],
                world_id=self.adapter.meta["world_id"], resident_id="owner-" + owner_id,
                runtime_incarnation=self.runtime_incarnation)
        return self.bridge.run(session_id, entry)

    def input(self, session_id, execution_id, text):
        return self.bridge.input(session_id, execution_id, text)

    def status(self, session_id, execution_id, request_id="owner-status"):
        environment, _, _, _ = self.bridge._session(session_id)
        return environment.inspect_execution(environment.context(request_id), execution_id)

    def output(self, session_id, execution_id, after=0, budget=2048):
        return self.bridge.output(session_id, execution_id, after=after, budget=budget)

    def save(self, session_id, execution_id, path):
        return self.bridge.save(session_id, execution_id, path)

    def resume(self, session_id, entry, state_path):
        return self.bridge.resume(session_id, entry, state_path)

    def end(self, session_id):
        return self.bridge.end(session_id)

    def close(self):
        for session_id in list(self.bridge.sessions):
            self.bridge.end(session_id)
        self.sharing.close()
