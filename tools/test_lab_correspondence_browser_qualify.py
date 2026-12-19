"""Qualify per-arm correspondence controls in a disposable standalone browser."""

from contextlib import closing
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from tests.support import MockProvider
from tools.local_api import local_request
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.world_manager import WorldManager


def free_port():
    with closing(socket.socket()) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main():
    output = Path(sys.argv[1]); output.mkdir(parents=True, exist_ok=False)
    chrome = next((item for item in [
        Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
    ] if item.is_file()), None)
    if chrome is None:
        raise RuntimeError("Installed Chrome is unavailable.")
    with TemporaryDirectory() as folder:
        source = Path(folder) / "source.sqlite3"
        with closing(Store(source)) as store, store.transaction() as db:
            state = store.state(db)
            state["config"]["paused"] = True
            store.save(db, state)
        with closing(WorldManager(source)) as manager:
            sim = manager.start(lambda store: Simulation(store, MockProvider(), LocalArchive(), held=True))
            sim.release_hold()
            exported = manager.execute("profile-export", {"world": manager.selection().id,
                "revision": sim.runtime_id}, None, None, None)["config"]
        exported["name"] = "Correspondence comparison"
        exported["device"] = "mock"
        exported["model"] = "mock:fixture"
        exported["decisions"] = 3
        exported["arms"] = [dict(exported["arms"][0], name="Home terminal", correspondence="home_terminal"),
                            dict(exported["arms"][0], name="Portable", correspondence="portable")]
        config_file = Path(folder) / "world-profile.json"
        config_file.write_text(json.dumps(exported), encoding="utf-8")
        port, ollama_port = free_port(), free_port()
        origin = f"http://127.0.0.1:{port}"
        with (output / "server.log").open("w", encoding="utf-8") as log:
            process = subprocess.Popen([sys.executable, "-m", "yggdrasil", "--test-lab-only",
                "--data", str(Path(folder) / "lab.sqlite3"), "--port", str(port),
                "--ollama-port", str(ollama_port), "--no-open"], stdout=log,
                stderr=subprocess.STDOUT, env=os.environ | {"YGG_TEST_LAB_MOCK": "1"})
            try:
                ready = False
                for _ in range(100):
                    if process.poll() is not None:
                        raise RuntimeError("Disposable Test Lab exited before readiness.")
                    try:
                        ready = local_request(origin, "/api/test-lab/ready").get("mode") == "standalone-test-lab"
                        if ready: break
                    except Exception: pass
                    time.sleep(.1)
                if not ready: raise RuntimeError("Disposable Test Lab readiness timed out.")
                subprocess.run(["node", "tools/test_lab_correspondence_browser.mjs", origin,
                                str(output.resolve()), str(chrome), str(config_file)], check=True)
                configs = local_request(origin, "/api/test-lab/configs")["configs"]
                assert len(configs) == 1 and configs[0]["name"] == exported["name"]
                assert [arm["correspondence"] for arm in configs[0]["arms"]] == ["home_terminal", "portable"]
                runs = local_request(origin, "/api/test-lab/runs")["runs"]
                assert len(runs) == 1
                run_id = runs[0]["id"]
                for _ in range(100):
                    state = local_request(origin, f"/api/test-lab/status/{run_id}")
                    if state["state"] in {"COMPLETE", "BLOCKED", "FAILED", "CANCELLED"}:
                        break
                    time.sleep(.1)
                assert state["state"] == "COMPLETE", state.get("error")
                assert [arm["config"]["correspondence"] for arm in state["arms"]] == ["home_terminal", "portable"]
                (output / "mock-run-report.json").write_text(json.dumps({
                    "run_id": run_id, "state": state["state"],
                    "fixture_sha256": state["fixture_sha256"],
                    "correspondence_modes": [arm["config"]["correspondence"] for arm in state["arms"]],
                    "qualified": [arm["qualified"] for arm in state["arms"]],
                    "gpu_inference": False}, indent=2), encoding="utf-8")
                local_request(origin, "/api/test-lab/shutdown", {})
                process.wait(timeout=10)
                assert process.returncode == 0
                (output / "backend-report.json").write_text(json.dumps({
                    "saved_configs": 1, "worlds_loaded": 0, "gpu_inference": False,
                    "graceful_exit": True}, indent=2), encoding="utf-8")
            finally:
                if process.poll() is None:
                    process.terminate(); process.wait(timeout=5)


if __name__ == "__main__":
    main()
