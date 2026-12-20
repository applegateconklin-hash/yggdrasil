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

SEED_BOOK = LocalArchive().browse()[0]
SEED_EXCERPT = LocalArchive().read(SEED_BOOK["id"])["body"][:32]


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


def draft_retry_checks(page, origin, output):
    composer = page.get_by_role("textbox", name="Message")
    submit = page.get_by_role("button", name="Send", exact=True)
    original_size = page.viewport_size
    page.get_by_role("button", name="Expand conversation").click()
    initial_height = composer.bounding_box()["height"]
    expect(submit).to_be_disabled()
    composer.fill("   ")
    expect(submit).to_be_disabled()
    draft = "\n".join(("Keeping a draft while offline.", "The next line stays.", "So does the third line.",
                       "And this line.", "The fifth line.", "The last line."))
    composer.fill(draft)
    assert initial_height < composer.bounding_box()["height"] <= 161
    page.set_viewport_size({"width": 960, "height": 780})
    page.get_by_role("button", name="Collapse conversation").click()
    expect(composer).to_have_value(draft)
    page.context.set_offline(True)
    try:
        expect(page.locator("#connection")).to_have_text("Backend offline")
        page.get_by_role("button", name="Expand conversation").click()
        expect(composer).to_have_value(draft)
        page.set_viewport_size(original_size)
    finally:
        page.context.set_offline(False)
    expect(page.locator("#connection")).to_have_text("Local world online")
    expect(composer).to_have_value(draft)
    already_delivered = []

    def drop_ack(route):
        response = route.fetch()
        assert response.ok
        already_delivered.append(route.request.post_data_json["request_id"])
        route.abort("failed")

    path = "**/api/visitor/say"
    page.route(path, drop_ack, times=1)
    submit.click()
    expect(page.get_by_text("Delivery not confirmed.", exact=False)).to_be_visible()
    expect(composer).to_have_value(draft)
    page.screenshot(path=output / "conversation-retry.png", full_page=True)
    with page.expect_request(lambda request: request.url.endswith("/api/visitor/say")) as sent:
        submit.click()
    assert [sent.value.post_data_json["request_id"]] == already_delivered
    expect(page.get_by_text("Delivered", exact=True)).to_be_visible()
    expect(composer).to_have_value("")
    messages = local_json(origin, "/api/state")["messages"]
    assert sum(row["body"] == draft for row in messages) == 1
    page.get_by_role("button", name="Collapse conversation").click()
    return True


