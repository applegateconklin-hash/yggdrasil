"""Run the original game with a scripted synthetic resident/player on disposable data."""

import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

from resident_compute import ExecutionAdapterV1, WasiRuntime


ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "resident_compute" / ".runtime"
GAME = ROOT / "resident_compute" / "examples" / "lantern_gate.py"


def state(adapter, eid, target=None):
    end = time.monotonic() + 8
    while time.monotonic() < end:
        current = adapter.inspect_execution(adapter.context(), eid)["state"]
        if current == target or (target is None and current not in {"starting", "running", "waiting_for_input", "suspended"}):
            return current
        time.sleep(.01)
    raise RuntimeError("Game did not reach the expected state")


def transcript(adapter, eid):
    after = 0
    events = []
    while True:
        page = adapter.read_output(adapter.context(), eid, after=after)
        events.extend(page["events"])
        if not page["more"]:
            return "".join(item["text"] for item in events if item["stream"] == "stdout")
        after = page["next"]


def play(adapter, project, commands):
    eid = adapter.execute(adapter.context(), project, "main.py")["execution_id"]
    for command in commands:
        if state(adapter, eid, "waiting_for_input") != "waiting_for_input":
            raise RuntimeError("The interpreter did not request input")
        adapter.supply_input(adapter.context(), eid, command)
    final = state(adapter, eid)
    if final != "completed":
        raise RuntimeError(f"Game ended as {final}")
    return {"execution_id": eid, "state": final, "input": commands, "output": transcript(adapter, eid)}


def run(output_path):
    runtime = WasiRuntime(ASSETS / "wasmtime/wasmtime-v51.0.2-x86_64-windows/wasmtime.exe",
                          ASSETS / "python-wasi/python.wasm", ASSETS / "python-wasi/lib")
    if not runtime.available():
        raise RuntimeError("Bootstrap the pinned runtime first")
    source = GAME.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="ygg-compute-demo-") as directory:
        root = Path(directory)
        adapter = ExecutionAdapterV1.create_environment(root, "demo-install", "demo-world", "demo-resident", runtime)
        try:
            project = adapter.create_project(adapter.context(), "lantern_gate")["project_id"]
            adapter.write_file(adapter.context(), project, "main.py", source)
            first = play(adapter, project, ["invalid", "look", "cross", "take", "light", "cross", "quit"])
            save = adapter.read_file(adapter.context(), project, "save.json")["text"]
            saved = adapter.save_program_state(adapter.context(), project, "save.json")
            environment_id = adapter.meta["environment_id"]
            adapter.close_environment()
            adapter = ExecutionAdapterV1.open_environment(root, environment_id, "demo-install", "demo-world",
                                                            "demo-resident", runtime)
            replay = play(adapter, project, ["reset", "take", "light", "cross", "quit"])
            cancelled = adapter.execute(adapter.context(), project, "main.py")["execution_id"]
            state(adapter, cancelled, "waiting_for_input")
            cancelled_state = adapter.terminate(adapter.context(), cancelled)["state"]
            report = {"schema": 1, "synthetic": True, "runtime": "CPython 3.13.15 WASI / Wasmtime 51.0.2",
                      "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
                      "first": first, "game_authored_save": json.loads(save),
                      "saved_revision": saved["revision_id"], "replay_after_restart": replay,
                      "cancelled_state": cancelled_state}
        finally:
            if not adapter.closed:
                adapter.destroy_disposable_environment()
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Game victory, restart replay and cancellation verified")


if __name__ == "__main__":
    run(sys.argv[1])
