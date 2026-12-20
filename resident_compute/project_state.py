"""Versioned, factual project continuity observations for future MIMIR adapters."""
from __future__ import annotations
import json
import uuid
from .adapter import AdapterError, _now


class ProjectStateV1:
    contract_version = 1

    def __init__(self, adapter, bridge=None):
        self.adapter, self.bridge = adapter, bridge

    def abandon(self, ctx, project_id):
        return self.adapter.mark_project_abandoned(ctx, project_id)

    def record_objective(self, ctx, project_id, text, *, status="open", objective_id=None):
        """Create or update one explicitly resident-authored project objective."""
        self.adapter._check(ctx)
        with self.adapter.lock:
            self.adapter._project(project_id)
        if (not isinstance(text, str) or not text.strip() or len(text) > 280
                or "\x00" in text or status not in {"open", "completed", "abandoned"}):
            raise AdapterError("invalid_objective", "Objective text or status is invalid")
        if objective_id is not None and (not isinstance(objective_id, str) or len(objective_id) > 80):
            raise AdapterError("invalid_objective", "Objective ID is invalid")
        if self.bridge is None:
            raise AdapterError("unsupported", "Resident-authored project objectives require the bridge")
        key = self.bridge._scope + "/objectives/" + project_id
        with self.bridge._state_lock, self.bridge._state:
            row = self.bridge._state.execute("SELECT value FROM bridge_state WHERE key=?", (key,)).fetchone()
            objectives = json.loads(row[0]) if row else []
            existing = next((item for item in objectives if item["id"] == objective_id), None) if objective_id else None
            if objective_id and existing is None:
                raise AdapterError("not_found", "Project objective does not exist")
            now = _now()
            if existing:
                existing.update({"text": text.strip(), "status": status, "updated_utc": now,
                                 "updated_by": ctx.resident_id, "request_id": ctx.request_id,
                                 "operation_id": "bridge-" + ctx.request_id,
                                 "runtime_incarnation": ctx.runtime_incarnation})
                result = dict(existing)
            else:
                if len(objectives) >= 32:
                    raise AdapterError("storage_limit", "Project objective history is full")
                result = {"id": uuid.uuid4().hex, "text": text.strip(), "status": status,
                          "created_utc": now, "updated_utc": now, "authored_by": ctx.resident_id,
                          "updated_by": ctx.resident_id, "request_id": ctx.request_id,
                          "operation_id": "bridge-" + ctx.request_id,
                          "runtime_incarnation": ctx.runtime_incarnation}
                objectives.append(result)
            self.bridge._state.execute("INSERT OR REPLACE INTO bridge_state VALUES (?,?)",
                (key, json.dumps(objectives, ensure_ascii=False, separators=(",", ":"))))
        return {"contract": "ProjectObjectiveV1", "contract_version": 1,
                "project_id": project_id, "objective": dict(result)}

    def read(self, ctx, project_id):
        self.adapter._check(ctx)
        with self.adapter.lock:
            project = dict(self.adapter._project(project_id))
            files = self.adapter._list_files(project_id)
            revisions = [dict(row) for row in self.adapter.db.execute(
                "SELECT id,created_utc,label,sha256 FROM revisions WHERE project_id=? ORDER BY created_utc,id LIMIT 64",
                (project_id,))]
            executions = []
            for row in self.adapter.db.execute(
                    "SELECT e.id,e.entry,e.started_utc,e.ended_utc,e.state,e.output,s.project_sha256 "
                    "FROM executions e LEFT JOIN execution_sources s ON s.execution_id=e.id "
                    "WHERE e.project_id=? ORDER BY e.started_utc,e.id LIMIT 64", (project_id,)):
                item = {"execution_id":row["id"],"entry":row["entry"],"started_utc":row["started_utc"],
                        "ended_utc":row["ended_utc"],"state":row["state"],
                        "project_sha256":row["project_sha256"]}
                errors=[]
                for event in json.loads(row["output"] or "[]"):
                    if event.get("stream")=="stderr":errors.append(event.get("text",""))
                if errors:item["error_excerpt"]="".join(errors)[-1200:]
                item["completed_successfully"] = row["state"] == "completed"
                executions.append(item)
            last_successful = next((run for run in reversed(executions) if run["completed_successfully"]),None)
            if last_successful:
                matching = next((revision for revision in revisions
                                 if revision["sha256"] == last_successful["project_sha256"]),None)
                last_successful = {**last_successful,"matching_revision_id":matching["id"] if matching else None}
            saved_states=[]
            revision_by_id={row["id"]:row for row in revisions}
            for row in self.adapter.db.execute("SELECT request_id,response FROM operations ORDER BY rowid DESC LIMIT 512"):
                try: receipt=json.loads(row["response"])
                except (ValueError,TypeError):continue
                if receipt.get("operation")=="save_program_state" and receipt.get("project_id")==project_id:
                    rev=revision_by_id.get(receipt.get("revision_id"),{})
                    saved_states.append({"path":receipt.get("path"),"revision_id":receipt.get("revision_id"),
                        "created_utc":rev.get("created_utc"),"source":{"operation_id":receipt.get("operation_id"),
                        "request_id":row["request_id"]}})
                    if len(saved_states)>=32:break
            activity=[dict(row) for row in self.adapter.db.execute(
                "SELECT event_id,kind,recorded_utc,request_id,resident_id,runtime_incarnation,project_sha256 "
                "FROM project_activity WHERE project_id=? ORDER BY recorded_utc,event_id LIMIT 64",(project_id,))]
            status="abandoned" if activity and activity[-1]["kind"]=="abandoned" else "open"
            purpose=None
            objectives=[]
            if self.bridge is not None:
                scope=self.bridge._scope+"/purpose/"+project_id
                with self.bridge._state_lock:
                    row=self.bridge._state.execute("SELECT value FROM bridge_state WHERE key=?",(scope,)).fetchone()
                    objective_row=self.bridge._state.execute("SELECT value FROM bridge_state WHERE key=?",
                        (self.bridge._scope+"/objectives/"+project_id,)).fetchone()
                if row:purpose={"text":row[0],"authored_by":ctx.resident_id,
                    "source":{"bridge_scope":self.bridge._scope,"project_id":project_id}}
                if objective_row:
                    objectives=json.loads(objective_row[0])
            last_edited=max(files,key=lambda f:f["modified_utc"],default=None)
            return {"contract":"ProjectStateV1","contract_version":1,
                "project":{"id":project["id"],"name":project["name"],"created_utc":project["created_utc"],
                           "status":status,"source":{"table":"projects","id":project_id}},
                "resident_authored_purpose":purpose,
                "files":[{**file,"source":{"table":"files","project_id":project_id,"path":file["path"]}}
                         for file in files],
                "revisions":revisions,"execution_attempts":executions,
                "resident_authored_objectives":objectives,
                "last_edited_file":({"path":last_edited["path"],"modified_utc":last_edited["modified_utc"],
                    "sha256":last_edited["sha256"]} if last_edited else None),
                "last_successful_execution":last_successful,
                "game_authored_saves":saved_states,"lifecycle_events":activity,
                "source_project_sha256":self.adapter.project_hash(project_id)}
