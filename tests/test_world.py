import json
import socket
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

from yggdrasil.actions import Rejected
from yggdrasil.inference import InferenceError, MalformedOutput, Ollama, decode, has_local_weights
from yggdrasil.knowledge import LocalArchive
from yggdrasil.server import LocalHandler, LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.world import OBJECTS, PLACES, route, walkable
from tests.support import MockProvider, local_json, until

WORK = Path(__file__).resolve().parents[1] / "evidence" / "runs"
AWAKEN = {"choice": "awaken", "title": "Linden", "body": "I want to learn what is around this desk."}


def http_fixture_case(label, server, action):
    """Annotate the original client error with a redacted fixture case and server events."""
    with server.diagnostic_lock:
        before = len(server.diagnostic_events)
    try:
        return action()
    except Exception as exc:
        with server.diagnostic_lock:
            events = tuple(server.diagnostic_events[before:])
        exc.add_note(f"HTTP fixture case={label}; server events={events!r}")
        raise


class ObservedLocalHandler(LocalHandler):
    """Test-only wire lifecycle observations; no request or response changes."""

    def record(self, stage, value=None):
        with self.server.diagnostic_lock:
            self.server.diagnostic_events.append((stage, value))

    def setup(self):
        super().setup()
        self.record("connection_open")

    def finish(self):
        try:
            super().finish()
        except BaseException as exc:
            self.record("handler_exception", type(exc).__name__)
            raise
        finally:
            self.record("connection_close")

    def start_response(self, status, mime, length, cookies=(), *, filename=None):
        self.record("response_start", status)
        return super().start_response(status, mime, length, cookies, filename=filename)

    def response(self, status, content, mime="application/json; charset=utf-8", cookies=()):
        super().response(status, content, mime, cookies)
        self.record("response_complete", status)

    def dispatch(self, post):
        try:
            return super().dispatch(post)
        except BaseException as exc:
            self.record("handler_exception", type(exc).__name__)
            raise


