"""Headless Windows phone-control qualification on a disposable world."""

import argparse
from contextlib import ExitStack, closing
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys

from playwright.sync_api import expect, sync_playwright

from tests.support import until
from tools.local_api import local_request
from tools.release_switch_qualify import ModelFixture, port
from tools.watchtower_qualify import listen, tls_context
from yggdrasil.actions import Actions
from yggdrasil.desktop import load_settings, probe
from yggdrasil.host_control import local_command
from yggdrasil.knowledge import LocalArchive
from yggdrasil.store import Store


class LocalModel(ModelFixture):
    """Installed-model API fixture so this exercise cannot use the owner's Ollama."""

    def do_GET(self):
        if self.path == "/api/version":
            return self.reply({"version": "fixture"})
        return super().do_GET()

    def do_POST(self):
        if self.path != "/api/chat":
            return super().do_POST()
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        choices = json.loads(payload["messages"][-1]["content"])["choices"]
        action = {"choice": "awaken", "title": "Bracken", "body": "A fresh test inhabitant."} if "awaken" in choices else {
            "choice": "idle"}
        self.reply({"done": True, "message": {"content": json.dumps(action)}})


class Proxy(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def forward(self):
        target = self.path.removeprefix("/world-controls") or "/"
        data = self.rfile.read(int(self.headers.get("Content-Length", 0))) if self.command == "POST" else None
        selected = ("Host", "Origin", "Content-Type", "Cookie", "X-Yggdrasil-CSRF",
                    "Sec-Fetch-Site", "Sec-Fetch-Mode", "Sec-Fetch-Dest")
        headers = {key: self.headers[key] for key in selected if key in self.headers}
        with closing(http.client.HTTPConnection("127.0.0.1", self.server.destination, timeout=60)) as upstream:
            upstream.request(self.command, target, data, headers)
            with upstream.getresponse() as result:
                body = result.read()
                self.send_response(result.status)
                for key, value in result.getheaders():
                    if key.lower() not in {"server", "date", "connection", "transfer-encoding"}:
                        self.send_header(key, value)
                self.end_headers()
                self.wfile.write(body)

    do_GET = do_POST = forward


def stop_helper(process):
    if process.poll() is None:
        process.terminate()
        process.wait(timeout=8)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    world = root / "existing.sqlite3"
    with closing(Store(world)) as store, store.transaction() as db:
        world_id = store.world_id
        actions = Actions(store, LocalArchive(store))
        state = store.state(db)
        state["config"]["paused"] = True
        actions.execute(db, state, {"choice": "awaken", "title": "Rowan", "body": "The original synthetic resident."},
                        "fixture-awakening", {})
        actions.execute(db, state, {"choice": "write", "title": "Keep this", "body": "Original preserved writing."},
                        "fixture-creation", {})
        original = store.state(db)["identity"]
    with ExitStack() as scope:
        provider = scope.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), LocalModel))
        listen(scope, provider)
        proxy = scope.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), Proxy))
        proxy.destination = port()
        proxy.socket = tls_context(root).wrap_socket(proxy.socket, server_side=True)
        listen(scope, proxy)
        origin = f"https://localhost:{proxy.server_port}"
        config = root / "desktop.json"
        values = {"port": port(), "ollama_port": provider.server_port, "start_ollama": False, "world": str(world),
                  "world_id": world_id, "watchtower_origin": origin, "watchtower_port": port(),
                  "watchtower_control_port": proxy.destination}
        if len({values[key] for key in ("port", "watchtower_port", "ollama_port", "watchtower_control_port")}) != 4:
            raise RuntimeError("Disposable endpoint ports collided.")
        config.write_text(json.dumps(values), encoding="utf-8")
        settings = load_settings(config)
        log = scope.enter_context((root / "controller.log").open("wb"))
        helper = subprocess.Popen([sys.executable, "-m", "yggdrasil.host_control", "serve", "--config", str(config)],
                                  stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        scope.callback(stop_helper, helper)

        def alive():
            try:
                return local_command(settings, "status")["lineage"] == world_id
            except OSError:
                return False

        until(alive, timeout=12)
        origin_local = settings.url.rstrip("/")

        def shutdown():
            if probe(settings):
                local_request(origin_local, "/api/admin/shutdown", {}, mode="admin")
                until(lambda: probe(settings) is None, timeout=20)

        scope.callback(shutdown)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
            phone = browser.new_page(is_mobile=True, has_touch=True, viewport={"width": 390, "height": 844},
                                     ignore_https_errors=True)
            phone.goto(origin + "/world-controls/")
            expect(phone.get_by_role("status")).to_contain_text("Pair this phone")
            code = local_command(settings, "challenge", {})["code"]
            phone.get_by_label("Pairing code").fill(code)
            phone.get_by_label("Device name").fill("Disposable Android layout")
            phone.get_by_role("button", name="Request world control access").tap()
            expect(phone.get_by_role("status")).to_contain_text("Verify")
            pending, = local_command(settings, "status")["pending"]
            assert pending["confirmation"] in phone.get_by_role("status").inner_text()
            local_command(settings, "approve", {"id": pending["id"]})
            expect(phone.get_by_role("status")).to_have_text("World stopped", timeout=15_000)
            phone.get_by_role("button", name="Start world", exact=True).tap()
            expect(phone.get_by_role("status")).to_have_text("World running", timeout=25_000)
            first = probe(settings)
            def drop_completed_reply(route):
                assert route.fetch().ok
                route.abort()

            phone.route("**/world-controls/api/stop", drop_completed_reply, times=1)
            phone.get_by_role("button", name="Stop world", exact=True).tap()
            expect(phone.get_by_role("status")).to_have_text("World stopped", timeout=30_000)
            assert helper.poll() is None and probe(settings) is None
            phone.get_by_role("button", name="Check last request", exact=True).tap()
            expect(phone.get_by_role("alert")).to_contain_text("host completed that request")
            phone.get_by_role("button", name="Start world", exact=True).tap()
            expect(phone.get_by_role("status")).to_have_text("World running", timeout=25_000)
            assert probe(settings)["pid"] != first["pid"]
            assert local_request(origin_local, "/api/state", mode="admin")["identity"] == original
            phone.get_by_text("Start a fresh world", exact=True).tap()
            phone.get_by_label("New world name").fill("Separate test world")
            phone.get_by_label("Start a separate world").check()
            with phone.expect_request(lambda req: req.url.endswith("/api/fresh")
                                      and req.method == "POST") as fresh_request:
                phone.get_by_role("button", name="Start fresh world", exact=True).tap()
            expect(phone.get_by_role("alert")).to_contain_text("separate world is selected", timeout=30_000)
            assert probe(settings)["world_id"] != world_id
            manager = local_request(origin_local, "/api/world-manager", mode="admin")
            assert any(item["id"] == world_id for item in manager["worlds"])
            repeated = phone.evaluate("""async command => {
              const dial = await fetch('/world-controls/api/state').then(response => response.json());
              return fetch('/world-controls/api/fresh', {method:'POST', headers:{
                'Content-Type':'application/json','X-Yggdrasil-CSRF':dial.csrf
              }, body:JSON.stringify(command)}).then(response => response.json());
            }""", fresh_request.value.post_data_json)
            assert repeated["replayed"] and repeated["world"] == manager["current"]
            assert len(local_request(origin_local, "/api/world-manager", mode="admin")["worlds"]) == len(manager["worlds"])
            with closing(Store(world, create=False, expected_world=world_id)) as original_world:
                assert original_world.state(original_world.db)["identity"] == original
                assert original_world.db.execute("SELECT body FROM artifacts WHERE title='Keep this'").fetchone()[0] == (
                    "Original preserved writing.")
            phone.screenshot(path=root / "phone-controls.png")
            local_command(settings, "revoke", {"id": pending["id"]})
            expect(phone.get_by_role("status")).to_contain_text("Pair this phone", timeout=10_000)
            browser.close()
        assert local_command(settings, "shutdown", {})["stopping"]
        assert helper.wait(timeout=10) == 0 and probe(settings)["ready"]
    result = {"windows_headless_touch": True, "pairing_and_revocation": True, "start_from_stopped": True,
              "control_survives_backend_stop": True, "restart_same_world": True,
              "fresh_world_distinct": True, "original_identity_and_writing_kept": True,
              "interrupted_reply_recovered": True, "fresh_request_replayed_without_another_world": True,
              "controller_stopped_without_stopping_world": True,
              "physical_android": False, "production_activation": False}
    (root / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
