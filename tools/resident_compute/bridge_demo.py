"""End-to-end synthetic resident authoring and isolated owner play proof."""
import json, tempfile, time, uuid
from pathlib import Path
from resident_compute import (ExecutionAdapterV1, Principal, ResidentComputeBridgeV1,
    WasiRuntime, OwnerGameBridgeV1, MockPlayerAuthorization)
ROOT=Path(__file__).resolve().parents[2]
ASSETS=ROOT/"resident_compute"/".runtime"
RUNTIME=WasiRuntime(ASSETS/"wasmtime/wasmtime-v51.0.2-x86_64-windows/wasmtime.exe",ASSETS/"python-wasi/python.wasm",ASSETS/"python-wasi/lib")

def wait(bridge,request,eid,wanted=None,timeout=12):
 end=time.monotonic()+timeout
 while time.monotonic()<end:
  state=bridge.dispatch("program_status",{"execution_id":eid},request+"-"+uuid.uuid4().hex)
  if not state["ok"]:raise RuntimeError(state)
  value=state["result"]["state"]
  if value==wanted or (wanted is None and value not in {"starting","running","waiting_for_input"}):return value
  time.sleep(.02)
 raise TimeoutError(eid)
def output(bridge,eid,request):
 result=bridge.dispatch("program_output",{"execution_id":eid},request+"-"+uuid.uuid4().hex)
 if not result["ok"]:raise RuntimeError(result)
 return "".join(event["text"] for event in result["result"]["events"])
