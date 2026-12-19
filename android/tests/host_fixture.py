"""Disposable HTTPS backend for Android emulator qualification."""
import argparse
from contextlib import ExitStack, closing
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
import ssl
import subprocess
import sys
from threading import Thread
from time import sleep

from tests.support import until
from tools.local_api import local_request
from tools.release_switch_qualify import ModelFixture, port
from yggdrasil.actions import Actions
from yggdrasil.desktop import load_settings, probe
from yggdrasil.host_control import Lifecycle, local_command
from yggdrasil.knowledge import LocalArchive
from yggdrasil.store import Store


def listen(scope, server):
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    scope.callback(server.shutdown)


def stop_helper(process):
    if process.poll() is None:
        process.terminate()
        process.wait(timeout=8)


class AndroidModel(ModelFixture):
    def do_GET(self):
        if self.path == "/api/version":
            return self.reply({"version": "fixture"})
        return super().do_GET()

    def do_POST(self):
        if self.path != "/api/chat":
            return super().do_POST()
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        choices = json.loads(payload["messages"][-1]["content"])["choices"]
        reply = next((choice for choice in choices if choice.startswith("reply:")), None)
        action = {"choice": "idle"}
        if "awaken" in choices:
            action = {"choice": "awaken", "title": "Bracken", "body": "A separate Android fixture resident."}
        elif reply:
            action = {"choice": reply, "body": "Welcome to the fixture."}
        self.reply({"done": True, "message": {"content": json.dumps(action)}})


class TLSProxy(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def forward(self):
        control = self.path.startswith("/world-controls/")
        target = self.path.removeprefix("/world-controls") if control else self.path
        destination = self.server.settings.watchtower_control_port if control else self.server.settings.watchtower_port
        data = self.rfile.read(int(self.headers.get("Content-Length", 0))) if self.command == "POST" else None
        selected = ("Host", "Origin", "Content-Type", "Cookie", "X-Yggdrasil-CSRF",
                    "Sec-Fetch-Site", "Sec-Fetch-Mode", "Sec-Fetch-Dest")
        headers = {key: self.headers[key] for key in selected if key in self.headers}
        try:
            with closing(HTTPConnection("127.0.0.1", destination, timeout=50)) as upstream:
                upstream.request(self.command, target, data, headers)
                with upstream.getresponse() as result:
                    body = result.read()
                    if target == "/api/stop" and control and result.status == 200 and self.server.drop.is_file():
                        self.server.drop.unlink()
                        self.server.stop_payload.write_bytes(data)
                        with closing(HTTPConnection("127.0.0.1", destination, timeout=20)) as replay:
                            replay.request("POST", target, data, headers)
                            with replay.getresponse() as response:
                                result = json.loads(response.read())
                                assert response.status == 200 and result["replayed"] and result["status"] == "stopped"
                        (self.server.stop_payload.parent / "replay-verified").touch()
                        self.connection.shutdown(socket.SHUT_RDWR)
                        self.close_connection = True
                        return
                    self.send_response(result.status)
                    for key, value in result.getheaders():
                        if key.lower() not in {"server", "date", "connection", "transfer-encoding"}:
                            self.send_header(key, value)
                    self.end_headers()
                    self.wfile.write(body)
        except ConnectionRefusedError:
            self.send_error(502, "The disposable world is stopped.")

    do_GET = do_POST = forward


def run(root, tls_port, cert, key):
    root.mkdir(parents=True, exist_ok=False)
    world = root / "fixture.sqlite3"
    with closing(Store(world)) as store, store.transaction() as db:
        world_id = store.world_id
        actions = Actions(store, LocalArchive(store))
        state = store.state(db)
        state["config"]["paused"] = True
        actions.execute(db, state, {"choice": "awaken", "title": "Rowan", "body": "Disposable fixture resident."},
                        "android-fixture-awakening", {})
        state["place"] = "arrival"
        actions.execute(db, state, {"choice": "reflect", "title": "First Android journal",
                                   "body": "A verified fixture journal entry."}, "android-fixture-journal", {})
    with ExitStack() as scope:
        provider = scope.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), AndroidModel))
        listen(scope, provider)
        proxy = scope.enter_context(ThreadingHTTPServer(("127.0.0.1", tls_port), TLSProxy))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        proxy.socket = context.wrap_socket(proxy.socket, server_side=True)
        config = root / "desktop.json"
        values = {"port": port(), "ollama_port": provider.server_port, "start_ollama": False,
                  "world": str(world), "world_id": world_id, "watchtower_origin": f"https://watchtower.fixture.ts.net:{tls_port}",
                  "watchtower_port": port(), "watchtower_control_port": port()}
        config.write_text(json.dumps(values), encoding="utf-8")
        settings = load_settings(config)
        proxy.settings = settings
        proxy.drop = root / "drop-stop"
        proxy.stop_payload = root / "dropped-stop-request.json"
        log = scope.enter_context((root / "helper.log").open("wb"))
        helper = subprocess.Popen([sys.executable, "-m", "yggdrasil.host_control", "serve", "--config", str(config)],
                                  stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        scope.callback(stop_helper, helper)
        def alive():
            try:
                return local_command(settings, "status")["lineage"] == world_id
            except OSError:
                return False
        until(alive, timeout=12)
        def shutdown():
            if probe(settings):
                local_request(settings.url.rstrip("/"), "/api/admin/shutdown", {})
                until(lambda: probe(settings) is None, timeout=20)
        scope.callback(shutdown)
        listen(scope, proxy)
        Lifecycle(settings).start_world(world_id)
        (root / "ready").touch()
        while not (root / "exit").exists():
            sleep(.2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("tls_port", type=int)
    parser.add_argument("certificate", type=Path)
    parser.add_argument("key", type=Path)
    args = parser.parse_args()
    run(args.output.resolve(), args.tls_port, args.certificate, args.key)
