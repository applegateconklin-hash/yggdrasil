"""Exercise the normal Windows application and real local Ollama through its owner API."""

import argparse
import json
import math
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from tests.support import until
from tools.preserve import capture
from tools.smoke import command, request, start_server, stop_server, wait_for_server
from yggdrasil.ecology import habitat_for
from yggdrasil.simulation import RANGES
from yggdrasil.store import DEFAULTS, Store
from yggdrasil.world import route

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
    def __init__(self, port, output, browser, *, ollama_port=11434, cpu_threads=None,
                 decision_timeout=DEFAULTS["timeout"], endurance=None):
        self.port, self.output, self.browser_available = port, output, browser
        self.ollama_port = ollama_port
        self.cpu_threads = cpu_threads
        self.decision_wait = decision_timeout + 5
        self.autonomy_wait = 150 if cpu_threads is None else 4 * decision_timeout
        self.endurance = endurance
        self.report = {"source_commit": command(["git", "rev-parse", "HEAD"]),
                       "working_tree_dirty_at_start": bool(command(["git", "status", "--porcelain"])),
                       "cpu_threads": cpu_threads, "decision_timeout_seconds": decision_timeout,
                       "checks": {}, "notes": [], "decisions": []}
        self.visitor_location = "arrival"
        self.visit = None
        self.last_presence = 0
        self.habitat = None

    def check(self, key, value, note=None):
        self.report["checks"][key] = value
        if note:
            self.report["notes"].append(note)
        print(f"{key}: {value}", flush=True)

    def get(self, name="state", *, mode=None):
        return request(self.port, "/api/" + name, mode=mode)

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

    def visitor(self, action, **fields):
        if self.visit and action != "enter":
            fields["visit"] = self.visit
        return self.post("visitor/" + action, fields)

    def renew_presence(self):
        if self.visit and time.monotonic() - self.last_presence >= 9:
            self.visitor("presence")
            self.last_presence = time.monotonic()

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
        def ready():
            self.renew_presence()
            return not self.get()["status"]["busy"]
        until(ready, timeout=self.decision_wait)

    def step(self):
        baseline = self.get()["events"][0]["id"]
        self.post("admin/step")
        def completed():
            self.renew_presence()
            state = self.get()
            if state["status"]["busy"] or state["status"]["step_pending"]:
                return False
            events = [event for event in state["events"] if event["id"] > baseline
                      and (event["origin"] == "inhabitant" or event["kind"] in
                           {"rejected", "malformed", "inference_error", "internal_error"})]
            return events if events else False
        events = until(completed, timeout=self.decision_wait)
        self.report["decisions"].extend(reversed(events))
        event = events[0]
        print(f'  {event["id"]} {event["kind"]} {event["summary"]}', flush=True)
        return event

    def walk_to(self, point, position):
        previous = position["x"], position["y"]
        stalled = 0
        for _ in range(300):
            dx, dy = point[0] - position["x"], point[1] - position["y"]
            if math.hypot(dx, dy) <= 10:
                return
            position.update(self.visitor("move", dx=self.direction(dx), dy=self.direction(dy))["visitor"])
            current = position["x"], position["y"]
            stalled = stalled + 1 if current == previous else 0
            if stalled >= 6:
                break
            previous = current
            time.sleep(.043)
        raise AssertionError(f"Visitor route stalled near {previous} on the way to {point}.")

    @staticmethod
    def direction(delta):
        if abs(delta) <= 6.5:
            return 0
        return 1 if delta > 0 else -1

    def navigate(self, destination):
        state = self.get(mode="visitor")
        position = state["visitor"]
        if not state["controls_visit"]:
            entered = self.visitor("enter")
            self.visit, position = entered["visit"], entered["visitor"]
            self.visitor_location = "arrival"
            self.last_presence = time.monotonic()
        else:
            self.visit = state["visit"]
        self.renew_presence()
        if self.visitor_location == destination:
            return
        if self.habitat is None:
            self.habitat = habitat_for(self.get("world")["region"]["seed"])
        points = route(self.visitor_location, destination, clearance=self.habitat.clear)
        if not points:
            raise AssertionError(f"No route from {self.visitor_location} to {destination}.")
        for point in points[1:]:
            self.walk_to(point, position)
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
        sent = self.visitor("say", body=message, request_id=uuid4().hex)["message"]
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
        catalog = self.visitor("object", id="shelves", verb="browse")
        first = catalog["results"][0]
        reading = self.visitor("object", id="shelves", verb="read", resource=first["id"])
        self.check("visitor_browsed_archive_and_read_real_text",
                   reading["reading"]["id"] == first["id"] and
                   len(reading["reading"]["body"].strip()) > 100)

    def run(self, profile, log):
        # Own the backend PID directly. The native shortcut has its own qualification.
        process = start_server(self.port, profile, log, ollama_port=self.ollama_port, cpu_threads=self.cpu_threads)
        try:
            wait_for_server(self.port, process)
            self.check("owned_backend_launch", True)
            self.check("expected_local_model", "qwen3.8:27b" in self.get("models")["models"])
            first = until(lambda: self.get()["identity"], timeout=self.decision_wait)
            self.check("real_self_selected_identity", bool(first["name"]), f"First self-selected name: {first['name']}.")
            self.screenshot("observer")
            if self.endurance:
                self.check("tested_endurance_identity_reopened",
                           (first["id"], first["name"]) == (self.endurance["identity"]["id"],
                                                           self.endurance["identity"]["name"]))
                self.check("three_independent_world_actions", True,
                           "Observed in the completed unattended run before cloning this disposable world.")
            else:
                baseline = self.get()["events"][0]["id"]
                def independent_activity():
                    state = self.get()
                    after = [e for e in state["events"] if e["id"] > baseline and e["origin"] == "inhabitant"]
                    return after if len(after) >= 3 else False
                autonomous = until(independent_activity, timeout=self.autonomy_wait)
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
        self.visit = None
        self.last_presence = 0
        process = start_server(self.port, profile, log, ollama_port=self.ollama_port, cpu_threads=self.cpu_threads)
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


