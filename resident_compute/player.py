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

class OwnerGameBridgeV1:
    """Each player session gets a disposable environment populated from a revision."""
    def __init__(self,source:ExecutionAdapterV1,root:Path,runtime,authorization:MockPlayerAuthorization):
        self.source,self.root,self.runtime,self.authorization=source,Path(root),runtime,authorization;self.sessions={}
    def _context(self,ctx):
        return self.source.context("player-"+uuid.uuid4().hex,ctx.runtime_incarnation)
    def shared_games(self,ctx):
        games=[]
        for project in self.source.list_projects(self._context(ctx))["projects"]:
            revisions=self.source.list_revisions(self._context(ctx),project["id"])["revisions"]
            for revision in revisions:games.append({"project_id":project["id"],"name":project["name"],"revision_id":revision["id"],"created_utc":revision["created_utc"]})
        return {"games":games[:64]}
    def start(self,ctx,project_id,revision_id,owner_id):
        self.authorization.authorize(owner_id,ctx.world_id,project_id,revision_id)
        files=self.source._revision(project_id,revision_id)
        session=uuid.uuid4().hex; env=ExecutionAdapterV1.create_environment(self.root,ctx.installation_id,ctx.world_id,"owner-"+owner_id,self.runtime,disposable=True,request_id="player-"+session)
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
