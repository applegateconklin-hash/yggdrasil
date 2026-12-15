"""Exercise real Archive HTTPS and headless Chrome in a disposable Windows world.

Cognition is deterministic here. This command never contacts Ollama.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from threading import Thread
import time
from urllib.error import HTTPError

from tests.support import MockProvider, until
from tools.local_api import local_request
from tools.smoke import command
from yggdrasil.internet_archive import Settings
from yggdrasil.knowledge import LocalArchive
from yggdrasil.server import LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


PUBLIC_TITLE = ("title", "Pride and Prejudice, a play founded on Jane Austen's novel")
PUBLIC_FIXTURE = Settings(extra=(PUBLIC_TITLE,))


def step(simulation, provider, expected, **fields):
    with simulation.store.lock:
        baseline = simulation.store.events(simulation.store.db, 1)[0]["id"]
    provider.outputs.append({"choice": expected, **fields})
    simulation.admin("step", {})
    def observed():
        state = simulation.snapshot()
        if state["status"]["busy"] or state["status"]["step_pending"]:
            return None
        return next((event for event in state["events"] if event["id"] > baseline and
                     event["origin"] == "inhabitant" and event["details"]["choice"] == expected), None)
    return until(observed, timeout=10)


def wait_public(origin):
    hits = []
    start = time.monotonic()
    while time.monotonic() - start < 55:
        before = time.monotonic()
        report = local_request(origin, "/api/internet-archive", mode="observer")
        hits.append(time.monotonic() - before)
        if not report["pending"]:
            return report, hits
        time.sleep(.2)
    raise TimeoutError("The Archive job did not settle within the qualification time limit.")


def start_world(path, provider):
    store = Store(path)
    with store.transaction() as db:
        state = store.state(db)
        state["config"]["paused"] = True
        state["config"]["model"] = "test:fixture"
        store.save(db, state)
    return Simulation(store, provider, LocalArchive(), research_settings=PUBLIC_FIXTURE)


def retrieve(sim, provider, origin, searches, diagnostics, latency):
    attempted = set()
    for key, label in searches:
        step(sim, provider, "ia_search", topic=key)
        report, calls = wait_public(origin)
        latency.extend(calls)
        with sim.store.lock:
            result_ids = json.loads(sim.store.db.execute("SELECT last_results FROM ia_runtime").fetchone()[0])
        books = {book["id"]: book for book in report["books"]}
        record = {"search": label, "result_count": len(result_ids), "attempts": []}
        diagnostics.append(record)
        candidates = [item for item in result_ids[:6] if item in books and item not in attempted]
        for item in candidates[:3]:
            attempted.add(item)
            step(sim, provider, "ia_inspect:" + item)
            report, calls = wait_public(origin)
            latency.extend(calls)
            attempt = {"id": item, "inspection": report["message"]}
            record["attempts"].append(attempt)
            if not any(row["id"] == item and row["verified"] for row in report["books"]):
                continue
            step(sim, provider, "ia_fetch:" + item)
            report, calls = wait_public(origin)
            latency.extend(calls)
            book = next(row for row in report["books"] if row["id"] == item)
            attempt["retrieval"] = report["message"]
            if book["pages"] > 1:
                return book
    raise AssertionError("No eligible text was retrieved from the bounded public searches.")


def check_browser(origin, output, book):
    from playwright.sync_api import expect, sync_playwright
    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch(channel="chrome", headless=True)
        page = chromium.new_page(viewport={"width": 1440, "height": 960})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(origin)
        expect(page.locator("#connection")).to_have_text("Local world online")
        page.get_by_role("button", name="Internet Archive", exact=True).click()
        expect(page.get_by_role("heading", name="Open book")).to_be_visible()
        expect(page.get_by_text("Passage 2 of", exact=False).first).to_be_visible()
        expect(page.get_by_role("link", name="Internet Archive source").first).to_have_attribute("href", book["url"])
        expect(page.get_by_role("heading", name="Qualification note", exact=True)).to_be_visible()
        page.screenshot(path=output / "observer-reading.png", full_page=True)
        page.get_by_role("button", name="Administrator", exact=True).click()
        expect(page.get_by_role("button", name="Disable online discovery")).to_be_visible()
        page.get_by_role("button", name="Disable online discovery").click()
        expect(page.get_by_role("button", name="Enable online discovery")).to_be_visible()
        try:
            local_request(origin, "/api/internet-archive", mode="visitor")
        except HTTPError as exc:
            if exc.code != 403:
                raise
        else:
            raise AssertionError("Visitor received owner reading records.")
        chromium.close()
        if errors:
            raise AssertionError(errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="A new directory for a disposable world and report.")
    parser.add_argument("--browser", action="store_true", help="Verify installed Chrome in headless mode.")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    path = args.output / "disposable.sqlite3"
    provider = MockProvider()
    results = {"source_commit": command(["git", "rev-parse", "HEAD"]),
               "working_tree_dirty_at_start": bool(command(["git", "status", "--porcelain"])),
               "started_utc": datetime.now(timezone.utc).isoformat(),
               "cognition": "Deterministic fixture. Public HTTP and book text are live.",
               "checks": {}}
    started = time.monotonic()
    sim = start_world(path, provider)
    server = LocalServer(0, sim, ollama_port=1)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        origin = server.origin
        step(sim, provider, "awaken", title="Alder", body="I live beside the crossing.")
        local_request(origin, "/api/admin/archive-access", {"enabled": True})
        public_key = next(key for key, term in PUBLIC_FIXTURE.searches().items() if term == PUBLIC_TITLE)
        searches = [("pride-prejudice", "Pride and Prejudice"), (public_key, PUBLIC_TITLE[1])]
        diagnostics, latency = [], []
        results["checks"]["live_search"] = diagnostics
        record = retrieve(sim, provider, origin, searches, diagnostics, latency)
        key = record["id"]
        results["checks"]["live_text"] = {name: record[name] for name in
            ("id", "title", "author", "url", "rights", "provenance", "file", "downloaded_bytes", "sha256", "pages")}
        results["checks"]["owner_api_responsiveness"] = {"samples": len(latency), "worst_seconds": round(max(latency), 4)}
        step(sim, provider, "ia_open:" + key)
        step(sim, provider, "ia_next")
        step(sim, provider, "ia_bookmark")
        step(sim, provider, "ia_note", title="Qualification note", body="Saved against the exact second passage.")
        step(sim, provider, "ia_shelf:" + key)
        if args.browser:
            check_browser(origin, args.output, record)
            results["checks"]["windows_chrome_headless"] = True
        else:
            local_request(origin, "/api/admin/archive-access", {"enabled": False})
        sim.stop()
        sim = start_world(path, provider)
        report = sim.archive_research()
        assert report["current"]["page"] == 2
        assert report["current"]["id"] == key and not report["enabled"]
        assert report["current"]["passage"]
        assert report["notes"][0]["page"] == 2 and report["bookmarks"][0]["page"] == 1
        assert report["books"][0]["shelf"] == "bookshelf"
        step(sim, provider, "ia_previous")
        assert sim.archive_research()["current"]["page"] == 1
        step(sim, provider, "browse")
        assert len(sim.archive.browse()) >= 8
        results["checks"]["restart_offline_bookmark_note_shelf_seed_catalog"] = True
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
        sim.stop()
        results["elapsed_seconds"] = round(time.monotonic() - started, 2)
        report_path = args.output / "report.json"
        report_path.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(report_path)


if __name__ == "__main__":
    main()
