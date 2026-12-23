from contextlib import closing
from pathlib import Path
import sqlite3
import json
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from tests.support import MockProvider, until
from tools.local_api import local_request
from yggdrasil.actions import Rejected
from yggdrasil import migrations
from yggdrasil.cognitive import SWITCHES
from yggdrasil.knowledge import LocalArchive
from yggdrasil.server import LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.watchtower import DeviceAccess
from yggdrasil.world_manager import (WorldManager, checked_path, default_model_settings,
                                     selected_world, validate_profile)


class ManagedWorldsTests(unittest.TestCase):
    def test_context_configuration_can_expand_and_restore(self):
        original = default_model_settings()
        expanded = Simulation.configuration(original, {"context": 65536})
        self.assertEqual(expanded["context"], 65536)
        self.assertEqual(Simulation.configuration(expanded, {"context": 4096})["context"], 4096)
        profile = {"version": 1, "name": "Synthetic high context",
                   "cognitive": {key: False for key in SWITCHES},
                   "model": "qwen3.8:27b", "model_settings": expanded,
                   "provenance": {"kind": "owner"}}
        self.assertEqual(validate_profile(profile)["model_settings"]["context"], 65536)
        with self.assertRaises(Rejected):
            validate_profile(profile | {"model_settings": expanded | {"context": 66560}})

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name) / "owner-fixture.sqlite3"
        with closing(Store(self.base)) as store, store.transaction() as db:
            original = store.state(db)
            original["config"].update(paused=True, retries=0)
            store.save(db, original)
            self.base_id = store.world_id
        self.manager = WorldManager(self.base, self.base_id)
        self.addCleanup(self.manager.close)
        self.injected_failure = None
        self.providers = {}
        self.active = self.manager.start(self.make_world)
        self.active.release_hold()
        self.step({"choice": "awaken", "title": "Alder", "body": "I live near the crossing."})
        self.step({"choice": "write", "title": "Before", "body": "Historical writing."})

    def make_world(self, store):
        if self.injected_failure == store.world_id:
            raise RuntimeError("Synthetic startup interruption.")
        provider = MockProvider()
        self.providers[store.world_id] = provider
        return Simulation(store, provider, LocalArchive(), held=True)

    def attach(self, simulation, access):
        self.active = simulation

    def execute(self, action, **fields):
        identity = {"world": self.active.store.world_id, "revision": self.active.runtime_id}
        return self.manager.execute(action, identity | fields, self.make_world, lambda world: None, self.attach)

    def step(self, proposal):
        provider = self.providers[self.active.store.world_id]
        provider.outputs.append(proposal)
        before = len(provider.calls)
        self.active.admin("step", {})
        until(lambda: len(provider.calls) > before and not self.active.snapshot()["status"]["busy"])

    def historical(self, simulation=None):
        sim = simulation or self.active
        with sim.store.lock:
            return {table: [tuple(row) for row in sim.store.db.execute(f"SELECT * FROM {table} ORDER BY 1")]
                    for table in ("artifacts", "memories", "decisions", "messages")}

    def test_matched_test_worlds_are_isolated_and_begin_identically(self):
        before = self.historical()
        profile = next(item for item in self.manager.profiles() if item["name"] == "Full Cognitive Workspace")
        result = self.execute("create-matched", name="Comparison", count=2,
                              profile_id=profile["id"], confirm=True)
        left, right = result["created"]
        self.assertNotEqual(left, right)
        self.assertNotEqual(left, self.base_id)
        self.assertEqual(self.historical(), before)
        worlds = {item["id"]: item for item in result["worlds"]}
        self.assertEqual(worlds[left]["classification"], "test")
        self.assertEqual(worlds[left]["starting_hash"], worlds[right]["starting_hash"])
        self.assertEqual(worlds[left]["comparison_group"], worlds[right]["comparison_group"])
        self.assertEqual(worlds[left]["starting_hash"], result["starting_hash"])
        for identifier in (left, right):
            with closing(Store(checked_path(self.base, self.manager.find(identifier)), create=False)) as store:
                state = store.state(store.db)
                self.assertIsNone(state["identity"])
                self.assertEqual(state["config"]["behavior"]["journal_limit"], 10)
                self.assertTrue(all(state["config"]["cognitive"].values()))
                self.assertEqual(store.db.execute("SELECT count(*) FROM memories").fetchone()[0], 0)
                self.assertEqual(store.db.execute("SELECT count(*) FROM artifacts").fetchone()[0], 0)
        archive = LocalArchive()
        self.assertEqual(len(archive.browse()), 100)
        self.assertTrue(all(archive.read(book["id"])["body"].strip() for book in archive.browse()))
        self.assertTrue(all(archive.read(key) is None for key in
            ("book-light", "book-lever", "book-ledger", "book-questions", "book-edges",
             "book-rhythm", "book-leaf", "book-moth")))

    def test_confirmed_managed_world_deletion_preserves_selected_world(self):
        before = self.historical()
        target_id = self.execute("create", name="Temporary lab", classification="test",
                                 confirm=True)["created"]
        target = checked_path(self.base, self.manager.find(target_id))
        self.assertTrue(target.exists())
        with self.assertRaisesRegex(Rejected, "explicitly"):
            self.execute("delete", target=target_id)
        with self.assertRaisesRegex(Rejected, "selected world"):
            self.execute("delete", target=self.base_id, confirm=True)
        with closing(Store(target, create=False, expected_world=target_id)):
            with self.assertRaisesRegex(RuntimeError, "in use"):
                self.execute("delete", target=target_id, confirm=True)
        device_root = self.base.parent / ".watchtower"
        device_root.mkdir()
        grant = device_root / (target_id + ".sqlite3")
        grant.write_bytes(b"protected device grants")
        with self.assertRaisesRegex(Rejected, "device data"):
            self.execute("delete", target=target_id, confirm=True)
        self.assertEqual(grant.read_bytes(), b"protected device grants")
        grant.unlink()
        self.assertTrue(target.exists())
        result = self.execute("delete", target=target_id, confirm=True)
        self.assertEqual(result["deleted"], target_id)
        self.assertFalse(target.parent.exists())
        self.assertEqual(self.manager.selection().id, self.base_id)
        self.assertEqual(self.historical(), before)
        with self.assertRaisesRegex(Rejected, "unavailable"):
            self.manager.find(target_id)

    def test_world_settings_export_is_valid_disposable_test_lab_config(self):
        from yggdrasil.test_lab import validate_config
        self.execute("behavior", limit=10)
        self.execute("correspondence", mode="portable")
        exported = self.execute("profile-export")
        self.assertEqual(exported["source_world"], self.base_id)
        config = validate_config(exported["config"])
        self.assertEqual(config["fixture"], "fresh")
        self.assertEqual(config["device"], "cpu")
        self.assertEqual(len(config["arms"]), 1)
        self.assertEqual(config["arms"][0]["journal_limit"], 10)
        self.assertEqual(config["arms"][0]["correspondence"], "portable")
        self.assertNotIn("identity", config)
        self.assertNotIn("journal", config)

    def test_ginnungagap_type_and_preset_are_selectable_persisted_and_fresh_preserves_them(self):
        created = self.execute("create", name="Ginnungagap Void", classification="test", confirm=True,
            world_definition={"version": 1, "world_type": "GINNUNGAGAP", "environment_preset": "VOID",
                              "seed": 460605})["created"]
        self.execute("switch", target=created)
        self.assertEqual(self.active.world_definition.world_type, "GINNUNGAGAP")
        self.assertEqual(self.active.world_definition.environment_preset, "VOID")
        self.assertIn("ginnungagap_computer", self.active.world_definition.objects)
        self.assertNotIn("crossroads", self.active.world_definition.places)
        fresh = self.execute("fresh", name="Ginnungagap fresh", confirm=True)
        self.assertEqual(fresh["cutover"], "fresh")
        self.assertEqual(self.active.world_definition.world_type, "GINNUNGAGAP")
        self.assertEqual(self.active.world_definition.environment_preset, "VOID")
        with self.active.store.lock:
            saved = json.loads(self.active.store.db.execute(
                "SELECT configuration FROM world_definition WHERE id=1").fetchone()[0])
        self.assertEqual(saved["world_type"], "GINNUNGAGAP")
        self.assertEqual(saved["environment_preset"], "VOID")

    def test_restart_checkpoints_and_lineage_rejection(self):
        original = self.active
        saved_history = self.historical()
        saved = self.execute("checkpoint", name="First observations")
        checkpoint = saved["checkpoint"]
        meta = saved["checkpoints"][0]
        self.assertEqual(meta["resident"], "Alder")
        self.assertEqual(meta["name"], "First observations")
        self.assertTrue(meta["created"])
        result = self.execute("restart")
        self.assertEqual(result["cutover"], "restart")
        self.assertTrue(original.closed)
        self.assertFalse(original.worker.is_alive())
        self.assertIsNot(original, self.active)
        self.assertEqual(self.historical(), saved_history)
        self.step({"choice": "write", "title": "After", "body": "Preserve in the safety checkpoint."})
        with self.assertRaisesRegex(Rejected, "explicitly"):
            self.execute("restore", checkpoint=checkpoint)
        path = self.active.store.backups / (checkpoint + ".sqlite3")
        other = self.execute("create", name="Unrelated", confirm=True)["created"]
        other_path = checked_path(self.base, self.manager.find(other))
        original_bytes = path.read_bytes()
        with closing(sqlite3.connect(other_path)) as unsafe, closing(sqlite3.connect(path)) as out:
            unsafe.backup(out)
        with self.assertRaisesRegex(Rejected, "verification"):
            self.execute("restore", checkpoint=checkpoint, confirm=True)
        path.write_bytes(original_bytes)
        result = self.execute("restore", checkpoint=checkpoint, confirm=True)
        self.assertEqual(result["cutover"], "restore")
        self.assertEqual(self.historical(), saved_history)
        saved_before = self.active.store.backups / (result["pre_restore"] + ".sqlite3")
        with closing(sqlite3.connect(saved_before)) as verifier:
            self.assertEqual(verifier.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertIsNotNone(verifier.execute("SELECT 1 FROM artifacts WHERE title='After'").fetchone())
        with self.assertRaisesRegex(Rejected, "name already exists"):
            self.execute("rename", name="Unrelated")

    def test_independent_creation_fresh_archive_and_persistent_selection(self):
        original_history = self.historical()
        seed = self.manager.describe()["terrain_seed"]
        world = self.execute("create", name="Second world", terrain="custom", seed=1742, confirm=True)["created"]
        self.assertEqual(self.manager.selection().id, self.base_id)
        self.assertEqual(self.historical(), original_history)
        alternate = self.manager.find(world)
        with closing(sqlite3.connect(checked_path(self.base, alternate))) as db:
            self.assertEqual(db.execute("SELECT seed FROM region").fetchone()[0], 1742)
            self.assertIsNone(db.execute("SELECT json_extract(state,'$.identity') FROM world").fetchone()[0])
        with self.assertRaisesRegex(Rejected, "explicitly"):
            self.execute("fresh", name="Fresh beginning", terrain="reuse")
        fresh = self.execute("fresh", name="Fresh beginning", terrain="reuse", confirm=True)
        self.assertEqual(fresh["cutover"], "fresh")
        self.assertEqual(fresh["terrain_seed"], seed)
        self.assertIsNotNone(next(row for row in fresh["worlds"] if row["id"] == self.base_id)["archived"])
        selected = fresh["current"]
        self.assertNotEqual(selected, self.base_id)
        self.assertIsNone(self.active.snapshot()["identity"])
        self.assertEqual(self.historical(), {key: [] for key in original_history})
        self.active.admin("pause", {})
        until(lambda: not self.active.snapshot()["status"]["busy"])
        self.step({"choice": "awaken", "title": "Willow", "body": "I just arrived."})
        self.execute("switch", target=self.base_id)
        self.assertEqual(self.active.snapshot()["identity"]["name"], "Alder")
        self.assertEqual(self.historical(), original_history)
        self.execute("switch", target=selected)
        self.assertEqual(self.active.snapshot()["identity"]["name"], "Willow")
        expected_path = checked_path(self.base, self.manager.find(selected))
        self.assertEqual(selected_world(self.base, self.base_id), (expected_path, selected))
        self.manager.close()
        reopened = WorldManager(self.base, self.base_id)
        try:
            reopened.start(self.make_world)
            self.assertEqual(reopened.active.store.world_id, selected)
            self.assertEqual(reopened.active.snapshot()["identity"]["name"], "Willow")
        finally:
            reopened.close()

    def test_failed_cutover_preserves_previous_recoverable_world(self):
        prior = self.active
        history = self.historical()
        candidate = self.execute("create", name="Failing test target", confirm=True)["created"]
        self.injected_failure = candidate
        with self.assertRaisesRegex(Rejected, "previous world was restored"):
            self.execute("switch", target=candidate)
        self.assertFalse(prior.worker.is_alive())
        self.assertTrue(self.active.worker.is_alive())
        self.assertEqual(self.manager.selection().id, self.base_id)
        self.assertEqual(self.active.snapshot()["identity"]["name"], "Alder")
        self.assertEqual(self.historical(), history)
        self.assertEqual(selected_world(self.base, self.base_id), (self.base, self.base_id))
        folder = self.active.store.path.parent
        with self.assertRaises(OSError):
            WorldManager(self.base, self.base_id)
        wrong = folder / "no-owner.sqlite3"
        with self.assertRaisesRegex(RuntimeError, "missing"):
            WorldManager(wrong)
        self.assertFalse(wrong.is_file())

    def test_checkpoint_restore_requires_watchtower_to_pair_again(self):
        access = DeviceAccess(self.base.parent / "devices.sqlite3", self.base_id, "https://fixture.example")
        challenge = access.challenge(["foundry"])
        pending, _ = access.submit(challenge["code"], "Disposable paired device")
        device = access.list_devices()["pending"][0]["id"]
        access.approve(device)
        token, _, _ = access.activate(pending)
        token = access.switch(token, "foundry")

        server = LocalServer(0, self.active)
        self.addCleanup(server.server_close)
        server.watchtower = access
        server.manager = self.manager
        server.make_world = self.make_world
        server.prepare_world = lambda world: access

        def attach(simulation, device_access):
            self.attach(simulation, device_access)
            server.sim, server.watchtower = simulation, device_access

        server.attach_world = attach
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": .05})
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(server.shutdown)

        def operate(command, **fields):
            context = local_request(server.origin, "/api/world-manager")
            target = {"world": context["current"], "revision": context["revision"]}
            return local_request(server.origin, "/api/admin/world-manager/" + command, target | fields)

        checkpoint = operate("checkpoint", name="Before changes")["checkpoint"]
        operate("restart")
        self.assertIsNotNone(access.identify(token))
        with self.assertRaises(HTTPError) as issue:
            operate("restore", checkpoint=checkpoint)
        self.assertEqual(issue.exception.code, 400)
        issue.exception.close()
        self.assertIsNotNone(access.identify(token))

        previous_simulation = self.active
        with patch.object(access, "invalidate", side_effect=sqlite3.OperationalError("Device store busy.")):
            with self.assertLogs("yggdrasil", level="ERROR"), self.assertRaises(HTTPError) as issue:
                operate("restore", checkpoint=checkpoint, confirm=True)
        self.assertEqual(issue.exception.code, 500)
        issue.exception.close()
        self.assertIs(self.active, previous_simulation)
        self.assertIsNotNone(access.identify(token))

        restored = operate("restore", checkpoint=checkpoint, confirm=True)
        self.assertEqual(restored["cutover"], "restore")
        self.assertIsNone(access.identify(token))
        self.assertEqual([row["id"] for row in access.list_devices()["devices"]], [device])

    def test_requires_administrator_session_and_current_revision(self):
        server = LocalServer(0, self.active)
        server.manager = self.manager
        server.make_world = self.make_world
        server.attach_world = self.attach
        server.prepare_world = lambda world: None
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with self.assertRaises(HTTPError) as denied:
                local_request(server.origin, "/api/world-manager", mode="visitor")
            self.assertEqual(denied.exception.code, 403)
            with self.assertRaises(HTTPError) as denied:
                local_request(server.origin, "/api/admin/world-manager/fresh", {}, mode="visitor")
            self.assertEqual(denied.exception.code, 403)
            view = local_request(server.origin, "/api/world-manager", mode="admin")
            self.assertTrue(view["available"])
            with self.assertRaises(HTTPError) as stale:
                local_request(server.origin, "/api/admin/world-manager/restart",
                              {"world": view["current"], "revision": "stale"}, mode="admin")
            self.assertEqual(stale.exception.code, 400)
            self.step({"choice": "world-manager/fresh"})
            self.assertEqual(self.manager.selection().id, self.base_id)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_startup_profiles_apply_only_to_a_confirmed_new_world_and_survive_restart(self):
        history = self.historical()
        profile = next(item for item in self.manager.describe()["profiles"]
                       if item["name"] == "Full Cognitive Workspace")
        created = self.execute("create", name="Profiled world", confirm=True,
                               profile_id=profile["id"])
        world_id = created["created"]
        self.assertEqual(self.manager.selection().id, self.base_id)
        self.assertEqual(self.historical(), history)
        record = self.manager.find(world_id)
        with closing(sqlite3.connect(checked_path(self.base, record))) as db:
            state = __import__("json").loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])
            metadata = __import__("json").loads(db.execute(
                "SELECT startup_profile FROM world_metadata WHERE id=1").fetchone()[0])
        self.assertTrue(all(state["config"]["cognitive"][key] for key in SWITCHES))
        self.assertEqual(metadata["id"], profile["id"])
        self.assertEqual(metadata["version"], 1)
        self.assertEqual(metadata["provenance"]["kind"], "built-in")
        baseline = next(item for item in created["profiles"] if item["name"] == "Baseline")
        baseline_id = self.execute("create", name="Baseline profile world", confirm=True,
                                   profile_id=baseline["id"])["created"]
        with closing(sqlite3.connect(checked_path(self.base, self.manager.find(baseline_id)))) as db:
            baseline_state = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])
        self.assertEqual(baseline_state["config"]["cognitive"], dict.fromkeys(SWITCHES, False))

        custom = {"version": 1, "name": "Resident selected settings",
                  "cognitive": {key: key in {"memory", "intentions"} for key in SWITCHES},
                  "model": "qwen3.8:27b",
                  "correspondence": "portable",
                  "model_settings": {"context": 8192, "tokens": 1200, "temperature": 0.8, "thinking": False,
                                     "interval": 19, "timeout": 60, "retries": 0,
                                     "inference_priority": 350},
                  "provenance": {"kind": "owner"}}
        custom_id = self.manager.save_profile(custom)
        custom_world = self.execute("create", name="Custom profile world", confirm=True,
                                    profile_id=custom_id)["created"]
        with closing(sqlite3.connect(checked_path(self.base, self.manager.find(custom_world)))) as db:
            custom_state = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])
        self.assertEqual(custom_state["config"]["cognitive"], custom["cognitive"])
        self.assertEqual(custom_state["config"]["context"], 8192)
        self.assertEqual(custom_state["config"]["tokens"], 1200)
        self.assertEqual(custom_state["config"]["temperature"], 0.8)
        self.assertEqual(custom_state["config"]["interval"], 19)
        self.assertEqual(custom_state["config"]["timeout"], 60)
        self.assertEqual(custom_state["config"]["retries"], 0)
        self.assertEqual(custom_state["config"]["inference_priority"], 350)
        self.assertEqual(custom_state["config"]["correspondence"], "portable")
        self.assertEqual(self.manager.load_profile(custom_id)["correspondence"], "portable")
        self.execute("switch", target=world_id)
        self.manager.validate_startup_profile()
        before = self.active.store.state(self.active.store.db)
        self.manager.close()
        reopened = WorldManager(self.base, self.base_id)
        try:
            reopened.start(self.make_world)
            reopened.validate_startup_profile()
            after = reopened.active.store.state(reopened.active.store.db)
            self.assertEqual(after["config"], before["config"])
            self.assertEqual(after["identity"], before["identity"])
            self.assertEqual(reopened.active.store.db.execute("SELECT count(*) FROM memories").fetchone()[0], 0)
        finally:
            reopened.close()

    def test_profile_validation_and_legacy_settings_are_fail_closed_without_mutation(self):
        from yggdrasil.world_manager import validate_profile
        legacy=validate_profile({"version":1,"name":"Legacy","cognitive":dict.fromkeys(SWITCHES,False),
            "model":"qwen3.8:27b","model_settings":{"context":4096,"tokens":640,
                "temperature":0.65,"thinking":False}})
        self.assertEqual(legacy["model_settings"]["inference_priority"],0)
        self.assertEqual(legacy["model_settings"]["interval"],11)
        with self.assertRaises(Rejected):
            validate_profile({"version": 99})
        invalid={"version":1,"name":"Invalid priority","cognitive":dict.fromkeys(SWITCHES,False),
            "model":"qwen3.8:27b","model_settings":{**legacy["model_settings"],"inference_priority":1001}}
        with self.assertRaisesRegex(Rejected,"Inference priority"):
            validate_profile(invalid)
        before = self.active.store.state(self.active.store.db)
        with self.active.store.transaction() as db:
            db.execute("UPDATE world_metadata SET startup_profile=? WHERE id=1",
                       ('{"version":1,"name":"Tampered","model":"qwen3.8:27b",'
                        '"cognitive":{"memory":true},"model_settings":'
                        '{"context":4096,"tokens":640,"temperature":0.65,"thinking":false}}',))
        self.manager.validate_startup_profile()
        self.assertEqual(self.active.store.state(self.active.store.db), before)

    def test_interrupted_creation_removes_unregistered_world_and_preserves_source(self):
        before = self.historical()
        world_root = Path(self.manager.base.parent) / ".world-manager" / self.manager.path.parent.name / "worlds"
        with patch.object(self.manager, "verify_world", side_effect=RuntimeError("synthetic verification interruption")):
            with self.assertRaisesRegex(RuntimeError, "verification interruption"):
                self.execute("create", name="Interrupted world", confirm=True)
        self.assertEqual(self.manager.selection().id, self.base_id)
        self.assertEqual(self.historical(), before)
        self.assertFalse(any(item.name.startswith("new-") or len(item.name) == 32 for item in world_root.iterdir()))
        with closing(sqlite3.connect(self.manager.path)) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM saved_worlds WHERE label='Interrupted world'").fetchone())

    def test_new_world_welcome_letter_setting_is_explicit_and_persisted(self):
        default = self.execute("create", name="Welcome enabled", confirm=True)["created"]
        disabled = self.execute("create", name="Welcome disabled", confirm=True,
                                welcome_letter=False)["created"]
        with closing(sqlite3.connect(checked_path(self.base, self.manager.find(default)))) as db:
            state = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])
            metadata = json.loads(db.execute("SELECT startup_parameters FROM world_metadata WHERE id=1").fetchone()[0])
        self.assertTrue(state["config"]["welcome_letter"])
        self.assertTrue(metadata["welcome_letter"]["enabled"])
        self.assertEqual(metadata["welcome_letter"]["letter_version"], "2")
        with closing(sqlite3.connect(checked_path(self.base, self.manager.find(disabled)))) as db:
            state = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])
            metadata = json.loads(db.execute("SELECT startup_parameters FROM world_metadata WHERE id=1").fetchone()[0])
        self.assertFalse(state["config"]["welcome_letter"])
        self.assertFalse(metadata["welcome_letter"]["enabled"])
        with self.assertRaisesRegex(Rejected, "Choose whether"):
            self.execute("create", name="Invalid welcome", confirm=True, welcome_letter="false")

    def test_test_lab_template_requires_review_and_imports_only_validated_settings(self):
        from tempfile import TemporaryDirectory
        from uuid import uuid4
        from yggdrasil.test_lab import TestLab

        with TemporaryDirectory() as temp:
            lab = TestLab(Path(temp) / "lab", mock_enabled=True)
            self.manager.test_lab = lab
            run_id = uuid4().hex
            folder = lab.root / "runs" / run_id
            folder.mkdir()
            config = {"name": "Disposable cognition trial", "model": "qwen3.8:27b", "device": "cpu",
                      "cpu_threads": 8, "context": 4096, "tokens": 640, "temperature": 0.65,
                      "thinking": False, "decisions": 200, "fixture": "fresh", "speed": "fast",
                      "arms": [{"name": "Full", "opportunities": True, "cognitive": dict.fromkeys(SWITCHES, True),
                                "habituation": False, "journal_limit": 0}]}
            (folder / "config.json").write_text(json.dumps(config), encoding="utf-8")
            (folder / "status.json").write_text(json.dumps({"state": "COMPLETE", "fixture_sha256": "a" * 64}),
                                                encoding="utf-8")
            preview = self.manager.preview_test_lab_profile(lab, {"run_id": run_id, "arm": 0})
            self.assertEqual(preview["source"]["run_id"], run_id)
            self.assertEqual(preview["profile"]["cognitive"], dict.fromkeys(SWITCHES, True))
            self.assertEqual(preview["source"]["journal_limit"], 0)
            self.assertNotIn("fixture", preview["profile"])
            self.assertNotIn("decisions", preview["profile"])
            saved = self.manager.save_profile(preview["profile"])
            created = self.execute("create", name="Reviewed profile world", confirm=True,
                                   profile_id=saved)["created"]
            source = self.manager.find(created)
            with closing(sqlite3.connect(checked_path(self.base, source))) as db:
                state = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])
                memory_count = db.execute("SELECT count(*) FROM memories").fetchone()[0]
                world_profile = json.loads(db.execute(
                    "SELECT startup_profile FROM world_metadata WHERE id=1").fetchone()[0])
            self.assertEqual(state["identity"], None)
            self.assertEqual(state["config"]["behavior"]["journal_limit"], 0)
            self.assertEqual(memory_count, 0)
            self.assertEqual(world_profile["provenance"]["run_id"], run_id)

    def test_schema_15_staged_upgrade_adds_startup_and_world_definition_without_state_changes(self):
        with self.active.store.lock:
            state_before = self.active.store.state(self.active.store.db)
            self.active.store.db.execute("ALTER TABLE world_metadata DROP COLUMN startup_parameters")
            self.active.store.db.execute("ALTER TABLE world_metadata DROP COLUMN startup_profile")
            self.active.store.db.execute("DROP TABLE world_definition")
            for table in ("association_retrievals", "association_links", "association_revisions", "associations"):
                self.active.store.db.execute(f"DROP TABLE {table}")
            self.active.store.db.execute("DROP TABLE prospective_retrievals")
            self.active.store.db.execute("DROP TABLE prospective_revisions")
            self.active.store.db.execute("DROP TABLE prospective_intentions")
            self.active.store.db.execute("DELETE FROM schema_migrations WHERE version IN (16,17,18,19,20)")
            self.active.store.db.execute("PRAGMA user_version=15")
            self.active.store.db.commit()
            migrations.upgrade(self.active.store.db)
            self.assertEqual(self.active.store.state(self.active.store.db), state_before)
            self.assertEqual(self.active.store.db.execute("PRAGMA user_version").fetchone()[0], 20)
            self.assertEqual(self.active.store.db.execute(
                "SELECT startup_profile FROM world_metadata WHERE id=1").fetchone()[0], "{}")
            self.assertEqual(self.active.store.db.execute(
                "SELECT startup_parameters FROM world_metadata WHERE id=1").fetchone()[0], "{}")
            definition = json.loads(self.active.store.db.execute(
                "SELECT configuration FROM world_definition WHERE id=1").fetchone()[0])
            self.assertEqual((definition["world_type"], definition["environment_preset"]), ("MIDGARD", "DEFAULT"))
