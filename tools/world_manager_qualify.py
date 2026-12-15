"""Exercise World Manager in installed Windows Chrome against a disposable backend."""

import argparse
from contextlib import ExitStack, closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from tests.support import MockProvider, until
from tools.local_api import local_request
from tools.smoke import command
from yggdrasil.knowledge import LocalArchive
from yggdrasil.server import LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.world_manager import WorldManager, selected_world


def run(origin, out):
    with sync_playwright() as agent:
        browser = agent.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1420, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("dialog", lambda dialog: dialog.accept())
        page.goto(origin)
        expect(page.locator("#connection")).to_have_text("Local world online")
        page.get_by_role("button", name="Administrator", exact=True).click()
        page.get_by_role("button", name="World Manager", exact=True).click()
        expect(page.get_by_role("heading", name="Original world", exact=True)).to_be_visible()
        page.get_by_label("Checkpoint name").fill("Arrival")
        page.get_by_role("button", name="Save checkpoint", exact=True).click()
        expect(page.get_by_label("Saved checkpoint")).to_contain_text("Arrival")
        with page.expect_navigation(wait_until="domcontentloaded"):
            page.get_by_role("button", name="Restart simulation", exact=True).click()
        expect(page.get_by_role("heading", name="World Manager", exact=True)).to_be_visible()
        expect(page.locator("#resident-name")).to_have_text("Alder")
        expect(page.get_by_label("Saved checkpoint")).to_contain_text("Arrival")
        with page.expect_navigation(wait_until="domcontentloaded"):
            page.get_by_role("button", name="Restore checkpoint", exact=True).click()
        expect(page.get_by_label("Saved checkpoint")).to_contain_text("Before checkpoint restore")
        page.get_by_label("World name", exact=True).fill("Copper Grove")
        page.get_by_label("Terrain", exact=True).select_option("custom")
        page.get_by_label("Terrain seed", exact=True).fill("1138")
        page.get_by_role("button", name="Create another world").click()
        expect(page.get_by_role("heading", name="Copper Grove")).to_be_visible()
        state = local_request(origin, "/api/state", mode="admin")
        assert state["identity"]["name"] == "Alder"
        with page.expect_navigation(wait_until="domcontentloaded"):
            page.get_by_role("button", name="Switch to Copper Grove").click()
        expect(page.get_by_text("Copper Grove · Terrain seed 1138", exact=True)).to_be_visible()
        expect(page.locator("#resident-name")).to_have_text("Willow")
        page.get_by_label("World name", exact=True).fill("Second Grove")
        page.get_by_label("Terrain", exact=True).select_option("reuse")
        with page.expect_navigation(wait_until="domcontentloaded"):
            page.get_by_role("button", name="Start fresh and archive current world").click()
        expect(page.get_by_text("Second Grove · Terrain seed 1138", exact=True)).to_be_visible()
        expect(page.get_by_text("Archived · Willow", exact=False)).to_be_visible()
        page.screenshot(path=out / "world-manager.png", full_page=True)
        with page.expect_navigation(wait_until="domcontentloaded"):
            page.get_by_role("button", name="Switch to Original world").click()
        expect(page.locator("#resident-name")).to_have_text("Alder")
        assert not errors, errors
        browser.close()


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
        report["checks"] = ["checkpoint preview and save", "same identity after restart", "verified pre-restore checkpoint",
                            "separate creation", "switch and new awakening", "archive previous world", "return to original",
                            "launcher selection resolution", "no browser errors"]
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
