"""Mock-authorized owner player sessions over immutable resident revisions."""
from __future__ import annotations
import uuid
from pathlib import Path
from .adapter import AdapterError, ExecutionAdapterV1

class MockPlayerAuthorization:
    def __init__(self,allowed=True):self.allowed=allowed
    def authorize(self,owner_id,world_id,project_id,revision_id):
        if not self.allowed:raise AdapterError("forbidden","Owner gameplay grant denied")
        return True

class MockGameSharing:
    """Synthetic world-scoped publication registry for immutable revisions."""
    def __init__(self):self._published={}
    def publish(self,world_id,resident_id,project_id,revision_id):
        key=(world_id,project_id,revision_id)
        self._published[key]=resident_id
        return {"published":True,"world_id":world_id,"project_id":project_id,"revision_id":revision_id}
    def contains(self,world_id,project_id,revision_id):
        return (world_id,project_id,revision_id) in self._published
    def list(self,world_id):
        return [{"world_id":world,"project_id":project,"revision_id":revision,"resident_id":resident}
                for (world,project,revision),resident in self._published.items() if world==world_id]

class OwnerGameBridgeV1:
    """Each player session gets a disposable environment populated from a revision."""
    def __init__(self,source:ExecutionAdapterV1,root:Path,runtime,authorization:MockPlayerAuthorization,
                 sharing:MockGameSharing|None=None):
        self.source,self.root,self.runtime,self.authorization=source,Path(root),runtime,authorization
        self.sharing=sharing or MockGameSharing();self.sessions={}
    def _context(self,ctx):
        return self.source.context("player-"+uuid.uuid4().hex,ctx.runtime_incarnation)
    def publish(self,ctx,project_id,revision_id):
        self.source._check(ctx)
        self.source._revision(project_id,revision_id)
        return self.sharing.publish(ctx.world_id,ctx.resident_id,project_id,revision_id)
    def shared_games(self,ctx):
        self.source._check(ctx)
        published=self.sharing.list(ctx.world_id);games=[]
        projects={project["id"]:project["name"] for project in self.source.list_projects(ctx)["projects"]}
        for entry in published:
            if entry["project_id"] not in projects:continue
            try:
                revisions=self.source.list_revisions(self._context(ctx),entry["project_id"])["revisions"]
            except AdapterError:
                continue
            revision=next((item for item in revisions if item["id"]==entry["revision_id"]),None)
            if revision:
                games.append({"project_id":entry["project_id"],"name":projects[entry["project_id"]],
                              "revision_id":revision["id"],"created_utc":revision["created_utc"]})
        return {"games":games[:64]}
    def start(self,ctx,project_id,revision_id,owner_id):
        if not self.sharing.contains(ctx.world_id,project_id,revision_id):
            raise AdapterError("not_shared","This project revision is not published for owner play")
        self.authorization.authorize(owner_id,ctx.world_id,project_id,revision_id)
        files=self.source._revision(project_id,revision_id)
        session=uuid.uuid4().hex; env=ExecutionAdapterV1.create_environment(self.root,ctx.installation_id,ctx.world_id,"owner-"+owner_id,self.runtime,disposable=True,request_id="player-"+session)
        env.bind_runtime_incarnation(ctx.runtime_incarnation)
        project=env.create_project(env.context(),"shared-game")["project_id"]
        for path,body in files.items():env.write_file(env.context(),project,path,body.decode("utf-8"))
        self.sessions[session]=(env,project,owner_id,revision_id)
        return {"session_id":session,"project_id":project_id,"revision_id":revision_id,"state":"ready"}
    def run(self,session_id,entry="main.py"):
        env,project,_,_=self._session(session_id);return env.execute(env.context(),project,entry,wait_kind="owner_interaction")
    def input(self,session_id,execution_id,text):
        env,_,_,_=self._session(session_id);return env.supply_input(env.context(),execution_id,text)
    def output(self,session_id,execution_id,after=0,budget=2048):
        env,_,_,_=self._session(session_id); raw=env.read_output(env.context(),execution_id,after=after,budget=max(1024,min(4096,budget)))
        # Player grant receives stdout and input prompts only; stderr/tracebacks remain author-only.
        events=[e for e in raw["events"] if e["stream"]=="stdout"]
        return {"execution_id":execution_id,"events":events,"next":raw["next"],"more":raw["more"]}
    def save(self,session_id,execution_id,path):
        env,project,_,_=self._session(session_id);state=env.inspect_execution(env.context(),execution_id)["state"]
        if state!="completed":raise AdapterError("program_state","Player game state is saved after the game writes its save file and exits")
        # Persist a game-authored file as a player-local revision, never in the author environment.
        receipt=env.save_program_state(env.context(),project,path)
        return {"saved":True,"path":path,"session_id":session_id,"state":state,
                "kind":receipt["kind"],"revision_id":receipt["revision_id"],
                "project_hash":env.project_hash(project)}
    def resume(self,session_id,entry,state_path):
        env,project,_,_=self._session(session_id);return env.resume_program_state(env.context(),project,entry,state_path)
    def end(self,session_id):
        env,_,_,_=self._session(session_id);env.destroy_disposable_environment();del self.sessions[session_id];return {"ended":True,"session_id":session_id}
    def _session(self,session_id):
        if session_id not in self.sessions:raise AdapterError("not_found","Player session does not exist")
        return self.sessions[session_id]