def run(destination):
 if not RUNTIME.available():raise RuntimeError("Bootstrap pinned runtime first")
 events=[]
 with tempfile.TemporaryDirectory(prefix="ygg-05b-bridge-demo-") as temp:
  root=Path(temp); principal=Principal("synthetic-install","synthetic-world","resident-sol","runtime-incarnation-1")
  adapter=ExecutionAdapterV1.create_environment(root/"resident","synthetic-install","synthetic-world","resident-sol",RUNTIME)
  bridge=ResidentComputeBridgeV1(adapter,principal)
  try:
   events.append({"step":"discover","receipt":bridge.dispatch("computer_open",{},"discover")})
   project=bridge.dispatch("project_create",{"name":"Lantern Quest","purpose":"A short puzzle game authored for this demonstration"},"project")
   pid=project["result"]["project_id"];events.append({"step":"create_project","receipt":project})
   broken="print('LANTERN QUEST')\ncommand = input('> ')\nif command == 'cross' print('Victory')\n"
   created=bridge.dispatch("file_create",{"project_id":pid,"path":"main.py","text":broken},"file-create")
   eid=bridge.dispatch("program_run",{"project_id":pid,"entry":"main.py"},"run-syntax")["result"]["execution_id"]
   wait(bridge,"syntax",eid); diagnostic=output(bridge,eid,"syntax-output")
   assert "SyntaxError" in diagnostic,diagnostic;events.append({"step":"genuine_syntax_error","traceback":diagnostic[:1800]})
   fixed="print('LANTERN QUEST')\nsave = __import__('pathlib').Path('save.json')\nstate = {'won': False}\nif save.exists(): state.update(__import__('json').loads(save.read_text()))\nif state['won']: print('Progress restored. Type reset to replay.')\ncommand = input('> ').strip().lower()\nif command == 'reset': state = {'won': False}\nif command == 'cross':\n    state['won'] = True\n    print('Victory!')\nelse:\n    print('Try cross or reset.')\nsave.write_text(__import__('json').dumps(state))\n"
   old=bridge.dispatch("file_read",{"project_id":pid,"path":"main.py","start_line":1,"end_line":5},"read-broken")["result"]
   edit=bridge.dispatch("file_edit",{"project_id":pid,"path":"main.py","expected_sha256":old["sha256"],"start_line":3,"end_line":3,"replacement":"if command == 'cross':\n    print('Victory!')\n"},"fix-syntax")
   # Write a complete corrected program after the targeted fix to preserve indentation semantics.
   if not edit["ok"]:raise RuntimeError(edit)
   updated=bridge.dispatch("file_read",{"project_id":pid,"path":"main.py","start_line":1,"end_line":20},"read-fixed")["result"]
   complete=fixed
   bridge.dispatch("file_edit",{"project_id":pid,"path":"main.py","expected_sha256":updated["sha256"],"start_line":1,"end_line":updated["total_lines"],"replacement":complete},"complete-game")
   rev1=bridge.dispatch("revision_save",{"project_id":pid,"label":"working game"},"revision-1")["result"]["revision_id"]
   eid=bridge.dispatch("program_run",{"project_id":pid},"play-a")["result"]["execution_id"]
   wait(bridge,"play-a-ready",eid,"waiting_for_input")
   time.sleep(5)  # Simulated resident decision pause with the guest blocked on input.
   delayed=bridge.dispatch("program_status",{"execution_id":eid},"after-decision-pause")
   assert delayed["result"]["state"]=="waiting_for_input",delayed
   events.append({"step":"resident_decision_pause","seconds":5,"state":delayed["result"]["state"]})
   bridge.dispatch("program_input",{"execution_id":eid,"text":"look"},"look")
   wait(bridge,"play-a-done",eid); assert "Try cross" in output(bridge,eid,"play-a-output")
   # decision delay represented by paused resident control between turns; worker is awaiting input.
   eid=bridge.dispatch("program_run",{"project_id":pid},"play-b")["result"]["execution_id"]
   wait(bridge,"play-b-ready",eid,"waiting_for_input");bridge.dispatch("program_input",{"execution_id":eid,"text":"cross"},"cross")
   wait(bridge,"play-b-done",eid);assert "Victory" in output(bridge,eid,"play-b-output")
   save=bridge.dispatch("program_save",{"project_id":pid,"path":"save.json"},"game-save");assert save["ok"],save
   rev2=bridge.dispatch("revision_save",{"project_id":pid,"label":"won state"},"revision-2")["result"]["revision_id"]
   bridge.close();adapter.close_environment();adapter=ExecutionAdapterV1.open_environment(root/"resident",adapter.meta["environment_id"],"synthetic-install","synthetic-world","resident-sol",RUNTIME)
   bridge=ResidentComputeBridgeV1(adapter,principal);assert bridge.active_project==pid
   eid=bridge.dispatch("program_run",{"project_id":pid},"resume-game")["result"]["execution_id"]
   wait(bridge,"resume-ready",eid,"waiting_for_input");assert "Progress restored" in output(bridge,eid,"resume-output")
   bridge.dispatch("program_input",{"execution_id":eid,"text":"reset"},"reset");wait(bridge,"resume-done",eid)
   # Revise rule: allow 'win' as an alternate victory command.
   file=bridge.dispatch("file_read",{"project_id":pid,"path":"main.py","start_line":1,"end_line":30},"read-rule")["result"]
   revised=complete.replace("command == 'cross'","command in {'cross', 'win'}")
   bridge.dispatch("file_edit",{"project_id":pid,"path":"main.py","expected_sha256":file["sha256"],"start_line":1,"end_line":file["total_lines"],"replacement":revised},"rule-change")
   rev3=bridge.dispatch("revision_save",{"project_id":pid,"label":"alternate victory command"},"revision-3")["result"]["revision_id"]
   owner=OwnerGameBridgeV1(adapter,root/"players",RUNTIME,MockPlayerAuthorization())
   game=owner.start(adapter.context("owner-list"),pid,rev3,"owner-mock");sid=game["session_id"]
   try:
    play=owner.run(sid);peid=play["execution_id"]
    player_env=owner.sessions[sid][0]
    deadline=time.monotonic()+12
    while time.monotonic()<deadline:
     state=player_env.inspect_execution(player_env.context("player-poll-"+uuid.uuid4().hex),peid)["state"]
     if state=="waiting_for_input":break
     time.sleep(.02)
    assert state=="waiting_for_input",state
    owner.input(sid,peid,"win");deadline=time.monotonic()+12
    while time.monotonic()<deadline:
     state=player_env.inspect_execution(player_env.context("player-poll-"+uuid.uuid4().hex),peid)["state"]
     if state not in {"starting","running","waiting_for_input"}:break
     time.sleep(.02)
    ownerout="";cursor=0
    for page in range(8):
     chunk=owner.output(sid,peid,after=cursor);ownerout+="".join(e["text"] for e in chunk["events"]);cursor=chunk["next"]
     if not chunk["more"]:break
    assert "Victory!" in ownerout,ownerout
    owner_saved=owner.save(sid,peid,"save.json")
    resumed_owner=owner.resume(sid,"main.py","save.json")["execution_id"]
    player_env=owner.sessions[sid][0]
    deadline=time.monotonic()+12
    while time.monotonic()<deadline:
     state=player_env.inspect_execution(player_env.context("player-resume-"+uuid.uuid4().hex),resumed_owner)["state"]
     if state=="waiting_for_input":break
     time.sleep(.02)
    assert state=="waiting_for_input",state
    owner_saved_output="";cursor=0
    for page in range(8):
     chunk=owner.output(sid,resumed_owner,after=cursor);owner_saved_output+="".join(e["text"] for e in chunk["events"]);cursor=chunk["next"]
     if not chunk["more"]:break
    assert "Progress restored" in owner_saved_output,owner_saved_output
    owner.end(sid); sid=None
   finally:
    if sid is not None:owner.end(sid)
   author_text=bridge.dispatch("file_read",{"project_id":pid,"path":"main.py","start_line":1,"end_line":30},"author-integrity")["result"]["text"]
   assert "'win'" in author_text
   events.extend([{"step":"resident_revisions","revision_ids":[rev1,rev2,rev3]}, {"step":"owner_player","output":ownerout}, {"step":"owner_game_save_resume","save":owner_saved,"output":owner_saved_output}, {"step":"author_source_preserved","sha256":file["sha256"]}])
  finally:
   if bridge and bridge._state:bridge.close()
   if not adapter.closed:adapter.destroy_disposable_environment()
 report={"schema":1,"synthetic":True,"model_used":False,"gpu_used":False,"runtime":"CPython WASI / Wasmtime","events":events}
 Path(destination).parent.mkdir(parents=True,exist_ok=True);Path(destination).write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
 return report
if __name__=="__main__":
 import sys
 report=run(sys.argv[1] if len(sys.argv)>1 else "evidence/046-05b/bridge-demo.json")
 print("Bridge authoring, restart, revision and owner play passed:",len(report["events"]),"events")
