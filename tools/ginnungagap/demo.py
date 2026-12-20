"""Deterministic synthetic Ginnungagap computing and owner-play acceptance demo."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from resident_compute.player import MockPlayerAuthorization
from resident_compute.runtime import WasiRuntime
from yggdrasil.knowledge import LocalArchive
from yggdrasil.resident_computing import GinnungagapOwnerGameGatewayV1
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.world import resident_position
from yggdrasil.world_types import normalize_configuration
from tools.ginnungagap.viewer import render as render_viewer


GAME = '''import json

slot = input("save slot> ").strip()
path = "save-" + slot + ".json"
try:
    with open(path, encoding="utf-8") as source:
        score = json.load(source)["score"]
except FileNotFoundError:
    score = 0
print(f"Original game: saved progress {score}")
while True:
    command = input("move> ").strip().lower()
    if command not in {"north", "finish"}:
        print("Unknown move. Try north or finish.")
        continue
    score += 1
    print(f"Turn {score}: {command}")
    if command == "finish":
        with open(path, "w", encoding="utf-8") as target:
            json.dump({"score": score}, target)
        print("Game complete. Progress saved.")
        break
'''


class SyntheticProvider:
    def cancel(self):
        pass


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def execute(simulation, choice, request_id, **fields):
    with simulation.store.transaction() as db:
        state = simulation.store.state(db)
        return simulation.actions.execute(db, state, {"choice": choice, **fields}, request_id, {})


def computer(simulation, operation, request_id, arguments):
    execute(simulation, "computer_action", request_id, operation=operation, arguments=arguments)
    return simulation.store.state(simulation.store.db).get("computer_observation")


def poll(adapter, runtime_id, execution, request_id, states, timeout=30):
    deadline = time.monotonic() + timeout
    sequence = 0
    latest = None
    while time.monotonic() < deadline:
        latest = adapter.inspect_execution(adapter.context(f"{request_id}-{sequence}", runtime_id), execution)
        sequence += 1
        if latest["state"] in states:
            return latest
        time.sleep(.05)
    raise TimeoutError(f"Execution {execution} did not reach {sorted(states)}; last={latest}")


def output(adapter, runtime_id, execution, request_id):
    page = adapter.read_output(adapter.context(request_id, runtime_id), execution, after=0, budget=4096)
    return "".join(event["text"] for event in page["events"]), page


def poll_owner(gateway, session, owner_id, execution, request_id, states, timeout=30):
    deadline = time.monotonic() + timeout
    sequence = 0
    latest = None
    while time.monotonic() < deadline:
        latest = gateway.status(session, owner_id, execution, f"{request_id}-{sequence}")
        sequence += 1
        if latest["state"] in states:
            return latest
        if latest["state"] in {"runtime_error", "failed", "cancelled", "completed"}:
            environment, _, _, _ = gateway.bridge._session(session)
            diagnostic = environment.read_output(environment.context(request_id + "-diagnostic"),
                                                 execution, after=0, budget=4096)
            raise RuntimeError(f"Unexpected owner terminal state: {latest}; output={diagnostic['events']}")
        time.sleep(.05)
    raise TimeoutError(f"Owner execution {execution} did not reach {sorted(states)}; last={latest}")


def play_input(simulation, runtime, execution, text, request, *, terminal=False):
    before = time.perf_counter()
    computer(simulation, "program_input", request, {"execution_id": execution, "text": text})
    wanted = {"completed", "runtime_error", "failed", "cancelled"} if terminal else {"waiting_for_input"}
    state = poll(simulation.computer.adapter, simulation.runtime_id, execution, request + "-poll", wanted)
    return state, time.perf_counter() - before


def main(destination: Path, *, observation_sink: list | None = None):
    assets = Path("resident_compute/.runtime")
    runtime = WasiRuntime(None, assets / "python-wasi/python.wasm", assets / "python-wasi/lib")
    require(runtime.available(), "Pinned CPython-WASI runtime is unavailable; run the documented local bootstrap first.")
    report = {"schema": 1, "contract": "YGG-046-06A-END-TO-END-1", "synthetic": True,
              "runtime": "CPython 3.13.15 WASI / embedded Wasmtime 46.0.3", "steps": [], "measurements": {}}
    with TemporaryDirectory(prefix="ygg-046-06a-") as temporary:
        world_path = Path(temporary) / "synthetic-world.sqlite3"
        config = normalize_configuration({"laboratory_mode": True, "computing_enabled": True},
                                         world_type="GINNUNGAGAP", preset="VOID", seed=4606)
        store = Store(world_path, terrain_seed=4606, world_type="GINNUNGAGAP",
                      environment_preset="VOID", world_configuration=config)
        simulation = Simulation(store, SyntheticProvider(), LocalArchive(), held=True, compute_runtime=runtime,
                                installation_id="synthetic-install-046-06a")
        owner_gateway = None
        try:
            world_id, resident_id = store.world_id, store.resident_id
            execute(simulation, "awaken", "awaken", title="Sol", body="I am learning and making an original game.")
            execute(simulation, "read_welcome_letter", "welcome-letter")
            execute(simulation, "computer_open", "computer-open")
            inspected = simulation.store.state(store.db)["computer_observation"]
            require(inspected["execution_enabled"], "The explicit disposable laboratory did not enable the verified runtime.")
            require("file_edit" in inspected["state"]["available_actions"], "Programming capability was not discoverable.")
            with store.lock:
                observation_state = store.state(store.db)
                from yggdrasil.actions import offer
                choices = offer(observation_state, store.db, store, simulation.archive, simulation.habitat,
                                simulation.presence, simulation.research, simulation.ecology.animals,
                                simulation.world_definition)
                serialized_observation = simulation.observation(store.db, observation_state, choices)
            report["measurements"]["computer_observation_bytes"] = len(serialized_observation.encode("utf-8"))
            report["measurements"]["tokenizer_measurement"] = "not performed; value is UTF-8 serialized bytes"
            if observation_sink is not None:
                observation_sink.append({"name": "initial_computer_capabilities", "text": serialized_observation})
            report["steps"].append("created synthetic VOID world; awakened resident; read letter; discovered computer capabilities")

            computer(simulation, "project_create", "create-project", {"name": "first_game", "purpose": "An original interactive exploration game."})
            project = simulation.computer.bridge.active_project
            broken = computer(simulation, "file_create", "create-broken-source",
                              {"project_id": project, "path": "main.py", "text": "if True print(1)\\n"})
            broken_hash = broken["result"]["sha256"]
            started = computer(simulation, "program_run", "syntax-run", {"project_id": project, "entry": "main.py"})
            execution = started["result"]["execution_id"]
            syntax_state = poll(simulation.computer.adapter, simulation.runtime_id, execution, "syntax-status",
                                {"runtime_error", "failed"})
            syntax, _ = output(simulation.computer.adapter, simulation.runtime_id, execution, "syntax-output")
            require("SyntaxError" in syntax, "The runtime did not return a genuine syntax diagnostic.")
            fixed = computer(simulation, "file_edit", "correct-source", {"project_id": project, "path": "main.py",
                "expected_sha256": broken_hash, "start_line": 1, "end_line": 1, "replacement": GAME})
            source_hash = fixed["result"]["sha256"]
            started = computer(simulation, "program_run", "game-run-1", {"project_id": project, "entry": "main.py"})
            execution = started["result"]["execution_id"]
            wait = poll(simulation.computer.adapter, simulation.runtime_id, execution, "game-start", {"waiting_for_input"})
            initial, _ = output(simulation.computer.adapter, simulation.runtime_id, execution, "game-output-0")
            require("save slot>" in initial, "The game did not wait for its first player input.")
            play_input(simulation, runtime, execution, "resident", "resident-slot")
            invalid_state, input_latency = play_input(simulation, runtime, execution, "bad move", "invalid-move")
            play_input(simulation, runtime, execution, "north", "first-turn")
            finished, _ = play_input(simulation, runtime, execution, "finish", "game-finish", terminal=True)
            game_output, _ = output(simulation.computer.adapter, simulation.runtime_id, execution, "game-output-final")
            require(finished["state"] == "completed" and "Unknown move" in game_output
                    and "Game complete" in game_output, "Interactive game did not validate input and complete.")
            personal_save = simulation.computer.adapter.read_file(
                simulation.computer.adapter.context("read-personal-save", simulation.runtime_id), project, "save-resident.json")
            require('"score": 2' in personal_save["text"], "Resident game save was not persisted in its project.")
            saved_progress = computer(simulation, "program_save", "record-game-save",
                                      {"project_id": project, "path": "save-resident.json"})
            require(saved_progress["ok"], f"Resident game progress was not recorded in project history: {saved_progress}")
            first_revision = computer(simulation, "revision_save", "save-first-revision",
                                      {"project_id": project, "label": "Playable game"})["result"]["revision_id"]
            report["steps"].append("wrote and debugged genuine Python; played multiple turns with invalid input; saved game state and revision")
            report["measurements"]["first_interactive_response_seconds"] = round(input_latency, 4)
            report["measurements"]["syntax_run_active_seconds"] = syntax_state["usage"]["active_seconds"]
            report["measurements"]["cold_interpreter_startup_seconds"] = wait["usage"].get("interpreter_startup_seconds")

            computer(simulation, "computer_close", "leave-computer", {})
            execute(simulation, "move:exterior", "explore-exterior")
            for index in range(100):
                execute(simulation, "idle", f"unrelated-{index + 1:03d}")
            execute(simulation, "move:home", "return-home")
            execute(simulation, "computer_open", "return-to-computer")
            reopened = computer(simulation, "project_open", "recover-project-before-restart", {"project_id": project})
            require(reopened["ok"], f"Project reopen failed before service restart: {reopened}")
            with simulation.store.lock:
                state = simulation.store.state(simulation.store.db)
                choices = simulation.prepare_decision(simulation.store.db, state)[1]
                continuity_observation = simulation.observation(simulation.store.db, state, choices)
            continuity = json.loads(continuity_observation)["computer"]["project_continuity"]
            require(continuity["active_project"]["id"] == project,
                    "MIMIR observation did not recover the selected project after unrelated actions.")
            require(continuity["active_project"]["authored_purpose"],
                    "Resident-authored project purpose was absent from the bounded model observation.")
            require(continuity["last_edited_file"] and continuity["current_revision_id"],
                    "Bounded project observation omitted source or current revision facts.")
            require(continuity["saved_progress"], "Bounded project observation omitted resident game saves.")
            report["measurements"]["project_continuity_observation_bytes"] = len(
                continuity_observation.encode("utf-8"))
            if observation_sink is not None:
                observation_sink.append({"name": "project_continuity_after_unrelated_activity",
                                         "text": continuity_observation})
            report["steps"].append("left the computer, explored, completed 100 unrelated simulation decisions, returned and recovered project")

            owner_root = Path(temporary) / "owner-game"
            owner_gateway = GinnungagapOwnerGameGatewayV1(
                simulation.computer.adapter, runtime, owner_root, simulation.runtime_id,
                authorization=MockPlayerAuthorization(allowed=True), execution_enabled=True)
            owner_gateway.publish("publish-first", project, first_revision, "synthetic-owner")
            owner_gateway.close()
            owner_gateway = None
            before_restart = time.perf_counter()
            simulation.stop()
            store = Store(world_path, create=False, expected_world=world_id)
            simulation = Simulation(store, SyntheticProvider(), LocalArchive(), held=True, compute_runtime=runtime,
                                    installation_id="synthetic-install-046-06a")
            report["measurements"]["service_recovery_seconds"] = round(time.perf_counter() - before_restart, 4)
            require(simulation.computer.bridge.active_project == project,
                    f"Current project selection did not recover after restart: {simulation.computer.bridge.active_project}")
            personal_save = simulation.computer.adapter.read_file(
                simulation.computer.adapter.context("read-save-after-restart", simulation.runtime_id), project, "save-resident.json")
            require('"score": 2' in personal_save["text"], "Resident save file did not survive service restart.")
            report["steps"].append("restarted disposable world service; recovered selected project, source, revision and resident save")

            started = computer(simulation, "program_run", "resume-game", {"project_id": project, "entry": "main.py"})
            execution = started["result"]["execution_id"]
            poll(simulation.computer.adapter, simulation.runtime_id, execution, "resume-wait", {"waiting_for_input"})
            play_input(simulation, runtime, execution, "resident", "resume-slot")
            resumed_output, _ = output(simulation.computer.adapter, simulation.runtime_id, execution, "resume-output")
            require("saved progress 2" in resumed_output, "The resumed game did not load its saved progress.")
            resumed_finished, _ = play_input(simulation, runtime, execution, "finish", "resume-finish", terminal=True)
            current = simulation.computer.adapter.read_file(
                simulation.computer.adapter.context("read-current-source", simulation.runtime_id), project, "main.py")
            lines = current["text"].splitlines()
            index = next(i for i, line in enumerate(lines) if line.startswith("print(f\"Original game:"))
            edited = computer(simulation, "file_edit", "edit-after-restart", {"project_id": project, "path": "main.py",
                "expected_sha256": current["sha256"], "start_line": index + 1, "end_line": index + 1,
                "replacement": 'print(f"Original game revision 2: saved progress {score}")\n'})
            second_revision = computer(simulation, "revision_save", "save-second-revision",
                                       {"project_id": project, "label": "Resumed game revision"})["result"]["revision_id"]
            require(second_revision != first_revision, "Incremental edit did not create a new revision.")
            report["steps"].append("resumed saved game after restart, incrementally edited source, and saved a distinct revision")

            owner_gateway = GinnungagapOwnerGameGatewayV1(
                simulation.computer.adapter, runtime, owner_root, simulation.runtime_id,
                authorization=MockPlayerAuthorization(allowed=True), execution_enabled=True)
            games = owner_gateway.shared_games("owner-list", "synthetic-owner")
            require(any(item["revision_id"] == first_revision for item in games["games"]),
                    "Published mock owner game did not survive service restart.")
            owner_gateway.publish("publish-revision-2", project, second_revision, "synthetic-owner")
            project_hash_before_owner = simulation.computer.adapter.project_hash(project)
            session = owner_gateway.start("owner-start", project, second_revision, "synthetic-owner")
            owner_id = "synthetic-owner"
            started = owner_gateway.run(session["session_id"], owner_id)
            owner_execution = started["execution_id"]
            poll_owner(owner_gateway, session["session_id"], owner_id, owner_execution, "owner-start-poll", {"waiting_for_input"})
            owner_gateway.input(session["session_id"], owner_id, owner_execution, "owner")
            poll_owner(owner_gateway, session["session_id"], owner_id, owner_execution, "owner-slot-poll", {"waiting_for_input"})
            owner_gateway.input(session["session_id"], owner_id, owner_execution, "invalid")
            poll_owner(owner_gateway, session["session_id"], owner_id, owner_execution, "owner-invalid-poll", {"waiting_for_input"})
            owner_gateway.input(session["session_id"], owner_id, owner_execution, "finish")
            owner_final = poll_owner(owner_gateway, session["session_id"], owner_id, owner_execution,
                                     "owner-finish-poll", {"completed"})
            owner_save = owner_gateway.save(session["session_id"], owner_id, owner_execution, "save-owner.json")
            owner_events = owner_gateway.output(session["session_id"], owner_id, owner_execution)["events"]
            author_hash_after = simulation.computer.adapter.project_hash(project)
            personal_after_owner = simulation.computer.adapter.read_file(
                simulation.computer.adapter.context("verify-personal-after-owner", simulation.runtime_id), project,
                "save-resident.json")
            require(author_hash_after == project_hash_before_owner,
                    "Owner play changed the resident project or source revision.")
            require('"score": 3' in personal_after_owner["text"], "Owner play changed the resident's personal save.")
            require(any("Game complete" in event["text"] for event in owner_events),
                    "Owner received no genuine game completion output.")
            require(owner_save["saved"] and owner_save["path"] == "save-owner.json",
                    "Owner save was not written to the isolated player project.")
            owner_gateway.end(session["session_id"], owner_id)
            owner_gateway.close()
            owner_gateway = None
            report["steps"].append("published and played the selected revision through mock owner contract with a separate owner save")
            report["identity"] = {"world_id": world_id, "resident_id": resident_id,
                                  "environment_id": simulation.computer.adapter.meta["environment_id"],
                                  "project_id": project, "first_revision_id": first_revision,
                                  "second_revision_id": second_revision, "owner_session_id": session["session_id"]}
            report["measured_usage"] = {"game_execution": resumed_finished["usage"],
                                        "owner_execution": owner_final["usage"]}
            with simulation.store.lock:
                current_state = simulation.store.state(simulation.store.db)
                pending_mail = simulation.store.db.execute(
                    "SELECT count(*) FROM mail WHERE recipient=? AND received IS NULL", (resident_id,)).fetchone()[0]
            report["world_definition"] = simulation.world_definition.presentation()
            report["presentation"] = {"resident": {"place": current_state["place"],
                "position": resident_position(current_state, simulation.world_definition.places),
                "activity": {"kind": current_state["activity"]["kind"],
                             "label": current_state["activity"]["label"]}},
                "computer": simulation.computer.inspect(), "pending_correspondence": pending_mail}
        finally:
            if owner_gateway is not None:
                owner_gateway.close()
            if simulation is not None and not simulation.closed:
                simulation.stop()
    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    viewer = render_viewer(report["world_definition"], report["presentation"], destination.with_suffix(".html"))
    print(json.dumps({"report": str(destination), "viewer": str(viewer),
                      "steps": report["steps"], "measurements": report["measurements"]}, indent=2))


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("evidence/046-06a/end-to-end.json")
    main(target)
