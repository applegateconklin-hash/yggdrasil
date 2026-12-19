"""Exercise the normal Windows application and real local Ollama through its owner API."""

import argparse
import json
import sqlite3
import subprocess
import time
from contextlib import closing
from pathlib import Path

from tests.support import until
from tools.smoke import ROOT, command, request, start_server, stop_server, wait_for_server
from yggdrasil.knowledge import LocalArchive
from yggdrasil.store import Store
from yggdrasil.world import PLACES, route

TOKEN = "Apricot Finch"
INTRODUCTION = (
    "I keep a small paper boat called Apricot Finch. The name reminds me of my way here. "
    "What caught your attention in Birch Crossing today?"
)
DOCUMENT_REQUEST = (
    "If this interests you, I would enjoy reading a short shared document called Crossing Sketch. "
    "Use the local computer in The Hearth to write and share it as an actual document we can open."
)


class LiveQualification:
    def __init__(self, port, output, browser):
        self.port, self.output, self.browser_available = port, output, browser
        self.report = {"source_commit": command(["git", "rev-parse", "HEAD"]),
                       "working_tree_dirty_at_start": bool(command(["git", "status", "--porcelain"])),
                       "checks": {}, "notes": [], "decisions": []}
        self.visitor_location = "arrival"

    def check(self, key, value, note=None):
        self.report["checks"][key] = value
        if note:
            self.report["notes"].append(note)
        print(f"{key}: {value}", flush=True)

    def get(self, name="state"):
        return request(self.port, "/api/" + name)

    def history(self):
        history = self.get("events")
        while len(history) and history[-1]["id"] > 1:
            older = self.get("events?before=" + str(history[-1]["id"]))
            if not older:
                break
            history.extend(older)
        return history

    def post(self, action, data=None):
        return request(self.port, "/api/" + action, data or {})

    def screenshot(self, label, visitor=False):
        if not self.browser_available:
            return
        from playwright.sync_api import expect, sync_playwright
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome")
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            browser_errors = []
            page.on("pageerror", lambda error: browser_errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{self.port}")
            expect(page.locator("#connection")).to_have_text("Local world online")
            if visitor:
                page.get_by_role("button", name="Visitor", exact=True).click()
                expect(page.get_by_role("heading", name="Birch Crossing", exact=True, level=1)).to_be_visible()
                page.wait_for_timeout(350)
            else:
                expect(page.locator("#resident-name")).not_to_have_text("Awaiting awakening")
            page.screenshot(path=self.output / (label + ".png"), full_page=True)
            browser.close()
        if browser_errors:
            self.report["notes"].extend(browser_errors)
        self.check("real_chrome_" + label, not browser_errors)

    def pause(self):
        self.post("admin/pause")
        until(lambda: not self.get()["status"]["busy"], timeout=125)

    def step(self):
        baseline = self.get()["events"][0]["id"]
        self.post("admin/step")
        def completed():
            state = self.get()
            if state["status"]["busy"] or state["status"]["step_pending"]:
                return False
            events = [event for event in state["events"] if event["id"] > baseline
                      and event["origin"] != "admin"]
            return events if events else False
        events = until(completed, timeout=125)
        self.report["decisions"].extend(reversed(events))
        event = events[0]
        print(f'  {event["id"]} {event["kind"]} {event["summary"]}', flush=True)
        return event

    def walk_axis(self, axis, target):
        for _ in range(100):
            state = self.get()
            distance = target - state["visitor"][axis]
            if abs(distance) <= 6.51:
                return
            step = 1 if distance > 0 else -1
            self.post("visitor/move", {"dx": step if axis == "x" else 0,
                                       "dy": step if axis == "y" else 0})
            time.sleep(.043)
        raise AssertionError(f"Visitor route stalled near {self.get()['visitor']} on axis {axis} toward {target}.")

    def navigate(self, destination):
        if not self.get()["visitor"]["active"]:
            self.post("visitor/enter")
            self.visitor_location = "arrival"
        if self.visitor_location == destination:
            return
        points = route(self.visitor_location, destination)
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            if x0 != x1:
                self.walk_axis("x", x1)
            if y0 != y1:
                self.walk_axis("y", y1)
        self.visitor_location = destination

    def near_resident(self, await_arrival=False):
        self.navigate(self.get()["place"])
        if await_arrival and not self.get()["can_talk"]:
            self.post("admin/resume")
            self.navigate(self.get()["place"])
            until(lambda: self.get()["can_talk"], timeout=24)
            self.pause()

    def reply(self, message, limit=5):
        self.near_resident(await_arrival=True)
        self.post("visitor/say", {"body": message})
        sent = self.get()["messages"][-1]["id"]
        for _ in range(limit):
            self.near_resident()
            self.step()
            state = self.get()
            answers = [m for m in state["messages"] if m["reply_to"] == sent]
            if answers:
                return answers[0]["body"]
        return None

    def first_contact(self):
        greeting = None
        for _ in range(6):
            self.near_resident()
            event = self.step()
            if event["kind"] == "speak":
                greeting = self.get()["messages"][-1]["body"]
                break
        self.check("inhabitant_initiated_without_visitor_message", bool(greeting), greeting)
        reply = self.reply(INTRODUCTION)
        self.check("owner_message_received_contextual_reply", bool(reply), reply)
        self.screenshot("visitor-contact", visitor=True)

    def create_document(self):
        self.reply(DOCUMENT_REQUEST, limit=4)
        document = None
        for attempt in range(9):
            documents = {f"creation-{event['id']}" for event in self.history()
                         if event["kind"] == "write" and "at the local computer." in event["summary"]}
            document = next((item for item in self.get()["creations"] if item["id"] in documents), None)
            if document:
                break
            if attempt < 8:
                self.near_resident()
                self.step()
        if document:
            record = self.get("creations/" + document["id"])
            document = record
        self.check("model_created_terminal_document", bool(document),
                   document and f"Saved {document['title']!r} with {len(document['body'])} characters.")
        return document

    def movement(self):
        def observed():
            return next((event for event in self.history()
                         if event["origin"] == "inhabitant" and event["kind"] == "move"), None)
        move = observed()
        if not move:
            self.reply("If you feel like exploring, would you pick a place and walk there? "
                       "I'll follow at a distance.", limit=3)
            for _ in range(5):
                move = observed()
                if move:
                    break
                self.near_resident()
                self.step()
            move = move or observed()
        self.check("model_selected_movement", bool(move), move and move["summary"])

    def library(self):
        self.navigate("library")
        catalog = self.post("visitor/object", {"id": "shelves", "verb": "browse"})
        selected = catalog["results"][0]
        reading = self.post("visitor/object", {"id": "shelves", "verb": "read", "resource": selected["id"]})
        expected = LocalArchive().read(selected["id"])
        self.check("visitor_browsed_archive_and_read_real_text",
                   len(catalog["results"]) == 100 and reading["reading"]["id"] == selected["id"]
                   and reading["reading"]["body"] == expected["body"])

    def run(self, profile, log):
        # Start the production CMD exactly as the owner would, with a separate database and browser disabled.
        args = ["cmd.exe", "/d", "/c", "Launch-Yggdrasil.cmd", "--no-open", "--port", str(self.port),
                "--data", str(profile)]
        process = subprocess.Popen(args, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            wait_for_server(self.port, process)
            self.check("windows_cmd_launch", True)
            self.check("expected_local_model", "qwen3.8:27b" in self.get("models")["models"])
            first = until(lambda: self.get()["identity"], timeout=125)
            self.check("real_self_selected_identity", bool(first["name"]), f"First self-selected name: {first['name']}.")
            self.screenshot("observer")
            baseline = self.get()["events"][0]["id"]
            def independent_activity():
                state = self.get()
                after = [e for e in state["events"] if e["id"] > baseline and e["origin"] == "inhabitant"]
                return after if len(after) >= 3 else False
            autonomous = until(independent_activity, timeout=150)
            self.report["decisions"].extend(reversed(autonomous))
            self.check("three_independent_world_actions", True)
            if self.browser_available:
                self.check("browser_closed_backend_continued", True)
            self.pause()
            self.first_contact()
            self.library()
            document = self.create_document()
            self.movement()
            before = self.get()
            artifacts = {item["id"] for item in before["creations"]}
            snapshot = self.post("admin/backup")["id"]
            self.check("save_snapshot", snapshot in self.get()["backups"])
        finally:
            stop_server(self.port, process)
        with closing(sqlite3.connect(profile)) as db:
            integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
            stopped = db.execute("SELECT kind FROM events ORDER BY id DESC LIMIT 1").fetchone()[0]
        self.check("clean_shutdown_integrity", integrity == "ok" and stopped == "stop")
        process = start_server(self.port, profile, log)
        try:
            after = wait_for_server(self.port, process)
            self.check("identity_world_and_creations_survived_restart",
                       before["identity"] == after["identity"] and before["place"] == after["place"] and
                       artifacts == {item["id"] for item in after["creations"]})
            if document:
                self.check("terminal_body_survived_restart", self.get("creations/" + document["id"])["body"] == document["body"])
            memory = self.reply("What was the name of the little paper boat I told you I keep?")
            self.check("content_from_previous_visit_recalled_after_restart",
                       bool(memory and TOKEN.casefold() in memory.casefold()), memory)
            self.screenshot("after-restart", visitor=True)
            if "gpt-oss:20b" in self.get("models")["models"]:
                identity = self.get()["identity"]
                self.post("admin/configure", {"model": "gpt-oss:20b", "tokens": 1000})
                result = self.step()
                if result["origin"] != "inhabitant":
                    result = self.step()
                self.check("installed_model_switched_with_identity_preserved",
                           result["origin"] == "inhabitant" and result["details"]["model"] == "gpt-oss:20b" and
                           self.get()["identity"]["id"] == identity["id"] and
                           self.get()["identity"]["name"] == identity["name"])
                self.post("admin/configure", {"model": "qwen3.8:27b", "tokens": 640})
        finally:
            stop_server(self.port, process)

    def record(self, profile):
        with closing(sqlite3.connect(profile)) as db:
            db.row_factory = sqlite3.Row
            self.report["events"] = [dict(row) | {"details": json.loads(row["details"])}
                                     for row in db.execute("SELECT * FROM events ORDER BY id")]
            self.report["messages"] = [dict(row) for row in db.execute("SELECT * FROM messages ORDER BY id")]
            self.report["creations"] = [dict(row) for row in db.execute("SELECT * FROM artifacts ORDER BY event_id")]
        (self.output / "summary.json").write_text(
            json.dumps(self.report, indent=2, ensure_ascii=False), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8768)
    parser.add_argument("--browser", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    profile = (args.output / "world.sqlite3").resolve()
    # A shorter qualification cadence still leaves the resident in control of its choices.
    store = Store(profile)
    try:
        with store.transaction() as db:
            state = store.state(db)
            state["config"]["interval"] = 4
            store.save(db, state)
    finally:
        store.close()
    qualification = LiveQualification(args.port, args.output, args.browser)
    started = time.monotonic()
    try:
        with (args.output / "server.log").open("w", encoding="utf-8") as log:
            qualification.run(profile, log)
    finally:
        qualification.report["elapsed_seconds"] = round(time.monotonic() - started, 2)
        qualification.record(profile)
    if not all(qualification.report["checks"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
