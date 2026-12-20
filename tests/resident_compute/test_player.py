import tempfile
import time
import unittest
from pathlib import Path
from resident_compute import (ExecutionAdapterV1, Identity, WasiRuntime, OwnerGameBridgeV1,
                              MockPlayerAuthorization, MockGameSharing, AdapterError)
ROOT=Path(__file__).resolve().parents[2]
ASSETS=ROOT/"resident_compute"/".runtime"
RUNTIME=WasiRuntime(ASSETS/"wasmtime/wasmtime-v51.0.2-x86_64-windows/wasmtime.exe",ASSETS/"python-wasi/python.wasm",ASSETS/"python-wasi/lib")
def wait(adapter,eid,state=None,timeout=12):
 end=time.monotonic()+timeout
 while time.monotonic()<end:
  s=adapter.inspect_execution(adapter.context(),eid)["state"]
  if state==s or (state is None and s not in {"starting","running","waiting_for_input","suspended"}):return s
  time.sleep(.02)
 raise AssertionError("execution wait timeout")
class PlayerTests(unittest.TestCase):
 def test_player_revision_is_separate_and_output_filtered(self):
  if not RUNTIME.available():self.skipTest("Pinned WASI artifacts not bootstrapped")
  with tempfile.TemporaryDirectory(prefix="ygg-player-test-") as d:
   root=Path(d); author=ExecutionAdapterV1.create_environment(root/"author","i","w","resident",RUNTIME)
   player=None
   try:
    project=author.create_project(author.context(),"game")["project_id"]
    source=(ROOT/"resident_compute/examples/lantern_gate.py").read_text(encoding="utf8")
    author.write_file(author.context(),project,"main.py",source)
    author.write_file(author.context(),project,"notes.txt","author-private")
    revision=author.save_revision(author.context(),project,"playable")["revision_id"]
    bridge=OwnerGameBridgeV1(author,root/"players",RUNTIME,MockPlayerAuthorization(),MockGameSharing())
    identity=Identity("i","w","resident",author.meta["environment_id"],"list-games")
    self.assertEqual(bridge.shared_games(identity)["games"],[])
    with self.assertRaises(AdapterError) as caught:bridge.start(identity,project,revision,"owner1")
    self.assertEqual(caught.exception.code,"not_shared")
    publication=bridge.publish(identity,project,revision)
    self.assertTrue(publication["published"])
    self.assertEqual(bridge.shared_games(identity)["games"][0]["revision_id"],revision)
    session=bridge.start(identity,project,revision,"owner1")["session_id"]
    env,player_project,_,_=bridge.sessions[session]
    run=bridge.run(session);eid=run["execution_id"];self.assertEqual(wait(env,eid,"waiting_for_input"),"waiting_for_input")
    self.assertEqual(env.inspect_execution(env.context(),eid)["usage"]["wait_kind"],"owner_interaction")
    self.assertIn("LANTERN GATE","".join(e["text"] for e in bridge.output(session,eid)["events"]))
    for command in ("take","light","cross","quit"):
     bridge.input(session,eid,command)
     if command!="quit":wait(env,eid,"waiting_for_input")
    self.assertEqual(wait(env,eid),"completed")
    self.assertIn("Victory!","".join(e["text"] for e in bridge.output(session,eid)["events"]))
    saved=bridge.save(session,eid,"save.json")
    self.assertEqual(saved["kind"],"game_authored_file")
    resumed=bridge.resume(session,"main.py","save.json")["execution_id"]
    self.assertEqual(wait(env,resumed,"waiting_for_input"),"waiting_for_input")
    env.terminate(env.context(),resumed)
    player_files=env.list_files(env.context(),player_project)["files"]
    self.assertIn("notes.txt",[f["path"] for f in player_files])
    env.write_file(env.context(),player_project,"notes.txt","player-private")
    self.assertEqual(author.read_file(author.context(),project,"notes.txt")["text"],"author-private")
    self.assertEqual(len(author.list_revisions(author.context(),project)["revisions"]),1)
    bridge.end(session)
   finally:
    if bridge and bridge.sessions:
     for sid in list(bridge.sessions):bridge.end(sid)
    author.destroy_disposable_environment()
 def test_denied_owner(self):
  auth=MockPlayerAuthorization(False)
  with self.assertRaises(AdapterError):auth.authorize("owner","world","project","revision")
 def test_publication_requires_author_environment_identity(self):
  with tempfile.TemporaryDirectory(prefix="ygg-player-publish-test-") as d:
   author=ExecutionAdapterV1.create_environment(Path(d),"i","w","resident")
   try:
    project=author.create_project(author.context(),"private") ["project_id"]
    author.write_file(author.context(),project,"main.py","print(1)\n")
    revision=author.save_revision(author.context(),project)["revision_id"]
    bridge=OwnerGameBridgeV1(author,Path(d)/"players",RUNTIME,MockPlayerAuthorization(),MockGameSharing())
    wrong=Identity("i","w","other",author.meta["environment_id"],"wrong-author")
    with self.assertRaises(AdapterError) as caught:bridge.publish(wrong,project,revision)
    self.assertEqual(caught.exception.code,"identity_mismatch")
   finally:author.destroy_disposable_environment()
if __name__=="__main__":unittest.main()
