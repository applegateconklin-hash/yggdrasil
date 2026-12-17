"""Synthetic actual-payload capture and offline matched-wire audit gates."""

from contextlib import closing
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from tools.mimir_accelerated import VirtualClock
from tools.mimir_qualify import setup_fixture
from tools.mimir_wire_audit import FORMAT, WireAuditError, audit, encoded, file_hash, sha
from yggdrasil.actions import schema
from yggdrasil.inference import Ollama
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import SYSTEM, Simulation
from yggdrasil.store import Store


class RecordingTransport(Ollama):
    """Exercise Ollama.complete's real payload construction without any socket."""

    def __init__(self):
        super().__init__()
        self.payloads = []

    def status(self, refresh=False):
        return {"reachable": True, "models": ["qwen3.8:27b"]}

    def request(self, path, payload=None, timeout=3, inference=False):
        if path == "/api/show":
            return {"model_info": {"fixture": True},
                    "modelfile": "FROM C:/synthetic/blobs/sha256-" + "a" * 64}
        if path == "/api/chat":
            self.payloads.append(payload)
            return {"done": True, "message": {"content": '{"choice":"idle"}'}}
        raise AssertionError("No real Ollama or network request is allowed in this fixture.")


class MatchedWireAuditTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "sealed"
        self.root.mkdir()

    def build_pair(self, preflight=False):
        fixture = self.root / "fixture.sqlite3"
        setup_fixture(fixture, "projects")
        with closing(Store(fixture, create=False)) as store, store.transaction() as db:
            state = store.state(db)
            state["config"]["qualification_synthetic"] = True
            store.save(db, state)
        capture = self.root.parent / "capture.sqlite3"
        shutil.copy2(fixture, capture)
        store = Store(capture, create=False)
        sim = Simulation(store, RecordingTransport(), LocalArchive(), clock=VirtualClock(),
                         controlled=True, held=True)
        try:
            with store.transaction() as db:
                config, choices, observation, _, _, _ = sim.prepare_decision(db, sim.world(db))
            transport = sim.provider
            transport.complete(SYSTEM, observation, schema(choices), config)
            first = transport.payloads[0]
            different = json.loads(observation)
            different["recent_outcomes"] = [{"event_id": 99, "kind": "idle", "outcome": "Waited."}]
            transport.complete(SYSTEM, json.dumps(different), schema(choices), config)
            second = transport.payloads[1]
            different["recent_outcomes"] = [{"event_id": 99, "kind": "inspect", "outcome": "Inspected a desk."}]
            transport.complete(SYSTEM, json.dumps(different), schema(choices), config)
            third = transport.payloads[2]
        finally:
            sim.stop()
        source_hash = file_hash(fixture)
        profile = {"model": first["model"], "think": first["think"], "options": first["options"],
                   "system_sha256": sha(SYSTEM.encode("utf-8")),
                   "first_choices_sha256": sha(encoded(sorted(choices))),
                   "first_schema_sha256": sha(encoded(first["format"])),
                   "identity": {"name": "Cedar", "description":
                                "I have been learning this place and keeping a few notes about it."},
                   "stream": first["stream"], "keep_alive": first["keep_alive"]}
        manifest = {"format": FORMAT, "synthetic": True,
                    "fixture": {"database": "fixture.sqlite3", "sha256": source_hash},
                    "profile": profile, "arms": []}
        for arm, payloads in (("off", [first, second]), ("on", [first, third])):
            path = self.root / f"{arm}.jsonl"
            rows = [{"arm": arm, "ordinal": index, "phase": "decision",
                     "fixture_sha256": source_hash, "input": payload}
                    for index, payload in enumerate(payloads, start=1)]
            path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            manifest["arms"].append({"arm": arm, "wire": path.name, "sha256": file_hash(path),
                                     "fixture_sha256": source_hash})
        if preflight:
            path = self.root / "preflight.jsonl"
            path.write_text(json.dumps({"arm": "preflight", "ordinal": 1, "phase": "preflight",
                                        "input": first}) + "\n", encoding="utf-8")
            manifest["preflight"] = {"wire": path.name, "sha256": file_hash(path)}
        manifest_path = self.root / "manifest.json"
        manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")
        return manifest_path

    def change_arm(self, manifest_path, change, index=0):
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        arm = manifest["arms"][index]
        path = self.root / arm["wire"]
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        change(rows)
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        arm["sha256"] = file_hash(path)
        manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")

    def test_real_constructed_payloads_match_despite_later_observation_divergence(self):
        manifest = self.build_pair(preflight=True)
        before = {p: file_hash(p) for p in self.root.rglob("*") if p.is_file()}
        result = audit(manifest)
        self.assertEqual([arm["requests"] for arm in result["arms"]], [2, 2])
        self.assertEqual(result["preflight_excluded"], 1)
        self.assertEqual(before, {p: file_hash(p) for p in self.root.rglob("*") if p.is_file()})
        off = [json.loads(line) for line in (self.root / "off.jsonl").read_text().splitlines()]
        on = [json.loads(line) for line in (self.root / "on.jsonl").read_text().splitlines()]
        self.assertEqual(off[0]["input"], on[0]["input"])
        self.assertNotEqual(off[1]["input"]["messages"][1]["content"],
                            on[1]["input"]["messages"][1]["content"])
        self.assertEqual(json.loads((self.root / "off.jsonl").read_text().splitlines()[0])["input"]["model"],
                         "qwen3.8:27b")

    def test_static_profile_schema_identity_and_initial_offer_drift_are_refused(self):
        changes = {
            "model": lambda row: row["input"].__setitem__("model", "other:local"),
            "think": lambda row: row["input"].__setitem__("think", "low"),
            "context": lambda row: row["input"]["options"].__setitem__("num_ctx", 8192),
            "output": lambda row: row["input"]["options"].__setitem__("num_predict", 1600),
            "temperature": lambda row: row["input"]["options"].__setitem__("temperature", 0.9),
            "seed_presence": lambda row: row["input"]["options"].__setitem__("seed", 7),
            "system": lambda row: row["input"]["messages"][0].__setitem__("content", "Changed system"),
            "identity": lambda row: row["input"]["messages"][1].__setitem__(
                "content", json.dumps({**json.loads(row["input"]["messages"][1]["content"]),
                                       "identity": {"name": "Other", "authored_self_description": "Other"}})),
            "schema": lambda row: row["input"].__setitem__("format", {}),
            "initial_offer": self.change_first_offer,
        }
        for case, change in changes.items():
            with self.subTest(case=case):
                self.root = self.root.parent / f"sealed-{case}"
                self.root.mkdir()
                manifest = self.build_pair()
                self.change_arm(manifest, lambda rows: change(rows[0]))
                with self.assertRaises(WireAuditError):
                    audit(manifest)
                self.root = self.root.parent / "sealed"

    @staticmethod
    def change_first_offer(row):
        observation = json.loads(row["input"]["messages"][1]["content"])
        observation["choices"].pop(next(iter(observation["choices"])))
        row["input"]["messages"][1]["content"] = json.dumps(observation)
        row["input"]["format"] = schema(observation["choices"])

    def test_legacy_missing_duplicate_preflight_and_hash_drift_are_refused(self):
        changes = {
            "legacy": lambda rows: rows[0].clear() or rows[0].update(input=rows[1]["input"]),
            "missing_arm": lambda rows: rows[0].pop("arm"),
            "duplicate_ordinal": lambda rows: rows[1].__setitem__("ordinal", 1),
            "preflight_in_arm": lambda rows: rows[0].__setitem__("phase", "preflight"),
            "missing_options": lambda rows: rows[0]["input"].pop("options"),
        }
        for case, change in changes.items():
            with self.subTest(case=case):
                self.root = self.root.parent / f"sealed-{case}"
                self.root.mkdir()
                manifest = self.build_pair()
                self.change_arm(manifest, change)
                with self.assertRaises(WireAuditError):
                    audit(manifest)
                self.root = self.root.parent / "sealed"
        manifest = self.build_pair()
        (self.root / "off.jsonl").write_text("changed\n", encoding="utf-8")
        with self.assertRaisesRegex(WireAuditError, "SHA-256"):
            audit(manifest)

    def test_duplicate_arms_and_empty_wire_are_refused(self):
        manifest = self.build_pair()
        values = json.loads(manifest.read_text(encoding="utf-8"))
        values["arms"][1]["arm"] = "off"
        manifest.write_text(json.dumps(values), encoding="utf-8")
        with self.assertRaises(WireAuditError):
            audit(manifest)
        values["arms"][1]["arm"] = "on"
        path = self.root / "on.jsonl"
        path.write_text("", encoding="utf-8")
        values["arms"][1]["sha256"] = file_hash(path)
        manifest.write_text(json.dumps(values), encoding="utf-8")
        with self.assertRaises(WireAuditError):
            audit(manifest)

    def test_malformed_sealed_json_is_refused_without_input_changes(self):
        manifest = self.build_pair()
        values = json.loads(manifest.read_text(encoding="utf-8"))
        path = self.root / "off.jsonl"
        path.write_text('{"arm":\n', encoding="utf-8")
        values["arms"][0]["sha256"] = file_hash(path)
        manifest.write_text(json.dumps(values), encoding="utf-8")
        before = {p: file_hash(p) for p in self.root.rglob("*") if p.is_file()}
        with self.assertRaises(WireAuditError):
            audit(manifest)
        self.assertEqual(before, {p: file_hash(p) for p in self.root.rglob("*") if p.is_file()})

    def test_missing_frozen_profile_field_is_refused(self):
        manifest = self.build_pair()
        values = json.loads(manifest.read_text(encoding="utf-8"))
        values["profile"].pop("think")
        manifest.write_text(json.dumps(values), encoding="utf-8")
        with self.assertRaisesRegex(WireAuditError, "profile"):
            audit(manifest)


if __name__ == "__main__":
    unittest.main()
