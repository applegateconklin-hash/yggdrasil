"""Focused end-to-end tests for selectable Ginnungagap worlds and the resident computer boundary."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
import time

from resident_compute.runtime import Limits, WasiRuntime
from resident_compute.admission import HostAdmission
from resident_compute.adapter import AdapterError
from tests.support import MockProvider
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.world_types import from_configuration, normalize_configuration
from tools.ginnungagap.validate_viewer import validate as validate_viewer


def wait_for_execution(adapter, runtime_id, execution_id, prefix, states, timeout=30):
    deadline = time.monotonic() + timeout
    sequence = 0
    while time.monotonic() < deadline:
        state = adapter.inspect_execution(adapter.context(f"{prefix}-{sequence}", runtime_id), execution_id)
        sequence += 1
        if state["state"] in states:
            return state
        time.sleep(.05)
    raise AssertionError(f"Execution did not reach {sorted(states)}")


class GinnungagapTests(unittest.TestCase):
    def test_qualification_viewer_uses_responsive_non_overflowing_layout(self):
        result = validate_viewer(Path("evidence/046-06a/end-to-end.html"))
        self.assertTrue(result["responsive_viewport"])
        self.assertTrue(result["shrinkable_grid_tracks"])
        self.assertTrue(result["long_text_wrap"])

    def test_world_resource_limits_reach_private_wasi_runtime(self):
        assets = Path("resident_compute/.runtime")
        runtime = WasiRuntime(None, assets / "python-wasi/python.wasm", assets / "python-wasi/lib")
        if not runtime.available():
            self.skipTest("Pinned CPython-WASI assets are not bootstrapped in this checkout")
        with TemporaryDirectory() as temporary:
            settings = {"laboratory_mode": True, "computing_enabled": True}
            settings["resource_limits"] = dict(normalize_configuration(
                {}, world_type="GINNUNGAGAP", preset="VOID", seed=1)["resource_limits"])
            settings["resource_limits"].update(storage_bytes=8192, file_bytes=4096, output_bytes=1024,
                                                console_bytes=4096, concurrent_programs=1)
            config = normalize_configuration(settings, world_type="GINNUNGAGAP", preset="VOID", seed=1)
            store = Store(Path(temporary) / "world.sqlite3", world_type="GINNUNGAGAP",
                          environment_preset="VOID", world_configuration=config)
            simulation = Simulation(store, MockProvider(), LocalArchive(), held=True, compute_runtime=runtime)
            try:
                adapter = simulation.computer.adapter
                self.assertEqual(adapter.limits.storage_bytes, 8192)
                self.assertEqual(adapter.runtime.limits.storage_bytes, 8192)
                self.assertEqual(adapter.runtime.limits.file_bytes, 4096)
                self.assertEqual(adapter.runtime.limits.output_bytes, 1024)
                self.assertIsNot(adapter.runtime, runtime)
            finally:
                simulation.stop()

    def test_notebook_reads_and_writes_private_persistent_entries(self):
        with TemporaryDirectory() as temporary:
            config = normalize_configuration({}, world_type="GINNUNGAGAP", preset="VOID", seed=10)
            store = Store(Path(temporary) / "world.sqlite3", terrain_seed=10,
                          world_type="GINNUNGAGAP", environment_preset="VOID", world_configuration=config)
            simulation = Simulation(store, MockProvider(), LocalArchive(), held=True)
            try:
                with store.transaction() as db:
                    state = store.state(db)
                    simulation.actions.execute(db, state,
                        {"choice": "awaken", "title": "Rill", "body": "I am here."}, "notebook-awaken", {})
                    choices = simulation.prepare_decision(db, state)[1]
                    self.assertIn("notebook_open", choices)
                    self.assertIn("private notebook entry", choices["reflect"])
                    written = simulation.actions.execute(db, state,
                        {"choice": "reflect", "title": "Blue glass", "body": "I saw blue light."},
                        "notebook-write", {})
                    opened = simulation.actions.execute(db, state,
                        {"choice": "notebook_open"}, "notebook-open", {})
                    self.assertIn("Blue glass", opened.summary)
                    self.assertIn("I saw blue light.", opened.summary)
                    self.assertGreater(written.event, 0)
            finally:
                simulation.stop()

    def test_bounded_project_continuity_reaches_resident_observation(self):
        assets = Path("resident_compute/.runtime")
        runtime = WasiRuntime(None, assets / "python-wasi/python.wasm", assets / "python-wasi/lib")
        if not runtime.available():
            self.skipTest("Pinned CPython-WASI assets are not bootstrapped in this checkout")
        with TemporaryDirectory() as temporary:
            config = normalize_configuration({"laboratory_mode": True, "computing_enabled": True},
                                             world_type="GINNUNGAGAP", preset="VOID", seed=416)
            store = Store(Path(temporary) / "world.sqlite3", terrain_seed=416, world_type="GINNUNGAGAP",
                          environment_preset="VOID", world_configuration=config)
            simulation = Simulation(store, MockProvider(), LocalArchive(), held=True, compute_runtime=runtime)
            try:
                with store.transaction() as db:
                    state = store.state(db)
                    simulation.actions.execute(db, state,
                        {"choice": "awaken", "title": "Mira", "body": "I am learning."}, "continuity-awaken", {})
                    created = simulation.computer.dispatch("project_create",
                        {"name": "resident-project", "purpose": "Finish my small original game."}, "continuity-project")
                    project = created["result"]["project_id"]
                    objective = simulation.computer.dispatch("project_objective", {"project_id": project,
                        "text": "Add another room to the original game."}, "continuity-objective-open")
                    completed_objective = simulation.computer.dispatch("project_objective", {"project_id": project,
                        "objective_id": objective["result"]["objective"]["id"],
                        "text": "Add another room to the original game.", "status": "completed"},
                        "continuity-objective-completed")
                    outstanding = simulation.computer.dispatch("project_objective", {"project_id": project,
                        "text": "Write the ending."}, "continuity-objective-outstanding")
                    first = simulation.computer.dispatch("file_create", {"project_id": project,
                        "path": "main.py", "text": "raise ValueError('remember this error')\n"}, "continuity-source-error")
                    digest = first["result"]["sha256"]
                    simulation.computer.dispatch("revision_save", {"project_id": project, "label": "before fix"},
                                                 "continuity-revision-before")
                    failed = simulation.computer.dispatch("program_run", {"project_id": project, "entry": "main.py"},
                                                          "continuity-run-error")
                    failed_state = wait_for_execution(simulation.computer.adapter, simulation.runtime_id,
                        failed["result"]["execution_id"], "continuity-error", {"runtime_error"})
                    self.assertEqual(failed_state["state"], "runtime_error")
                    edited = simulation.computer.dispatch("file_edit", {"project_id": project, "path": "main.py",
                        "expected_sha256": digest, "start_line": 1, "end_line": 1,
                        "replacement": "print('game is ready')\n"}, "continuity-source-fix")
                    successful_revision = simulation.computer.dispatch("revision_save", {"project_id": project,
                        "label": "working source"}, "continuity-revision-successful-source")
                    passed = simulation.computer.dispatch("program_run", {"project_id": project, "entry": "main.py"},
                                                          "continuity-run-success")
                    passed_state = wait_for_execution(simulation.computer.adapter, simulation.runtime_id,
                        passed["result"]["execution_id"], "continuity-success", {"completed"})
                    self.assertEqual(passed_state["state"], "completed")
                    simulation.computer.dispatch("file_create", {"project_id": project, "path": "save.json",
                        "text": '{"level": 2, "score": 10}\n'}, "continuity-save-file")
                    saved = simulation.computer.dispatch("program_save", {"project_id": project, "path": "save.json"},
                                                         "continuity-program-save")
                    revision = simulation.computer.dispatch("revision_save", {"project_id": project,
                        "label": "working game"}, "continuity-revision-after")
                    waiting_source = simulation.computer.dispatch("file_edit", {"project_id": project,
                        "path": "main.py", "expected_sha256": edited["result"]["sha256"],
                        "start_line": 1, "end_line": 1,
                        "replacement": "choice = input('Which door? ')\nprint(choice)\n"},
                        "continuity-source-interactive")
                    waiting = simulation.computer.dispatch("program_run", {"project_id": project, "entry": "main.py"},
                                                           "continuity-run-waiting")
                    wait_for_execution(simulation.computer.adapter, simulation.runtime_id,
                        waiting["result"]["execution_id"], "continuity-waiting", {"waiting_for_input"})
                    abandoned = simulation.computer.dispatch("project_abandon", {"project_id": project},
                                                             "continuity-abandon")
                    self.assertTrue(abandoned["result"]["abandoned"])
                    simulation.actions.execute(db, state, {"choice": "computer_open"}, "continuity-open", {})
                    choices = simulation.prepare_decision(db, state)[1]
                    observation = simulation.observation(db, state, choices)
                projection = json.loads(observation)["computer"]["project_continuity"]
                self.assertEqual(projection["contract"], "ProjectContinuityObservationV1")
                self.assertEqual(projection["contract_version"], 1)
                self.assertEqual(projection["active_project"]["id"], project)
                self.assertEqual(projection["active_project"]["authored_purpose"], "Finish my small original game.")
                self.assertEqual(projection["active_project"]["status"], "abandoned")
                self.assertEqual(projection["outstanding_objectives"], [{
                    "id": outstanding["result"]["objective"]["id"],
                    "text": "Write the ending.",
                    "updated_utc": outstanding["result"]["objective"]["updated_utc"]}])
                self.assertEqual(objective["result"]["objective"]["id"],
                                 completed_objective["result"]["objective"]["id"])
                self.assertEqual(completed_objective["result"]["objective"]["status"], "completed")
                self.assertEqual(projection["last_edited_file"], "main.py")
                self.assertEqual(projection["last_successful_revision_id"],
                                 successful_revision["result"]["revision_id"])
                self.assertEqual(projection["saved_progress"][-1]["revision_id"], saved["result"]["revision_id"])
                self.assertEqual(projection["previous_revisions"][-1]["id"], revision["result"]["revision_id"])
                self.assertTrue(projection["pending_input"], json.dumps(projection))
                self.assertIn("Which door?", projection["pending_input"])
                self.assertIn("remember this error", projection["relevant_error"]["excerpt"])
                self.assertLessEqual(len(observation.encode("utf-8")),
                                     store.state(db)["config"].get("observation_bytes", 7296))
                prior_runtime = simulation.runtime_id
                world_id, world_path = store.world_id, store.path
                simulation.stop()
                store = Store(world_path, create=False, expected_world=world_id)
                simulation = Simulation(store, MockProvider(), LocalArchive(), held=True, compute_runtime=runtime)
                self.assertNotEqual(simulation.runtime_id, prior_runtime)
                recovered = simulation.computer.continuity_observation()
                self.assertEqual(recovered["active_project"]["id"], project)
                self.assertEqual(recovered["outstanding_objectives"][0]["id"],
                                 outstanding["result"]["objective"]["id"])
            finally:
                simulation.stop()

    def test_seeded_presets_have_non_overlapping_places_and_stable_features(self):
        first = from_configuration(normalize_configuration({}, world_type="GINNUNGAGAP", preset="FRONTIER", seed=81))
        again = from_configuration(normalize_configuration({}, world_type="GINNUNGAGAP", preset="FRONTIER", seed=81))
        void = from_configuration(normalize_configuration({}, world_type="GINNUNGAGAP", preset="VOID", seed=81))
        self.assertEqual(first.environment, again.environment)
        self.assertEqual(first.environment["features"], again.environment["features"])
        self.assertNotEqual(first.environment["features"], void.environment["features"])
        self.assertEqual(set(void.places), {"home", "exterior"})
        self.assertTrue({"meadow", "woodland", "waterside"} <= set(first.places))
        self.assertFalse(first.capabilities["python_execution"])
        self.assertFalse(first.capabilities["world_mutation"])

    def test_computer_bridge_uses_store_identity_and_rejects_execution_without_lab_runtime(self):
        with TemporaryDirectory() as temporary:
            config = normalize_configuration({}, world_type="GINNUNGAGAP", preset="VOID", seed=9)
            store = Store(Path(temporary) / "world.sqlite3", terrain_seed=9,
                          world_type="GINNUNGAGAP", environment_preset="VOID", world_configuration=config)
            simulation = Simulation(store, MockProvider(), LocalArchive(), held=True)
            try:
                self.assertEqual(simulation.world_definition.world_type, "GINNUNGAGAP")
                with store.transaction() as db:
                    state = store.state(db)
                    simulation.actions.execute(db, state,
                        {"choice": "awaken", "title": "Sol", "body": "I am learning."}, "awaken-1", {})
                    choices = simulation.prepare_decision(db, state)[1]
                    self.assertIn("computer_open", choices)
                    self.assertIn("computer_action", choices)
                    simulation.actions.execute(db, state,
                        {"choice": "computer_action", "operation": "project_create",
                         "arguments": {"name": "first_game"}}, "computer-project-1", {})
                    observation = simulation.computer.inspect()
                    self.assertEqual(observation["world_id"], store.world_id)
                    self.assertEqual(observation["resident_id"], store.resident_id)
                    self.assertEqual(observation["state"]["projects"][0]["name"], "first_game")
                    denied = simulation.computer.dispatch("program_run", {"entry": "main.py"}, "run-1")
                    self.assertEqual(denied["error"]["code"], "sandbox_unavailable")
            finally:
                simulation.stop()

    def test_laboratory_action_engine_runs_and_debugs_real_python(self):
        assets = Path("resident_compute/.runtime")
        runtime = WasiRuntime(None, assets / "python-wasi/python.wasm", assets / "python-wasi/lib")
        if not runtime.available():
            self.skipTest("Pinned CPython-WASI assets are not bootstrapped in this checkout")
        with TemporaryDirectory() as temporary:
            config = normalize_configuration({"laboratory_mode": True, "computing_enabled": True},
                                             world_type="GINNUNGAGAP", preset="VOID", seed=12)
            store = Store(Path(temporary) / "world.sqlite3", terrain_seed=12, world_type="GINNUNGAGAP",
                          environment_preset="VOID", world_configuration=config)
            simulation = Simulation(store, MockProvider(), LocalArchive(), held=True, compute_runtime=runtime)
            try:
                with store.transaction() as db:
                    state = store.state(db)
                    simulation.actions.execute(db, state,
                        {"choice": "awaken", "title": "Sol", "body": "I am learning Python."}, "awaken-real", {})
                    simulation.actions.execute(db, state, {"choice": "computer_open"}, "computer-open", {})
                    simulation.actions.execute(db, state,
                        {"choice": "computer_action", "operation": "project_create",
                         "arguments": {"name": "debug_game"}}, "create-project", {})
                    bridge = simulation.computer.bridge
                    project = bridge.active_project
                    created = bridge.dispatch("file_create", {"project_id": project, "path": "main.py",
                        "text": "if True print(1)\n"}, "write-broken")
                    digest = created["result"]["sha256"]

                    def run_and_output(request):
                        started = bridge.dispatch("program_run", {"project_id": project, "entry": "main.py"}, request)
                        execution = started["result"]["execution_id"]
                        deadline = time.monotonic() + 30
                        poll_index = 0
                        while time.monotonic() < deadline:
                            status = simulation.computer.adapter.inspect_execution(
                                simulation.computer.adapter.context("poll-" + request + "-" + str(poll_index),
                                                                    simulation.runtime_id), execution)
                            poll_index += 1
                            if status["state"] not in {"starting", "running", "waiting_for_input"}:
                                break
                            time.sleep(.05)
                        else:
                            self.fail("Genuine CPython-WASI execution did not finish within 30 seconds")
                        output = simulation.computer.adapter.read_output(
                            simulation.computer.adapter.context("out-" + request, simulation.runtime_id),
                            execution, after=0, budget=4096)
                        return status["state"], "".join(event["text"] for event in output["events"])

                    state1, error1 = run_and_output("syntax-run")
                    self.assertIn(state1, {"runtime_error", "failed"})
                    self.assertIn("SyntaxError", error1)
                    edit = bridge.dispatch("file_edit", {"project_id": project, "path": "main.py",
                        "expected_sha256": digest, "start_line": 1, "end_line": 1,
                        "replacement": "raise ValueError('genuine runtime failure')\n"}, "fix-syntax")
                    digest = edit["result"]["sha256"]
                    state2, error2 = run_and_output("runtime-run")
                    self.assertIn(state2, {"runtime_error", "failed"})
                    self.assertIn("ValueError: genuine runtime failure", error2)
                    bridge.dispatch("file_edit", {"project_id": project, "path": "main.py",
                        "expected_sha256": digest, "start_line": 1, "end_line": 1,
                        "replacement": "print('integrated-genuine-python')\n"}, "fix-runtime")
                    state3, output = run_and_output("success-run")
                    self.assertEqual(state3, "completed")
                    self.assertIn("integrated-genuine-python", output)
                    self.assertTrue(simulation.computer.execution_enabled)
            finally:
                simulation.stop()

    def test_three_synthetic_worlds_have_isolated_concurrent_programs_and_admission(self):
        assets = Path("resident_compute/.runtime")
        runtime = WasiRuntime(None, assets / "python-wasi/python.wasm", assets / "python-wasi/lib",
                              Limits(concurrent_programs=3))
        if not runtime.available():
            self.skipTest("Pinned CPython-WASI assets are not bootstrapped in this checkout")
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            admission = HostAdmission(root / "host-admission.sqlite3", host_programs=3, per_world=2, per_resident=2)
            stores = []
            simulations = []
            try:
                midgard = Store(root / "world-a.sqlite3")
                stores.append(midgard)
                sim_a = Simulation(midgard, MockProvider(), LocalArchive(), held=True)
                simulations.append(sim_a)
                configs = [normalize_configuration({"laboratory_mode": True, "computing_enabled": True},
                           world_type="GINNUNGAGAP", preset=preset, seed=27 + index)
                           for index, preset in enumerate(("VOID", "FRONTIER"))]
                sims = []
                for index, (preset, config) in enumerate(zip(("VOID", "FRONTIER"), configs)):
                    store = Store(root / f"world-{index + 2}.sqlite3", terrain_seed=27 + index,
                                  world_type="GINNUNGAGAP", environment_preset=preset, world_configuration=config)
                    stores.append(store)
                    sim = Simulation(store, MockProvider(), LocalArchive(), held=True, compute_runtime=runtime,
                                     compute_admission=admission, installation_id="shared-synthetic-install")
                    simulations.append(sim)
                    sims.append(sim)
                sim_b, sim_c = sims
                world_c_id = sim_c.store.world_id
                world_c_path = sim_c.store.path
                stale_c_context = sim_c.computer.adapter.context("stale-c-before-restart", sim_c.runtime_id)
                self.assertIsNone(sim_a.computer)
                self.assertEqual(len({item.store.world_id for item in simulations}), 3)
                self.assertEqual(len({item.store.resident_id for item in simulations}), 3)

                def make_project(sim, code, suffix):
                    bridge = sim.computer.bridge
                    project = bridge.dispatch("project_create", {"name": "first_game"}, f"project-create-{suffix}")["result"]["project_id"]
                    bridge.dispatch("file_create", {"project_id": project, "path": "main.py", "text": code}, f"file-create-{suffix}")
                    started = bridge.dispatch("program_run", {"project_id": project, "entry": "main.py"}, f"program-run-{suffix}")
                    return project, started["result"]["execution_id"]

                project_b, run_b = make_project(sim_b, "input('world B> ')\n", "B")
                project_c, run_c = make_project(sim_c, "input('world C> ')\n", "C")
                self.assertNotEqual(project_b, project_c)
                self.assertEqual(sim_b.computer.adapter.read_file(
                    sim_b.computer.adapter.context("b-file", sim_b.runtime_id), project_b, "main.py")["text"],
                    "input('world B> ')\n")
                self.assertEqual(sim_c.computer.adapter.read_file(
                    sim_c.computer.adapter.context("c-file", sim_c.runtime_id), project_c, "main.py")["text"],
                    "input('world C> ')\n")
                self.assertEqual(wait_for_execution(sim_b.computer.adapter, sim_b.runtime_id, run_b, "b-wait",
                                      {"waiting_for_input"})["state"], "waiting_for_input")
                self.assertEqual(wait_for_execution(sim_c.computer.adapter, sim_c.runtime_id, run_c, "c-wait",
                                      {"waiting_for_input"})["state"], "waiting_for_input")
                self.assertEqual(admission.snapshot()["host_active"], 2)
                sim_c.stop()
                stores.remove(sim_c.store)
                sim_c = None
                self.assertEqual(sim_b.computer.adapter.inspect_execution(
                    sim_b.computer.adapter.context("b-still-running", sim_b.runtime_id), run_b)["state"], "waiting_for_input")
                self.assertEqual(admission.snapshot()["host_active"], 1)
                sim_c = Simulation(Store(world_c_path, create=False, expected_world=world_c_id), MockProvider(),
                                   LocalArchive(), held=True, compute_runtime=runtime,
                                   compute_admission=admission, installation_id="shared-synthetic-install")
                simulations.append(sim_c)
                self.assertEqual(sim_c.computer.bridge.active_project, project_c)
                with self.assertRaises(AdapterError) as stale:
                    sim_c.computer.adapter.list_projects(stale_c_context)
                self.assertEqual(stale.exception.code, "stale_runtime")
                recovered = sim_c.computer.adapter.inspect_execution(
                    sim_c.computer.adapter.context("c-interrupted-state", sim_c.runtime_id), run_c)
                self.assertEqual(recovered["state"], "service_interruption")
                recovered_run = sim_c.computer.bridge.dispatch(
                    "program_run", {"project_id": project_c, "entry": "main.py"}, "run-after-c-restart")
                run_c_after_restart = recovered_run["result"]["execution_id"]
                self.assertEqual(wait_for_execution(sim_c.computer.adapter, sim_c.runtime_id, run_c_after_restart,
                                      "c-restarted-wait", {"waiting_for_input"})["state"], "waiting_for_input")
                self.assertEqual(sim_b.computer.adapter.inspect_execution(
                    sim_b.computer.adapter.context("b-still-running-after-c-restart", sim_b.runtime_id), run_b)["state"],
                    "waiting_for_input")
                self.assertEqual(admission.snapshot()["host_active"], 2)

                error_project = sim_b.computer.bridge.dispatch(
                    "project_create", {"name": "failure-project"}, "project-create-error")["result"]["project_id"]
                sim_b.computer.bridge.dispatch("file_create", {"project_id": error_project, "path": "main.py",
                    "text": "raise RuntimeError('world B failure')\n"}, "file-create-error")
                failed = sim_b.computer.bridge.dispatch("program_run", {"project_id": error_project, "entry": "main.py"},
                                                        "run-error")
                failure_id = failed["result"]["execution_id"]
                failure_state = wait_for_execution(sim_b.computer.adapter, sim_b.runtime_id, failure_id, "b-failure",
                                     {"runtime_error", "failed"})
                self.assertEqual(failure_state["state"], "runtime_error")
                self.assertEqual(sim_c.computer.adapter.inspect_execution(
                    sim_c.computer.adapter.context("c-still-isolated", sim_c.runtime_id), run_c_after_restart)["state"],
                    "waiting_for_input")
                self.assertIn("world B", sim_b.computer.adapter.read_file(
                    sim_b.computer.adapter.context("b-saved-after-failure", sim_b.runtime_id), project_b,
                    "main.py")["text"])
                self.assertIn("world C", sim_c.computer.adapter.read_file(
                    sim_c.computer.adapter.context("c-saved-after-failure", sim_c.runtime_id), project_c,
                    "main.py")["text"])
                self.assertEqual(sim_a.world_definition.world_type, "MIDGARD")
                self.assertFalse(sim_a.world_definition.capabilities["computer"])
                self.assertEqual(admission.snapshot()["host_active"], 2)
            finally:
                for sim in reversed(simulations):
                    if not sim.closed:
                        sim.stop()
                admission_state = admission.snapshot()
                self.assertEqual(admission_state["host_active"], 0)


if __name__ == "__main__":
    unittest.main()