def commit_ime_text(page, composer, origin, history_count):
    composer.evaluate("""input => {
        input.addEventListener("keydown", event => {
            if (event.key === "Enter" && event.isTrusted && event.isComposing) {
                input.dataset.imeEnter = "trusted";
            }
        });
    }""")
    protocol = page.context.new_cdp_session(page)
    try:
        protocol.send("Input.imeSetComposition", {"text": " \u6728", "selectionStart": 2, "selectionEnd": 2})
        for key_type in ("rawKeyDown", "keyUp"):
            protocol.send("Input.dispatchKeyEvent", {"type": key_type, "key": "Enter", "code": "Enter",
                                                     "windowsVirtualKeyCode": 13})
        expect(composer).to_have_attribute("data-ime-enter", "trusted")
        assert len(local_json(origin, "/api/state")["messages"]) == history_count
        protocol.send("Input.insertText", {"text": " \u68ee"})
    finally:
        protocol.detach()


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
        page.wait_for_function("""() => document.querySelector('#map').getContext('2d')
            .getImageData(570,390,22,22).data.some(channel => channel !== 0)""")
        checks["visible_world"] = True
        art = browser.new_page(viewport={"width": 1200, "height": 1050})
        art.on("pageerror", lambda error: errors.append(str(error)))
        art.goto(origin + "/artwork")
        figures = art.locator("figure canvas")
        expect(figures).to_have_count(34)
        checks["artwork_preview"] = figures.evaluate_all(
            """canvases => canvases.every(canvas => {
                const pixels = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
                const colors = new Set();
                for (let i = 0; i < pixels.length; i += 16) {
                    colors.add(pixels[i] * 65536 + pixels[i + 1] * 256 + pixels[i + 2]);
                }
                return colors.size > 6;
            })"""
        )
        art.screenshot(path=output / "asset-preview.png", full_page=True)
        art.close()
        page.get_by_role("button", name="Administrator").click()
        finish_step(page, origin, "awaken")
        finish_step(page, origin, "browse")
        finish_step(page, origin, "read")
        finish_step(page, origin, "write")
        finish_step(page, origin, "reflect")
        expect(page.get_by_role("button", name="Resume")).to_be_visible()
        page.screenshot(path=output / "administrator.png", full_page=True)
        page.get_by_role("button", name="Observer").click()
        expect(page.get_by_role("heading", name="Alder", exact=True)).to_be_visible()
        page.get_by_role("button", name="Personal Archive").click()
        page.get_by_role("searchbox", name="Search full text").fill("Lantern seed")
        page.get_by_role("button", name="Search archive", exact=True).click()
        page.get_by_role("button", name="Unfiled garden journal").click()
        expect(page.get_by_role("dialog").get_by_text("I wrapped a lantern seed in linen.", exact=False)).to_be_visible()
        page.screenshot(path=output / "personal-archive.png", full_page=True)
        page.get_by_role("button", name="Close reading").click()
        checks["silent_personal_archive"] = True
        page.get_by_role("button", name="Follow inhabitant").click()
        expect(page.get_by_role("button", name="Stop following")).to_be_visible()
        page.get_by_role("button", name="Stop following").click()
        page.get_by_role("button", name="Village", exact=True).click()
        map_view = page.locator("#map")
        bounds = map_view.bounding_box()
        with page.expect_response(lambda reply: "/api/terrain/0/" in reply.url and reply.ok):
            for _ in range(7):
                page.get_by_role("button", name="Zoom out").click()
        page.wait_for_function("""() => performance.getEntriesByType('resource')
            .filter(entry => entry.name.includes('/api/terrain/')).length >= 80""")
        map_view.screenshot(path=output / "midgard-overview.png")
        before = map_view.evaluate("(canvas) => canvas.toDataURL()")
        page.get_by_role("button", name="Zoom in").click()
        page.mouse.move(bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2)
        page.mouse.down()
        page.mouse.move(bounds["x"] + bounds["width"] / 2 + 50, bounds["y"] + bounds["height"] / 2 + 30, steps=6)
        page.mouse.up()
        checks["expanded_region_camera"] = map_view.evaluate("(canvas) => canvas.toDataURL()") != before
        page.get_by_role("button", name="Village", exact=True).click()
        page.get_by_role("button", name="Visitor", exact=True).click()
        expect(page.get_by_role("button", name="Personal Archive")).to_have_count(0)
        page.get_by_role("button", name="Shared", exact=True).click()
        expect(page.get_by_role("button", name="Unfiled garden journal")).to_have_count(0)
        page.get_by_role("button", name="Conversation", exact=True).click()
        page.get_by_role("button", name="Enter as Matthew").click()
        expect(page.get_by_role("heading", name="South Gate", exact=True)).to_be_visible()
        keyboard_walk(page, origin, "ArrowUp", "y", 405, False)
        keyboard_walk(page, origin, "ArrowLeft", "x", 253, False)
        keyboard_walk(page, origin, "ArrowUp", "y", 249, False)
        expect(page.get_by_role("heading", name="The Hearth", exact=True)).to_be_visible()
        checks["visitor_navigation"] = True
        composer = page.get_by_role("textbox", name="Message")
        composer.fill("Do you remember the cedar leaf?")
        page.get_by_role("button", name="Expand conversation").click()
        expect(composer).to_have_value("Do you remember the cedar leaf?")
        expect(page.get_by_role("button", name="I have to go")).to_be_visible()
        expect(page.get_by_role("heading", name="World map")).to_be_visible()
        history = page.locator(".talk-history")
        box = history.bounding_box()
        page.mouse.move(box["x"] + box["width"] - 3, box["y"] + box["height"] - 3)
        page.mouse.down()
        page.mouse.move(box["x"] + box["width"] - 3, box["y"] + box["height"] + 42, steps=6)
        page.mouse.up()
        assert history.bounding_box()["height"] > box["height"]
        expect(page.get_by_role("button", name="I have to go")).to_be_visible()
        transcript = page.locator(".transcript")
        transcript.evaluate("(element) => { element.scrollTop = 30; }")
        history_count = len(local_json(origin, "/api/state")["messages"])
        composer.focus()
        composer.press("End")
        composer.press("Shift+Enter")
        composer.press_sequentially("From the garden.", delay=5)
        expect(composer).to_have_value("Do you remember the cedar leaf?\nFrom the garden.")
        commit_ime_text(page, composer, origin, history_count)
        composed_message = "Do you remember the cedar leaf?\nFrom the garden. \u68ee"
        expect(composer).to_have_value(composed_message)
        assert len(local_json(origin, "/api/state")["messages"]) == history_count
        composer.press("Enter")
        expect(page.get_by_text("Delivered", exact=True)).to_be_visible()
        messages = local_json(origin, "/api/state")["messages"]
        assert [row["body"] for row in messages if row["visit"]] == [composed_message]
        indicator = page.get_by_role("button", name="New messages", exact=False)
        expect(indicator).to_be_visible()
        assert transcript.evaluate("(element) => element.scrollTop") < 100
        indicator.click()
        expect(indicator).to_be_hidden()
        checks["conversation_resize_and_scroll_preservation"] = True
        page.screenshot(path=output / "conversation-expanded.png", full_page=True)
        page.get_by_role("button", name="Collapse conversation").click()
        checks["multiline_enter_once_ime_safe"] = True
        checks["trusted_chromium_composition_and_single_durable_send"] = True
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
        expect(page.get_by_role("dialog").get_by_text(SEED_EXCERPT, exact=False)).to_be_visible()
        page.screenshot(path=output / "reading.png", full_page=True)
        page.get_by_role("button", name="Close reading").click()
        page.get_by_role("button", name="Open shared files").click()
        page.get_by_role("button", name="Window notes").click()
        expect(page.get_by_role("dialog").get_by_text("The cedar leaf catches the light.", exact=True)).to_be_visible()
        page.get_by_role("button", name="Close reading").click()
        checks["catalog_reading_and_shared_document"] = True
        page.get_by_role("button", name="Conversation", exact=True).click()
        checks["conversation_offline_draft_and_ambiguous_ack_retry"] = draft_retry_checks(page, origin, output)
        page.get_by_role("button", name="I have to go", exact=True).click()
        expect(page.get_by_role("button", name="Observer", exact=True)).to_have_attribute("aria-current", "page")
        farewell = local_json(origin, "/api/state")
        assert not farewell["visitor"]["active"]
        assert len([item for item in farewell["events"] if item["kind"] == "leave"]) == 1
        page.get_by_role("button", name="Mailbox").click()
        page.get_by_role("textbox", name="Letter").fill("Would you recommend a book for the garden?")
        page.get_by_role("button", name="Send letter").click()
        expect(page.get_by_text("Would you recommend a book for the garden?", exact=True)).to_be_visible()
        expect(page.get_by_text("Delivered", exact=True).first).to_be_visible()
        assert not local_json(origin, "/api/state")["visitor"]["active"]
        checks["farewell_observer_and_async_mail"] = True
        page.get_by_role("button", name="Administrator").click()
        page.get_by_role("button", name="Stewardship", exact=True).click()
        page.get_by_role("combobox", name="Action", exact=True).select_option("place")
        page.get_by_role("combobox", name="Item", exact=True).select_option("bench")
        page.get_by_role("button", name="Apply to parcel").click()
        expect(page.get_by_text("World change saved.", exact=True)).to_be_visible()
        assert any(item["kind"] == "bench" for item in local_json(origin, "/api/state")["world_items"])
        for label, value in (("Work title", "Archive fixture manuscript"), ("Subject", "Field studies"),
                             ("Source or author", "Synthetic test fixture"), ("License or permission", "Fixture text"),
                             ("Approved text", "A test text about the village.\n\nThe second page explores the clearing.")):
            page.get_by_label(label, exact=True).fill(value)
        page.get_by_role("button", name="Add library work").click()
        expect(page.get_by_text("Library work added.", exact=True)).to_be_visible()
        assert any(item["title"] == "Archive fixture manuscript" for item in local_json(origin, "/api/world")["catalog"])
        page.screenshot(path=output / "stewardship.png", full_page=True)
        checks["stewardship_and_library_addition"] = True
        foundry = local_json(origin, "/api/foundry")
        local_json(origin, "/api/foundry/give", {"world": foundry["world"], "material": "copper",
                                               "quantity": 30, "request_id": "browser-foundry-stock"})
        page.reload()
        expect(page.locator("#connection")).to_have_text("Local world online")
        page.get_by_role("button", name="Visitor", exact=True).click()
        page.get_by_role("button", name="Enter as Matthew").click()
        expect(page.get_by_role("heading", name="South Gate", exact=True)).to_be_visible()
        keyboard_walk(page, origin, "ArrowUp", "y", 405, False)
        keyboard_walk(page, origin, "ArrowRight", "x", 900, True)
        keyboard_walk(page, origin, "ArrowDown", "y", 565, True)
        page.get_by_role("button", name="Interact", exact=True).click()
        page.get_by_role("button", name="Foundry storage", exact=True).click()
        page.get_by_role("button", name="Inspect materials", exact=True).click()
        expect(page.get_by_role("listitem").filter(has_text="Copper")).to_contain_text("30 pieces")
        page.screenshot(path=output / "visitor-foundry-stock.png", full_page=True)
        page.get_by_role("button", name="Conversation", exact=True).click()
        page.get_by_role("button", name="I have to go", exact=True).click()
        expect(page.get_by_role("button", name="Observer", exact=True)).to_have_attribute("aria-current", "page")
        checks["visitor_inspected_live_foundry_stock"] = True
        page.get_by_role("button", name="Administrator").click()
        page.get_by_role("button", name="Controls", exact=True).click()
        page.get_by_role("button", name="Save snapshot").click()
        expect(page.get_by_role("status")).to_contain_text("Saved snapshot-")
        baseline = local_json(origin, "/api/state")
        page.get_by_role("button", name="Resume").click()
        expect(page.get_by_role("button", name="Pause", exact=True)).to_be_enabled()
        event = local_json(origin, "/api/state")["events"][0]["id"]
        page.close()
        browser.close()
        until(lambda: new_event(origin, event, "inspect"), timeout=9)
        checks["browser_closed_backend_continued"] = True
        previous = {animal["id"]: (animal["x"], animal["y"]) for animal in baseline["wildlife"]}
        def wildlife_progress():
            state = local_json(origin, "/api/state")
            return (state["ecology"]["transitions"] > baseline["ecology"]["transitions"]
                    and any((a["x"], a["y"]) != previous[a["id"]] for a in state["wildlife"]))
        checks["wildlife_advanced_without_viewers"] = bool(until(wildlife_progress, timeout=9))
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
        {"choice": "reflect", "title": "Unfiled garden journal",
         "body": "I wrapped a lantern seed in linen.\nI will check it in the morning."},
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
        for i in range(36):
            event = store.event(db, state, "fixture", "historic_dialogue", "Disposable transcript history.")
            db.execute("INSERT INTO messages(event_id,speaker,body) VALUES(?,?,?)",
                       (event, "visitor" if i % 2 else "inhabitant",
                        f"Earlier conversation example {i + 1}. The garden is quiet this afternoon."))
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
