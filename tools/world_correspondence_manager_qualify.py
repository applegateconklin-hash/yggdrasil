"""Exercise World Manager in installed Windows Chrome against a disposable backend."""

import argparse
from contextlib import ExitStack, closing
import json
import os
from pathlib import Path
import sqlite3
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
from yggdrasil.world_manager import WorldManager, checked_path, selected_world
from yggdrasil.cognitive import SWITCHES


def run(origin, out):
    candidates = [
        Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
    ]
    chrome = next((item for item in candidates if item.is_file()), None)
    if chrome is None:
        raise RuntimeError("Google Chrome is unavailable for the isolated browser qualification.")
    script = Path(__file__).with_name("world_correspondence_manager_browser.mjs")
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
        saved = next(item for item in manager.profiles() if item["name"] == "Browser saved profile")
        assert saved["correspondence"] == "portable"
        assert selected_world(base)[1] == original.store.world_id
        browser_report = json.loads((args.output / "browser-report.json").read_text(encoding="utf-8"))
        world = manager.find(browser_report["created_world_id"])
        fresh = manager.verify_world(world)
        assert world.id != original.store.world_id
        assert all(fresh["config"]["cognitive"][key] for key in SWITCHES)
        assert fresh["config"]["model"] == "qwen3.8:27b"
        assert fresh["config"]["correspondence"] == "home_terminal"
        disabled = manager.find(browser_report["welcome_disabled_world_id"])
        disabled_path = checked_path(base, disabled)
        with closing(sqlite3.connect(disabled_path)) as db:
            disabled_state = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])
            disabled_parameters = json.loads(db.execute(
                "SELECT startup_parameters FROM world_metadata WHERE id=1").fetchone()[0])
        with closing(sqlite3.connect(base)) as db:
            enabled_parameters = json.loads(db.execute(
                "SELECT startup_parameters FROM world_metadata WHERE id=1").fetchone()[0])
            welcome_count = db.execute("SELECT count(*) FROM artifacts WHERE kind='welcome_letter'").fetchone()[0]
        assert disabled_state["config"]["welcome_letter"] is False
        assert disabled_parameters["welcome_letter"]["enabled"] is False
        assert enabled_parameters["welcome_letter"]["enabled"] is True
        assert enabled_parameters["welcome_letter"]["letter_version"] == "1"
        assert enabled_parameters["welcome_letter"]["delivered"] is True
        assert welcome_count == 1
        report["checks"] = ["browser create/resume UI", "full and baseline profile controls", "unique empty world",
                            "new-world portable correspondence selector", "existing-world effective correspondence control",
                            "all seven features persisted", "model profile persisted", "original selection restored",
                            "empty resident state reported before resume", "disposable source world identity and history retained",
                            "welcome letter enabled by default, delivered once, and version recorded",
                            "owner can disable the letter and setting persists in both config and startup metadata"]
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
