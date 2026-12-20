"""Resident bridge continuity tests use only disposable synthetic state."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from resident_compute import AdapterError, ExecutionAdapterV1, Principal, ResidentComputeBridgeV1

class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="ygg-05b-bridge-")
        self.adapter=ExecutionAdapterV1.create_environment(Path(self.temp.name),"install","world","resident")
        self.principal=Principal("install","world","resident","incarnation-A")
        self.bridge=ResidentComputeBridgeV1(self.adapter,self.principal)
    def tearDown(self):
        if self.bridge and self.bridge._state:
            self.bridge.close()
        if not self.adapter.closed:self.adapter.destroy_disposable_environment()
        self.temp.cleanup()
    def test_structured_actions_and_recovery(self):
        project=self.bridge.dispatch("project_create",{"name":"maze"},"create-1")
        self.assertTrue(project["ok"],project); pid=project["result"]["project_id"]
        file=self.bridge.dispatch("file_create",{"path":"main.py","text":"print(42)\n"},"file-1")
        self.assertTrue(file["ok"],file)
        receipt=self.bridge.dispatch("file_edit",{"path":"main.py","expected_sha256":"stale","start_line":1,"end_line":1,"replacement":"print(0)\n"},"edit-bad")
        self.assertFalse(receipt["ok"]); self.assertEqual(receipt["error"]["code"],"revision_mismatch")
        self.bridge.close(); self.bridge=None
        self.bridge=ResidentComputeBridgeV1(self.adapter,self.principal)
        self.assertEqual(self.bridge.active_project,pid); self.assertEqual(self.bridge.current_file,"main.py")
        obs=self.bridge.observe(); self.assertEqual(obs["source_excerpt"]["text"],"print(42)\n")
        self.assertLessEqual(len(str(obs).encode()),12000)
    def test_identity_scopes_saved_selection(self):
        result=self.bridge.dispatch("project_create",{"name":"same"},"create-a")
        self.assertTrue(result["ok"])
        other=ResidentComputeBridgeV1(self.adapter,Principal("install","world","other","incarnation-A"))
        try:self.assertIsNone(other.active_project)
        finally:other.close()
    def test_resident_authored_purpose_is_factual_and_project_scoped(self):
        project=self.bridge.dispatch("project_create",{"name":"Notes","purpose":"A tool to summarize local calculations"},"purpose-project")
        self.assertTrue(project["ok"],project)
        self.assertEqual(self.bridge.observe()["project_purpose"],"A tool to summarize local calculations")
        self.bridge.close(); self.bridge=None
        self.bridge=ResidentComputeBridgeV1(self.adapter,self.principal)
        self.assertEqual(self.bridge.observe()["project_purpose"],"A tool to summarize local calculations")
    def test_project_state_v1_records_sources_and_voluntary_lifecycle(self):
        created=self.bridge.dispatch("project_create",{"name":"ledger","purpose":"Keep a factual work log"},"state-project")
        pid=created["result"]["project_id"]
        self.bridge.dispatch("file_create",{"project_id":pid,"path":"main.py","text":"print(1)\n"},"state-file")
        revision=self.bridge.dispatch("revision_save",{"project_id":pid,"label":"first"},"state-revision")["result"]["revision_id"]
        self.bridge.dispatch("project_abandon",{"project_id":pid},"abandon-project")
        self.bridge.dispatch("project_open",{"project_id":pid},"voluntary-resume")
        facts=self.bridge.dispatch("project_facts",{"project_id":pid},"read-project-facts")["result"]
        self.assertEqual(facts["contract"],"ProjectStateV1")
        self.assertEqual(facts["project"]["status"],"open")
        self.assertEqual(facts["resident_authored_purpose"]["text"],"Keep a factual work log")
        self.assertEqual(facts["last_edited_file"]["path"],"main.py")
        self.assertEqual(facts["revisions"][0]["id"],revision)
        self.assertEqual([e["kind"] for e in facts["lifecycle_events"]],["abandoned","voluntary_resumption"])
        self.assertTrue(all(e["project_sha256"] for e in facts["lifecycle_events"]))
    def test_bounded_targeted_edit_in_source_larger_than_context(self):
        project=self.bridge.dispatch("project_create",{"name":"long program"},"long-project")["result"]["project_id"]
        source="".join(f"# resident note {line:04d}: bounded source line for incremental editing\n" for line in range(1400))
        self.assertGreater(len(source.encode()),4096*4)
        created=self.bridge.dispatch("file_create",{"project_id":project,"path":"main.py","text":source},"long-source")
        self.assertTrue(created["ok"],created)
        excerpt=self.bridge.dispatch("file_read",{"project_id":project,"path":"main.py","start_line":701,"end_line":701,"budget":512},"one-line-read")
        self.assertEqual(excerpt["result"]["total_lines"],1400)
        self.assertLessEqual(len(excerpt["result"]["text"].encode()),512)
        edited=self.bridge.dispatch("file_edit",{"project_id":project,"path":"main.py","expected_sha256":excerpt["result"]["sha256"],"start_line":701,"end_line":701,"replacement":"# corrected resident note\n"},"one-line-edit")
        self.assertTrue(edited["ok"],edited)
        updated=self.bridge.dispatch("file_read",{"project_id":project,"path":"main.py","start_line":701,"end_line":701,"budget":512},"one-line-verify")
        self.assertEqual(updated["result"]["text"],"# corrected resident note\n")
    def test_subprocess_restart_recovers_bridge_project_and_source(self):
        created=self.bridge.dispatch("project_create",{"name":"restartable","purpose":"Verify process recovery"},"restart-project")
        pid=created["result"]["project_id"]
        self.bridge.dispatch("file_create",{"project_id":pid,"path":"main.py","text":"print('recovered')\n"},"restart-file")
        environment_id=self.adapter.meta["environment_id"]
        self.bridge.close(); self.bridge=None
        self.adapter.close_environment()
        script="""
import json, sys
from pathlib import Path
from resident_compute import ExecutionAdapterV1, Principal, ResidentComputeBridgeV1
root, env, project = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
adapter = ExecutionAdapterV1.open_environment(root, env, 'install', 'world', 'resident')
bridge = ResidentComputeBridgeV1(adapter, Principal('install', 'world', 'resident', 'restart-incarnation'))
try:
    facts = bridge.dispatch('project_facts', {'project_id': project}, 'restart-facts')
    source = bridge.dispatch('file_read', {'project_id': project, 'path': 'main.py'}, 'restart-source')
    print(json.dumps({'facts_ok': facts['ok'], 'source': source['result']['text'], 'project': facts['result']['project']['name']}))
finally:
    bridge.close()
    adapter.close_environment()
"""
        result=subprocess.run([sys.executable,"-c",script,str(self.temp.name),environment_id,pid],
                              cwd=Path(__file__).resolve().parents[2],capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        recovered=json.loads(result.stdout)
        self.assertTrue(recovered["facts_ok"])
        self.assertEqual(recovered["project"],"restartable")
        self.assertEqual(recovered["source"],"print('recovered')\n")
        self.adapter=ExecutionAdapterV1.open_environment(Path(self.temp.name),environment_id,"install","world","resident")
        self.bridge=ResidentComputeBridgeV1(self.adapter,self.principal)
        self.assertEqual(self.bridge.active_project,pid)
    def test_unknown_action_is_truthful(self):
        r=self.bridge.dispatch("not_real",{},"unknown-1")
        self.assertFalse(r["ok"]); self.assertEqual(r["error"]["code"],"unknown_action")

if __name__=="__main__":unittest.main()
