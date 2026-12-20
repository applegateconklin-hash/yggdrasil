"""Bounded structured resident actions over ExecutionAdapterV1."""
from __future__ import annotations
import json, uuid, sqlite3, threading
from dataclasses import dataclass
from typing import Any
from .adapter import AdapterError, ExecutionAdapterV1
from .project_state import ProjectStateV1

@dataclass(frozen=True)
class Principal:
    installation_id: str
    world_id: str
    resident_id: str
    runtime_incarnation: str

class ResidentComputeBridgeV1:
    """Version-1 bridge; 06A adds explicitly authored project objectives."""
    contract_version=1
    ACTIONS=("computer_open","computer_close","computer_status","project_create","project_list","project_open","project_close","project_abandon","project_objective","project_facts","file_create","file_list","file_read","file_edit","file_rename","file_delete","revision_save","revision_compare","revision_restore","program_run","program_input","program_output","program_status","program_stop","program_suspend","program_resume","program_save","reference_search","reference_read")
    def __init__(self, adapter:ExecutionAdapterV1, principal:Principal, result_bytes=6000):
        self.adapter,self.principal=adapter,principal
        self.adapter.bind_runtime_incarnation(principal.runtime_incarnation)
        self.project_state=ProjectStateV1(adapter,self)
        self.result_bytes=max(512,min(result_bytes,12000))
        self._state_lock=threading.RLock()
        self._state=sqlite3.connect(str(adapter.path)+".bridge.sqlite3",check_same_thread=False)
        self._state.execute("PRAGMA journal_mode=WAL")
        self._state.execute("PRAGMA synchronous=FULL")
        self._state.execute("CREATE TABLE IF NOT EXISTS bridge_state (key TEXT PRIMARY KEY, value TEXT)")
        self._scope=principal.installation_id+"/"+principal.world_id+"/"+principal.resident_id+"/"+adapter.meta["environment_id"]
        saved=dict(self._state.execute("SELECT key,value FROM bridge_state WHERE key LIKE ?",(self._scope+"/%",)))
        self.active_project=saved.get(self._scope+"/project")
        self.current_file=saved.get(self._scope+"/file")
        self.last_execution=saved.get(self._scope+"/execution")
        self.output_cursor=int(saved.get(self._scope+"/output_cursor","0"))
        self.recent_stdout=saved.get(self._scope+"/recent_stdout","")
        self.recent_stderr=saved.get(self._scope+"/recent_stderr","")
        purpose_row=self._state.execute("SELECT value FROM bridge_state WHERE key=?",
            (self._scope+"/purpose/"+self.active_project,)).fetchone() if self.active_project else None
        self.active_purpose=purpose_row[0] if purpose_row else None
    def _persist(self):
        with self._state_lock,self._state:
            for key,value in (("project",self.active_project),("file",self.current_file),("execution",self.last_execution),
                              ("output_cursor",str(self.output_cursor)),("recent_stdout",self.recent_stdout),
                              ("recent_stderr",self.recent_stderr)):
                full=self._scope+"/"+key
                if value is None:self._state.execute("DELETE FROM bridge_state WHERE key=?",(full,))
                else:self._state.execute("INSERT OR REPLACE INTO bridge_state VALUES (?,?)",(full,value))
            purpose_key=self._scope+"/purpose/"+self.active_project if self.active_project else None
            if purpose_key and self.active_purpose is not None:
                self._state.execute("INSERT OR REPLACE INTO bridge_state VALUES (?,?)",(purpose_key,self.active_purpose))
    def close(self):
        self._persist(); self._state.close()
    def _ctx(self,request): return self.adapter.context(request,self.principal.runtime_incarnation)
    def _project(self,args):
        project=args.get("project_id",self.active_project)
        if not project: raise AdapterError("project_required","Open or select a project first")
        return project
    def _bound(self,value):
        raw=json.dumps(value,ensure_ascii=False,separators=(",",":"),default=str).encode()
        if len(raw)<=self.result_bytes:return value
        return {"truncated":True,"excerpt":raw[:self.result_bytes].decode("utf-8","ignore")}
    def observe(self):
        ctx=lambda:self._ctx("observe-"+uuid.uuid4().hex); projects=self.adapter.list_projects(ctx()).get("projects",[])
        files=[]; excerpt=None
        if self.active_project:
            files=self.adapter.list_files(ctx(),self.active_project).get("files",[])[:64]
            if self.current_file:
                try: excerpt=self.adapter.read_file(ctx(),self.active_project,self.current_file,start_line=1,end_line=24,budget=2400)
                except AdapterError as e: excerpt={"error":e.code}
        execution=None;pending_prompt=None;last_error=None
        if self.last_execution:
            try:
                execution=self.adapter.inspect_execution(ctx(),self.last_execution)
                page=self.adapter.read_output(ctx(),self.last_execution,after=self.output_cursor,budget=4096)
                self.output_cursor=page["next"]
                for event in page["events"]:
                    target="recent_stdout" if event["stream"]=="stdout" else "recent_stderr"
                    combined=getattr(self,target)+event["text"]
                    encoded=combined.encode("utf-8")[-2048:]
                    setattr(self,target,encoded.decode("utf-8","ignore"))
                if self.recent_stderr.strip():last_error=self.recent_stderr[-1200:]
                if execution["state"] in {"waiting_for_input","suspended"}:
                    pending_prompt=self.recent_stdout.rsplit("\n",1)[-1][-512:]
                self._persist()
            except AdapterError as e: execution={"error":e.code}
        project_work=None;project_sha256=None
        if self.active_project:
            try:
                facts=self.project_state.read(ctx(),self.active_project)
                project_work={"status":facts["project"]["status"],"last_edited_file":facts["last_edited_file"],
                    "last_successful_execution":facts["last_successful_execution"]}
                project_sha256=facts["source_project_sha256"]
            except AdapterError:pass
        return self._bound({"contract_version":1,"computer":self.adapter.capabilities(ctx()),"active_project_id":self.active_project,"project_purpose":self.active_purpose,"current_file":self.current_file,"current_project_sha256":project_sha256,"projects":projects[:16],"files":files[:32],"source_excerpt":excerpt,"execution":execution,"pending_input_prompt":pending_prompt,"recent_program_output":self.recent_stdout[-2048:],"last_execution_error":last_error,"project_work":project_work,"available_actions":self.ACTIONS,"documentation_topics":self.adapter.list_reference_topics(ctx()).get("topics",[])[:8]})
    def dispatch(self,action,args,request_id):
        ctx=self._ctx(request_id)
        try:
            if not isinstance(args,dict) or not isinstance(request_id,str) or not request_id or len(request_id)>80: raise AdapterError("invalid_request","Expected bounded request id and object arguments")
            project=lambda:self._project(args)
            if action=="computer_open": result=self.adapter.capabilities(ctx)
            elif action=="computer_close":
                if self.active_project:self.adapter.close_project(ctx,self.active_project)
                self.active_project=self.current_file=self.active_purpose=None; self._persist(); result={"closed":True}
            elif action=="computer_status": result=self.observe()
            elif action=="project_create":
                purpose=args.get("purpose")
                if purpose is not None and (not isinstance(purpose,str) or len(purpose)>500): raise AdapterError("invalid_purpose","Purpose must be resident-authored text up to 500 characters")
                result=self.adapter.create_project(ctx,args["name"]); self.active_project=result["project_id"]; self.current_file=None
                self.active_purpose=purpose; self._persist()
            elif action=="project_list": result=self.adapter.list_projects(ctx)
            elif action=="project_open":
                result=self.adapter.open_project(ctx,args["project_id"]); self.active_project=args["project_id"]; self.current_file=None
                purpose_row=self._state.execute("SELECT value FROM bridge_state WHERE key=?",(self._scope+"/purpose/"+self.active_project,)).fetchone()
                self.active_purpose=purpose_row[0] if purpose_row else None; self._persist()
            elif action=="project_abandon": result=self.project_state.abandon(ctx,project())
            elif action=="project_objective": result=self.project_state.record_objective(ctx,project(),args.get("text"),
                status=args.get("status","open"),objective_id=args.get("objective_id"))
            elif action=="project_facts": result=self.project_state.read(ctx,project())
            elif action=="project_close":
                result=self.adapter.close_project(ctx,args.get("project_id",project())); self.active_project=self.current_file=None; self._persist()
            elif action=="file_create": result=self.adapter.write_file(ctx,project(),args["path"],args.get("text","")); self.current_file=args["path"]; self._persist()
            elif action=="file_list": result=self.adapter.list_files(ctx,project())
            elif action=="file_read": result=self.adapter.read_file(ctx,project(),args["path"],start_line=args.get("start_line",1),end_line=args.get("end_line",args.get("start_line",1)+23),budget=args.get("budget",2400)); self.current_file=args["path"]; self._persist()
            elif action=="file_edit": result=self.adapter.edit_file(ctx,project(),args["path"],args["expected_sha256"],args["start_line"],args["end_line"],args["replacement"]); self.current_file=args["path"]; self._persist()
            elif action=="file_rename": result=self.adapter.rename_file(ctx,project(),args["source"],args["destination"])
            elif action=="file_delete": result=self.adapter.delete_file(ctx,project(),args["path"],args["expected_sha256"])
            elif action=="revision_save": result=self.adapter.save_revision(ctx,project(),args.get("label",""))
            elif action=="revision_compare": result=self.adapter.compare_revisions(ctx,project(),args["older_id"],args["newer_id"],path=args.get("path"))
            elif action=="revision_restore": result=self.adapter.restore_revision(ctx,project(),args["revision_id"],expected_current_sha256=args["expected_current_sha256"])
            elif action=="program_run":
                result=self.adapter.execute(ctx,project(),args.get("entry",self.current_file or "main.py"));self.last_execution=result["execution_id"]
                self.output_cursor=0;self.recent_stdout="";self.recent_stderr="";self._persist()
            elif action=="program_input": result=self.adapter.supply_input(ctx,args.get("execution_id",self.last_execution),args["text"])
            elif action=="program_output": result=self.adapter.read_output(ctx,args.get("execution_id",self.last_execution),after=args.get("after",0),budget=min(args.get("budget",2048),4096))
            elif action=="program_status": result=self.adapter.inspect_execution(ctx,args.get("execution_id",self.last_execution))
            elif action=="program_stop": result=self.adapter.terminate(ctx,args.get("execution_id",self.last_execution),actor="resident")
            elif action=="program_suspend": result=self.adapter.suspend_program(ctx,args.get("execution_id",self.last_execution))
            elif action=="program_resume": result=self.adapter.resume_suspended_program(ctx,args.get("execution_id",self.last_execution))
            elif action=="program_save": result=self.adapter.save_program_state(ctx,project(),args["path"])
            elif action=="reference_search": result=self.adapter.search_reference(ctx,args["query"])
            elif action=="reference_read": result=self.adapter.get_reference(ctx,args["topic"])
            else: raise AdapterError("unknown_action","Action is not supported")
            receipt={"contract_version":1,"operation_id":"bridge-"+request_id,"request_id":request_id,"action":action,"ok":True,"result":result}
        except (AdapterError,KeyError,TypeError,ValueError) as e:
            receipt={"contract_version":1,"operation_id":"bridge-"+str(request_id)[:80],"request_id":request_id,"action":action,"ok":False,"error":{"code":getattr(e,"code","invalid_arguments"),"message":str(e)[:240]}}
        return self._bound(receipt)
