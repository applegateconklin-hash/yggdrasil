"""Resident bridge continuity tests use only disposable synthetic state."""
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
    def test_unknown_action_is_truthful(self):
        r=self.bridge.dispatch("not_real",{},"unknown-1")
        self.assertFalse(r["ok"]); self.assertEqual(r["error"]["code"],"unknown_action")

if __name__=="__main__":unittest.main()