def copy_qualified_endurance(directory, output):
    summary = json.loads((directory / "summary.json").read_text(encoding="utf-8-sig"))
    trees = command(["git", "rev-parse", "HEAD:yggdrasil", "HEAD:web"]).splitlines()
    restart_checks = summary.get("restart_checks", {})
    measured = summary.get("durable_counts", {})
    if (not summary.get("measurement_completed") or summary.get("runtime_seconds", 0) < 1800
            or summary.get("working_tree_dirty_at_start") or summary.get("working_tree_dirty_at_finish")
            or summary.get("source_commit") != summary.get("source_commit_at_finish")
            or summary.get("runtime_trees") != trees or summary.get("model") != "qwen3.8:27b"
            or summary.get("decision_counts", {}).get("awaken") != 1 or summary.get("completed_decisions", 0) < 4
            or measured.get("visits") != 0 or measured.get("messages") != 0
            or not restart_checks or not all(restart_checks.values())):
        raise RuntimeError("Select a completed, unattended Qwen endurance run on these runtime trees.")
    manifest = capture(directory / "world.sqlite3", output, resident=summary["name"])
    return output / "world.sqlite3", {
        "source_commit": summary["source_commit"], "runtime_seconds": summary["runtime_seconds"],
        "completed_decisions": summary["completed_decisions"], "identity": manifest["resident"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8768)
    parser.add_argument("--ollama-port", type=int, default=11434)
    parser.add_argument("--cpu-threads", type=int)
    parser.add_argument("--decision-timeout", type=int, default=DEFAULTS["timeout"])
    parser.add_argument("--endurance-directory", type=Path, help="Clone a completed disposable endurance run for directed interaction.")
    parser.add_argument("--browser", action="store_true")
    args = parser.parse_args()
    if any(not 1 <= port <= 65535 for port in (args.port, args.ollama_port)) or args.port == args.ollama_port:
        parser.error("Use two different ports between 1 and 65535.")
    timeout_min, timeout_max = RANGES["timeout"]
    if not timeout_min <= args.decision_timeout <= timeout_max:
        parser.error(f"Decision timeout must be between {timeout_min} and {timeout_max} seconds.")
    args.output.mkdir(parents=True, exist_ok=False)
    endurance = None
    if args.endurance_directory:
        profile, endurance = copy_qualified_endurance(args.endurance_directory.resolve(), args.output / "profile")
    else:
        profile = (args.output / "world.sqlite3").resolve()
    # A shorter qualification cadence still leaves the resident in control of its choices.
    store = Store(profile)
    try:
        with store.transaction() as db:
            state = store.state(db)
            state["config"].update(interval=4, timeout=args.decision_timeout)
            store.save(db, state)
    finally:
        store.close()
    qualification = LiveQualification(args.port, args.output, args.browser, ollama_port=args.ollama_port,
                                       cpu_threads=args.cpu_threads, decision_timeout=args.decision_timeout,
                                       endurance=endurance)
    if endurance:
        qualification.report["continued_endurance"] = endurance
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