class WorldTests(unittest.TestCase):
    def setUp(self):
        WORK.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="world-test-", dir=WORK)
        self.addCleanup(self.temp.cleanup)
        self.file = Path(self.temp.name) / "world.sqlite3"
        self.store = Store(self.file)
        self.archive = LocalArchive()
        self.provider = MockProvider([AWAKEN])
        with self.store.transaction() as db:
            state = self.store.state(db)
            state["config"].update(paused=True, interval=2, retries=0, welcome_letter=False)
            self.store.save(db, state)
            from yggdrasil.welcome import startup_parameters
            db.execute("UPDATE world_metadata SET startup_parameters=? WHERE id=1",
                       (json.dumps(startup_parameters(False)),))
        self.sim = Simulation(self.store, self.provider, self.archive)
        self.addCleanup(lambda: self.sim.stop())

    def decide(self, choice=None):
        if choice is not None:
            self.provider.outputs.append(choice)
        baseline = self.sim.snapshot()["events"][0]["id"]
        self.sim.admin("step", {})
        return until(lambda: self.finished(baseline))

    def finished(self, baseline):
        state = self.sim.snapshot()
        return state if state["events"][0]["id"] > baseline and (
            not state["status"]["busy"] and not state["status"]["step_pending"]) else False

    def walk_to_home(self):
        self.sim.visitor("enter", {})
        for dx, dy, steps in [(0, -1, 23), (-1, 0, 25), (0, -1, 12)]:
            for _ in range(steps):
                self.sim.walk_time = 0
                self.sim.visitor("move", {"dx": dx, "dy": dy})
        return self.sim.snapshot()

    def test_awaken_profile_and_evidence_are_persistent(self):
        first = self.decide()
        identity = first["identity"]
        self.assertEqual(identity["name"], "Linden")
        event = first["events"][0]["id"]
        self.assertEqual(identity["description_event"], event)
        second = self.decide({"choice": "profile", "category": "interest", "title": "Mechanics",
                              "body": "I want to see how the workshop levers compare.", "evidence": event})
        self.assertEqual(second["identity"]["interest"][0]["evidence"], event)
        for category, title in [("project", "Lever notes"), ("preference", "Quiet"),
                                ("goal", "Learn a route"), ("relationship", "Rigr")]:
            self.decide({"choice": "profile", "category": category, "title": title,
                         "body": "I would like to learn a little more.", "evidence": event})
        invalid = self.decide({"choice": "profile", "category": "self", "title": "Me",
                               "body": "An unsupported claim.", "evidence": 999})
        self.assertEqual(invalid["identity"]["description"], AWAKEN["body"])
        self.assertEqual(invalid["events"][0]["kind"], "rejected")
        for category in ("project", "preference", "goal", "relationship"):
            self.assertEqual(len(invalid["identity"][category]), 1)

    def test_browsing_search_reading_and_terminal_document(self):
        self.decide()
        self.assertEqual(len(self.decide({"choice": "browse"})["activity"]["results"]), 8)
        search = self.decide({"choice": "search", "body": "woodwork for beginners"})
        self.assertEqual(search["activity"]["results"][0]["id"], "library-001-ia-woodworkforbegin00grif")
        self.decide({"choice": "read:library-001-ia-woodworkforbegin00grif"})
        writing = self.decide({"choice": "write", "title": "Mechanical notes", "body": "The longer arm trades distance.",
                               "shared": True, "folder": "Experiments"})
        memory = self.provider.calls[-1]["recalled_memory"]
        self.assertTrue(any("Woodwork for beginners" in entry["content"] for entry in memory))
        self.assertEqual(self.provider.calls[-1]["current_reading_or_document"]["id"], "library-001-ia-woodworkforbegin00grif")
        creation = writing["creations"][0]["id"]
        self.assertEqual(self.sim.creation(creation, visitor=True)["folder"], "Experiments")
        self.decide({"choice": f"organize:{creation}", "folder": "Engineering", "shared": False})
        self.assertIsNone(self.sim.creation(creation, visitor=True))
        self.decide({"choice": f"open:{creation}"})
        self.decide({"choice": "reflect", "title": "A margin note", "body": "Thinking about the old ruler."})
        self.assertEqual(self.provider.calls[-1]["current_reading_or_document"]["title"], "Mechanical notes")

    def test_resident_movement_and_workbench(self):
        self.decide()
        state = self.decide({"choice": "move:workshop"})
        self.assertEqual(state["place"], "workshop")
        self.assertEqual(state["activity"]["path"], route("home", "workshop"))
        self.assertGreater(state["activity"]["until"], state["tick"])
        self.assertTrue(all(walkable(x, y) for x, y in state["activity"]["path"]))
        state = self.decide({"choice": "craft", "title": "Small frame", "body": "A diagram of a pegged wooden frame."})
        self.assertEqual(state["creations"][0]["kind"], "craft")
        invalid = self.decide({"choice": "read:book-moth"})
        self.assertEqual(invalid["events"][0]["kind"], "rejected")
        self.assertEqual(invalid["place"], "workshop")

    def test_visitor_arrives_walks_interacts_and_converses(self):
        self.decide()
        with self.assertRaises(Rejected):
            self.sim.visitor("say", {"body": "I have not entered."})
        state = self.walk_to_home()
        self.assertTrue(state["can_talk"])
        self.assertEqual(state["relationship"]["encounters"], 1)
        self.sim.visitor("say", {"body": "My dog Meridian loves the rain."})
        self.provider.outputs.append(
            lambda _system, observation, _schema, _cfg:
            ({"choice": f"reply:{json.loads(observation)['messages'][-1]['id']}",
              "body": "Would Meridian like the garden?"}, {}))
        answer = self.decide()
        self.assertEqual(answer["messages"][1]["body"], "Would Meridian like the garden?")
        self.assertFalse(answer["messages"][0]["pending"])
        self.decide({"choice": "speak", "body": "Rigr, would you show me the trail to the pool?"})
        self.assertEqual(self.sim.snapshot()["messages"][-1]["speaker"], "inhabitant")
        search = self.sim.visitor("object", {"id": "terminal", "verb": "search", "query": "woodwork for beginners"})
        self.assertEqual(search["results"][0]["id"], "library-001-ia-woodworkforbegin00grif")
        read = self.sim.visitor("object", {"id": "terminal", "verb": "read", "resource": "library-001-ia-woodworkforbegin00grif"})
        self.assertTrue(read["reading"]["provenance"])
        with self.assertRaises(Rejected):
            self.sim.visitor("object", {"id": "shelves", "verb": "browse"})
        self.sim.visitor("leave", {})
        self.sim.visitor("enter", {})
        self.assertEqual(self.sim.snapshot()["relationship"]["encounters"], 2)

    def test_memory_limits_and_relevant_retrieval(self):
        self.decide()
        with self.store.transaction() as db:
            world = self.store.state(db)
            for i in range(150):
                event = self.store.event(db, world, "inhabitant", "inspect", f"Entry {i}")
                body = "quartz lupine" if i == 60 else f"Observation number {i}"
                self.store.remember(db, event, "experience", body)
            found = self.store.recall(db, "quartz")
            self.assertLessEqual(len(found), 8)
            self.assertEqual(found[0]["content"], "quartz lupine")
            self.assertIn("quartz lupine", {item["content"] for item in found})
            self.assertNotIn("Observation number 0", {item["content"] for item in found})

    def test_memory_retrieval_prioritizes_the_pending_conversation(self):
        self.decide()
        with self.store.transaction() as db:
            world = self.store.state(db)
            source = self.store.event(db, world, "visitor", "say", "Rigr spoke.")
            self.store.remember(db, source, "conversation", "Rigr said: I keep a small paper boat called Apricot Finch.")
            for _ in range(12):
                event = self.store.event(db, world, "inhabitant", "inspect", "Looked about the crossing.")
                self.store.remember(db, event, "experience", "I walked through Birch Crossing and worked on a sketch.")
            recalled = self.store.recall(db, "Birch Crossing and the shared sketch",
                                         cue="What was the name of the little paper boat I told you I keep?")
        self.assertEqual(recalled[0]["event_id"], source)
        self.assertIn("Apricot Finch", recalled[0]["content"])

    def test_pause_resume_step_and_inference_failure(self):
        self.decide()
        self.assertTrue(self.sim.snapshot()["status"]["paused"])
        self.assertEqual(len(self.provider.calls), 1)
        failure = self.decide(InferenceError("localhost is unavailable"))
        self.assertEqual(failure["status"]["phase"], "unavailable")
        self.assertEqual(failure["identity"]["name"], "Linden")
        self.provider.outputs.append({"choice": "inspect:terminal"})
        self.sim.admin("resume", {})
        until(lambda: self.sim.snapshot()["events"][0]["kind"] == "inspect")
        self.sim.admin("pause", {})
        stable = len(self.provider.calls)
        time.sleep(0.1)
        self.assertEqual(len(self.provider.calls), stable)

    def test_bounded_retries_and_malformed_inference(self):
        self.decide()
        self.sim.admin("configure", {"retries": 1})
        self.provider.outputs.extend([MalformedOutput("invalid JSON"), {"choice": "inspect:terminal"}])
        state = self.decide()
        self.assertEqual(len(self.provider.calls), 3)
        self.assertEqual([e["kind"] for e in state["events"][:2]], ["inspect", "malformed"])

    def test_inflight_response_is_discarded_after_admin_pause(self):
        self.decide()
        started, release = threading.Event(), threading.Event()

        def generation(_system, _observation, _schema, _settings):
            started.set()
            release.wait(3)
            return {"choice": "write", "title": "Stale", "body": "This should not be published."}, {}

        self.provider.outputs.append(generation)
        self.sim.admin("resume", {})
        try:
            self.assertTrue(started.wait(2))
            self.sim.admin("pause", {})
        finally:
            release.set()
        until(lambda: not self.sim.snapshot()["status"]["busy"])
        state = self.sim.snapshot()
        self.assertEqual(state["creations"], [])
        self.assertTrue(state["status"]["paused"])

    def test_real_ollama_client_reports_refused_loopback_without_fallback(self):
        with socket.socket() as unavailable:
            unavailable.bind(("127.0.0.1", 0))
            client = Ollama(unavailable.getsockname()[1])
            state = client.status()
            self.assertEqual(state["models"], [])
            self.assertFalse(state["reachable"])
            with self.assertRaises(InferenceError):
                client.complete("system", "observation", {}, {"model": "qwen3.8:27b"})

    def test_ollama_requires_local_weight_manifest_before_generation(self):
        local = {"model_info": {"architecture": "qwen"},
                 "modelfile": "FROM C:/ollama/models/blobs/sha256-" + "1" * 64}
        self.assertTrue(has_local_weights(local))
        self.assertFalse(has_local_weights(local | {"remote_model": "remote:model"}))
        self.assertFalse(has_local_weights(local | {"modelfile": "FROM external:model"}))
        self.assertFalse(has_local_weights(local | {"modelfile": local["modelfile"] + "\nREMOTE_HOST external"}))

    def test_out_of_world_coordinates_and_host_capabilities_are_rejected(self):
        self.decide()
        self.sim.visitor("enter", {})
        position = self.sim.snapshot()["visitor"]
        for invalid in ({"dx": 9999, "dy": 0}, {"dx": False, "dy": -1}, {"dx": "0", "dy": "1"}):
            with self.assertRaises(Rejected):
                self.sim.visitor("move", invalid)
        self.assertEqual(self.sim.snapshot()["visitor"], position)
        for proposal in ({"choice": "exec:powershell"}, {"choice": "idle", "body": "launch process"},
                         {"choice": "move:../../Windows"}, {"choice": "move:home"}):
            state = self.decide(proposal)
            self.assertEqual(state["events"][0]["kind"], "rejected")
            self.assertEqual(state["place"], "home")
        self.assertEqual(len(self.sim.snapshot()["creations"]), 0)

    def test_restart_and_model_switch_keep_world_and_document(self):
        first = self.decide()
        created = self.decide({"choice": "write", "title": "Letter", "body": "A solid record."})["creations"][0]
        self.sim.admin("configure", {"model": "mock:secondary"})
        self.decide({"choice": "move:garden"})
        self.assertEqual(self.provider.ids[-1], "mock:secondary")
        self.sim.stop()
        time.sleep(.08)
        self.store = Store(self.file)
        self.provider = MockProvider()
        self.sim = Simulation(self.store, self.provider, self.archive)
        after = self.sim.snapshot()
        self.assertEqual(after["identity"], first["identity"])
        self.assertEqual(after["place"], "garden")
        self.assertEqual(after["config"]["model"], "mock:secondary")
        self.assertEqual(self.sim.creation(created["id"])["body"], "A solid record.")
        self.assertEqual(len(self.provider.calls), 0)
        self.assertEqual(after["events"][1]["kind"], "stop")
        with self.store.lock:
            self.assertEqual(self.store.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_snapshot_restore_and_existing_database_safety(self):
        self.decide()
        earlier = self.sim.admin("backup", {})["id"]
        self.decide({"choice": "write", "title": "After snapshot", "body": "This belongs to the newer state."})
        with self.assertRaises(Rejected):
            self.sim.admin("restore", {"id": "../world"})
        saved = self.sim.admin("restore", {"id": earlier})
        self.assertNotEqual(saved["before_restore"], earlier)
        self.assertEqual(self.sim.snapshot()["creations"], [])
        self.sim.admin("restore", {"id": saved["before_restore"]})
        self.assertEqual(self.sim.snapshot()["creations"][0]["title"], "After snapshot")
        with self.assertRaises(RuntimeError):
            Store(self.file)
        foreign = Path(self.temp.name) / "foreign.sqlite3"
        with closing(sqlite3.connect(foreign)) as db, db:
            db.execute("CREATE TABLE owner_data(value TEXT)")
            db.execute("INSERT INTO owner_data VALUES ('preserve')")
        with self.assertRaises(RuntimeError):
            Store(foreign)
        with closing(sqlite3.connect(foreign)) as db:
            self.assertEqual(db.execute("SELECT value FROM owner_data").fetchone()[0], "preserve")

    def test_duplicate_decision_is_committed_once(self):
        self.decide()
        with self.sim.condition, self.store.transaction() as db:
            state = self.sim.world(db)
            action = {"choice": "write", "title": "Once", "body": "A retried delivery."}
            a = self.sim.actions.execute(db, state, action, "a-test-id", {})
            b = self.sim.actions.execute(db, state, action, "a-test-id", {})
            self.assertEqual(a.event, b.event)
        self.assertEqual(len(self.sim.snapshot()["creations"]), 1)

    def test_browser_independent_http_and_origin_boundary(self):
        self.decide()
        with LocalServer(0, self.sim) as server:
            server.diagnostic_lock = threading.Lock()
            server.diagnostic_events = []
            server.RequestHandlerClass = ObservedLocalHandler
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .03})
            thread.start()
            try:
                with urlopen(server.origin, timeout=3) as response:
                    self.assertIn(b'<canvas id="map"', response.read())
                    self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
                initial = local_json(server.origin, "/api/state")
                self.assertEqual(initial["identity"]["name"], "Linden")
                for case, headers in (("denied_origin", {"Origin": "http://example.invalid"}),
                                      ("denied_host", {"Host": "redirect.example.invalid"}),
                                      ("denied_cross_site", {"Sec-Fetch-Site": "cross-site"})):
                    with self.assertRaises(HTTPError) as error:
                        http_fixture_case(case, server,
                                          lambda: local_json(server.origin, "/api/admin/resume", {}, headers))
                    self.assertEqual(error.exception.code, 403)
                with self.assertRaises(HTTPError) as error:
                    http_fixture_case("denied_shell", server,
                                      lambda: local_json(server.origin, "/api/visitor/shell", {"cmd": "echo ignored"}))
                self.assertEqual(error.exception.code, 400)
                self.provider.outputs.append({"choice": "move:library"})
                http_fixture_case("allowed_resume", server,
                                  lambda: local_json(server.origin, "/api/admin/resume", {}))
                until(lambda: self.sim.snapshot()["place"] == "library")
                self.assertTrue(thread.is_alive())
                with server.diagnostic_lock:
                    stages = tuple(server.diagnostic_events)
                for observed in (("response_start", 403), ("response_complete", 403),
                                 ("response_start", 400), ("response_complete", 400),
                                 ("response_start", 200), ("response_complete", 200)):
                    self.assertIn(observed, stages)
            finally:
                server.shutdown()
                thread.join(3)

    def test_http_fixture_case_preserves_original_failure(self):
        from types import SimpleNamespace

        server = SimpleNamespace(diagnostic_lock=threading.Lock(),
                                 diagnostic_events=[("response_start", 403)])
        failure = ConnectionAbortedError(10053, "synthetic client abort")

        def abort():
            with server.diagnostic_lock:
                server.diagnostic_events.append(("connection_close", None))
            raise failure

        with self.assertRaises(ConnectionAbortedError) as caught:
            http_fixture_case("denied_host", server, abort)
        self.assertIs(caught.exception, failure)
        self.assertIn("case=denied_host", failure.__notes__[0])
        self.assertIn("connection_close", failure.__notes__[0])
        self.assertNotIn("response_start", failure.__notes__[0])

    def test_world_contains_required_places_and_objects(self):
        self.assertTrue({"home", "library", "crossroads", "garden", "workshop", "arrival"} <= PLACES.keys())
        self.assertTrue({"bed", "desk", "bookshelf", "terminal", "chest"} <= OBJECTS.keys())
        self.assertTrue(all(item["place"] in PLACES for item in OBJECTS.values()))

    def test_decode_rejects_malformed_and_duplicate_fields(self):
        for invalid in ('{"choice":"idle","choice":"speak"}', "plain text", "", "[]", None):
            with self.assertRaises(MalformedOutput):
                decode(invalid)
        self.assertEqual(decode('{"choice":"idle"}'), {"choice": "idle"})


if __name__ == "__main__":
    unittest.main()
