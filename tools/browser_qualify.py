"""Drive installed Chrome against the real web application with deterministic cognition."""

import argparse
import json
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from tests.support import MockProvider, local_json, until
from yggdrasil.knowledge import LocalArchive
from yggdrasil.server import LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from tools.smoke import command

SEED_ARCHIVE = LocalArchive()
SEED_BOOK = SEED_ARCHIVE.browse()[0]
SEED_BOOK_EXCERPT = SEED_ARCHIVE.passage(SEED_BOOK["id"], 0)["body"][:72]


def keyboard_walk(page, origin, key, axis, target, positive):
    page.locator("#map").focus()
    page.keyboard.down(key)
    try:
        until(lambda: (local_json(origin, "/api/state")["visitor"][axis] >= target if positive else
                       local_json(origin, "/api/state")["visitor"][axis] <= target), timeout=9)
    finally:
        page.keyboard.up(key)


def finish_step(page, origin, kind):
    previous = local_json(origin, "/api/state")["events"][0]["id"]
    page.get_by_role("button", name="Single step").click()
    return until(lambda: new_event(origin, previous, kind))


def new_event(origin, previous, kind):
    state = local_json(origin, "/api/state")
    return state if any(e["id"] > previous and e["kind"] == kind for e in state["events"]) else False


def browser_checks(origin, output, headed):
    checks = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=not headed)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(origin)
        expect(page.get_by_role("heading", name="Birch Crossing", exact=True)).to_be_visible()
        expect(page.locator("#connection")).to_have_text("Local world online")
        checks["visible_world"] = page.locator("#map").evaluate(
            "(canvas) => canvas.getContext('2d').getImageData(570,390,22,22).data.some(x => x !== 0)")
        page.get_by_role("button", name="Administrator").click()
        finish_step(page, origin, "awaken")
        finish_step(page, origin, "browse")
        finish_step(page, origin, "read")
        finish_step(page, origin, "write")
        expect(page.get_by_role("button", name="Resume")).to_be_visible()
        page.screenshot(path=output / "administrator.png", full_page=True)
        page.get_by_role("button", name="Observer").click()
        expect(page.get_by_role("heading", name="Alder", exact=True)).to_be_visible()
        page.get_by_role("button", name="Follow inhabitant").click()
        expect(page.get_by_role("button", name="Show entire world")).to_be_visible()
        page.get_by_role("button", name="Show entire world").click()
        page.get_by_role("button", name="Visitor", exact=True).click()
        page.get_by_role("button", name="Enter as Rigr").click()
        expect(page.get_by_role("heading", name="South Gate", exact=True)).to_be_visible()
        keyboard_walk(page, origin, "ArrowUp", "y", 405, False)
        keyboard_walk(page, origin, "ArrowLeft", "x", 253, False)
        keyboard_walk(page, origin, "ArrowUp", "y", 249, False)
        expect(page.get_by_role("heading", name="The Hearth", exact=True)).to_be_visible()
        checks["visitor_navigation"] = True
        page.get_by_role("textbox", name="Message").fill("Do you remember the cedar leaf?")
        page.get_by_role("button", name="Send").click()
        expect(page.get_by_text("Do you remember the cedar leaf?", exact=True)).to_be_visible()
        page.get_by_role("button", name="Administrator").click()
        finish_step(page, origin, "reply")
        page.get_by_role("button", name="Visitor", exact=True).click()
        expect(page.get_by_text("I set it beside the window.", exact=True)).to_be_visible()
        expect(page.locator("#phase")).to_have_text("Autonomy paused")
        page.screenshot(path=output / "visitor.png", full_page=True)
        checks["contextual_interaction_ui"] = True
        page.get_by_role("button", name="Interact").click()
        page.get_by_role("button", name="Local computer").click()
        page.get_by_role("button", name="Browse books").click()
        page.get_by_role("button", name=SEED_BOOK["title"]).click()
        expect(page.get_by_role("dialog").get_by_text(SEED_BOOK_EXCERPT, exact=False)).to_be_visible()
        page.screenshot(path=output / "reading.png", full_page=True)
        page.get_by_role("button", name="Close reading").click()
        page.get_by_role("button", name="Open shared files").click()
        page.get_by_role("button", name="Window notes").click()
        expect(page.get_by_role("dialog").get_by_text("The cedar leaf catches the light.", exact=True)).to_be_visible()
        page.get_by_role("button", name="Close reading").click()
        checks["catalog_reading_and_shared_document"] = True
        page.get_by_role("button", name="Administrator").click()
        page.get_by_role("button", name="Save snapshot").click()
        expect(page.get_by_role("status")).to_contain_text("Saved snapshot-")
        page.get_by_role("button", name="Resume").click()
        expect(page.get_by_role("button", name="Pause", exact=True)).to_be_enabled()
        event = local_json(origin, "/api/state")["events"][0]["id"]
        page.close()
        browser.close()
        until(lambda: new_event(origin, event, "inspect"), timeout=9)
        checks["browser_closed_backend_continued"] = True
        local_json(origin, "/api/admin/pause", {})
        mobile = playwright.chromium.launch(channel="chrome", headless=not headed)
        compact = mobile.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        compact.goto(origin)
        expect(compact.get_by_role("heading", name="Alder", exact=True)).to_be_visible()
        checks["small_screen_no_horizontal_overflow"] = compact.evaluate(
            "document.documentElement.scrollWidth === window.innerWidth")
        compact.screenshot(path=output / "small-screen.png", full_page=True)
        mobile.close()
        checks["page_errors"] = errors
        assert all(result for name, result in checks.items() if name != "page_errors"), checks
        assert not errors, errors
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--headed", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    revision = command(["git", "rev-parse", "HEAD"])
    dirty = bool(command(["git", "status", "--porcelain"]))
    provider = MockProvider([
        {"choice": "awaken", "title": "Alder", "body": "I am interested in the soft light by the window."},
        {"choice": "browse"},
        {"choice": "read:" + SEED_BOOK["id"]},
        {"choice": "write", "title": "Window notes", "body": "The cedar leaf catches the light.",
         "folder": "Observations", "shared": True},
        lambda _system, observation, _schema, _config:
            ({"choice": "reply:" + str(json.loads(observation)["messages"][-1]["id"]),
              "body": "I set it beside the window."}, {}),
        {"choice": "inspect:bed"},
        {"choice": "inspect:desk"},
    ])
    store = Store(args.output / "world.sqlite3")
    with store.transaction() as db:
        state = store.state(db)
        state["config"].update(paused=True, interval=4)
        store.save(db, state)
    sim = Simulation(store, provider, LocalArchive())
    try:
        with LocalServer(0, sim) as server:
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                checks = browser_checks(server.origin, args.output, args.headed)
            finally:
                server.shutdown()
                worker.join()
    finally:
        sim.stop()
    checks["source_commit"] = revision
    checks["working_tree_dirty_at_start"] = dirty
    report = json.dumps(checks, indent=2)
    (args.output / "summary.json").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
