"""Exercise World Manager in installed Windows Chrome against a disposable backend."""

import argparse
from contextlib import ExitStack, closing
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from tests.support import MockProvider, until
from tools.local_api import local_request
from tools.smoke import command
from yggdrasil.knowledge import LocalArchive
from yggdrasil.server import LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.world_manager import WorldManager, selected_world
from yggdrasil.cognitive import SWITCHES


def run(origin, out):
    candidates = [
        Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
    ]
    chrome = next((item for item in candidates if item.is_file()), None)
    if chrome is None:
        raise RuntimeError("Google Chrome is unavailable for the isolated browser qualification.")
    script = Path(__file__).with_name("world_manager_browser_qualify.mjs")
    subprocess.run(["node", str(script), origin, str(out), str(chrome)], check=True,
                   cwd=Path(__file__).resolve().parents[1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    report = {"source": command(["git", "rev-parse", "HEAD"]),
              "working_tree_dirty": bool(command(["git", "status", "--porcelain"])),
              "browser": "Installed Google Chrome in headless Windows mode, mock cognition"}
    with ExitStack() as cleanup:
        directory = Path(cleanup.enter_context(TemporaryDirectory()))
        base = directory / "world.sqlite3"
        with closing(Store(base)) as store, store.transaction() as db:
            state = store.state(db)
            state["config"]["paused"] = True
            store.save(db, state)
        manager = cleanup.enter_context(closing(WorldManager(base)))
        def make_world(store):
            title = "Alder" if store.path == base else "Willow"
            provider = MockProvider([{"choice": "awaken", "title": title, "body": "I live in the qualifying world."}])
            return Simulation(store, provider, LocalArchive(), held=True)

        original = manager.start(make_world)
        original.release_hold()
        original.admin("step", {})
        until(lambda: original.snapshot()["identity"])
        server = cleanup.enter_context(LocalServer(0, original, ollama_port=1))
        server.manager = manager
        server.make_world = make_world
        server.prepare_world = lambda world: None
        server.attach_world = lambda simulation, access: setattr(server, "sim", simulation)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        cleanup.callback(thread.join, 3)
        cleanup.callback(server.shutdown)
        run(server.origin, args.output)
        assert selected_world(base)[1] == original.store.world_id
        browser_report = json.loads((args.output / "browser-report.json").read_text(encoding="utf-8"))
        world = manager.find(browser_report["created_world_id"])
        fresh = manager.verify_world(world)
        assert world.id != original.store.world_id
        assert all(fresh["config"]["cognitive"][key] for key in SWITCHES)
        assert fresh["config"]["model"] == "qwen3.8:27b"
        report["checks"] = ["browser create/resume UI", "full and baseline profile controls", "unique empty world",
                            "all seven features persisted", "model profile persisted", "original selection restored",
                            "empty resident state reported before resume", "disposable source world identity and history retained"]
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
