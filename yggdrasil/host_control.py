"""Opt-in loopback supervisor for paired WATCHTOWER lifecycle controls."""

import argparse
from contextlib import closing
from hashlib import sha256
from http.server import ThreadingHTTPServer
import hmac
import json
import logging
from pathlib import Path
import re
from secrets import token_urlsafe
import sqlite3
import threading
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from . import desktop
from .actions import Rejected
from .server import RequestDenied, WatchtowerHandler
from .store import FileLease
from .watchtower import DeviceAccess, TOKEN
from .world_manager import label


PREFIX = "/world-controls"
CONTROL_COOKIE = "__Host-yggdrasil-world-control"
GRANT = "world_control"
IDLE_LIMIT = 7 * 86_400
SESSION_LIMIT = 30 * 86_400
REQUEST_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", re.ASCII)
LOG = logging.getLogger(__name__)
ASSETS = {"/": ("world-controls.html", "text/html; charset=utf-8"),
          "/app.js": ("world-controls.js", "text/javascript; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8")}


class LocalOnly(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def send(origin, path, body=None, credential=None, timeout=8):
    headers = {"Origin": origin, "Content-Type": "application/json"}
    if credential:
        headers["Authorization"] = f"Bearer {credential}"
    request = Request(origin + path, None if body is None else json.dumps(body).encode(), headers)
    with build_opener(ProxyHandler({}), LocalOnly()).open(request, timeout=timeout) as response:
        return json.load(response)


def local_origin(settings):
    return f"http://127.0.0.1:{settings.watchtower_control_port}"


def credential_file(settings):
    return settings.runtime / "host-control.key"


def local_command(settings, action, data=None):
    key = credential_file(settings).read_text(encoding="ascii")
    if not TOKEN.fullmatch(key):
        raise desktop.StartupError("The phone control operator key is invalid.")
    return send(local_origin(settings), PREFIX + "/local/" + action, data, key, timeout=2)


class ReceiptBook:
    """A crash or disconnected client must not cause a request to run again."""

    def __init__(self, path):
        self.path = path

    def connect(self):
        if self.path.resolve() != self.path:
            raise RuntimeError("The control receipt file was redirected.")
        return sqlite3.connect(self.path, timeout=2)

    def lookup(self, device, key):
        if not self.path.is_file():
            return None
        with closing(self.connect()) as db:
            return db.execute("SELECT fingerprint,result FROM commands WHERE device=? AND id=?", (device, key)).fetchone()

    def begin(self, device, key, fingerprint):
        with closing(self.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS commands (
                device TEXT NOT NULL, id TEXT NOT NULL, fingerprint TEXT NOT NULL, result TEXT,
                PRIMARY KEY(device,id)
            )""")
            db.execute("INSERT INTO commands VALUES (?,?,?,NULL)", (device, key, fingerprint))

    def complete(self, device, key, state):
        with closing(self.connect()) as db, db:
            db.execute("UPDATE commands SET result=? WHERE device=? AND id=?", (json.dumps(state), device, key))


class Lifecycle:
    def __init__(self, settings, receipts=None):
        self.settings = settings
        self.operation = threading.Lock()
        self.receipts = receipts if receipts is not None else ReceiptBook(settings.runtime / "host-control-receipts.sqlite3")

    def state(self):
        _, world = desktop.resolve_world(self.settings)
        status = desktop.probe(self.settings)
        state = "stopped" if status is None else ("running" if status["ready"] else "starting")
        instance = status.get("world_runtime") if status else None
        if state == "running" and not isinstance(instance, str):
            raise RequestDenied(503, "The running backend does not support guarded phone controls.")
        return {"world": world, "status": state, "instance": instance}

    def owner_api(self, path, body=None):
        origin = self.settings.url.rstrip("/")
        authorization = send(origin, "/api/session", {"mode": "admin"})["token"]
        return send(origin, path, body, authorization, timeout=45)

    def request_status(self, device, key):
        if not REQUEST_ID.fullmatch(key):
            raise Rejected("Invalid control request identifier.")
        receipt = self.receipts.lookup(device, key)
        if receipt is None:
            return {"receipt": "unknown"}
        if receipt[1] is None:
            return {"receipt": "unconfirmed"}
        return {"receipt": "completed", "result": json.loads(receipt[1])}

    def perform(self, action, data, device):
        if action not in {"start", "stop", "fresh"} or not isinstance(data, dict):
            raise Rejected("Unknown lifecycle operation or request fields.")
        expected = {"world", "instance", "request_id"}
        if action == "fresh":
            expected |= {"name", "confirm"}
        key = data.get("request_id")
        if data.keys() != expected or not isinstance(key, str) or not REQUEST_ID.fullmatch(key):
            raise Rejected("Use the current world state and a valid request identifier.")
        if action == "fresh":
            if data["confirm"] is not True:
                raise Rejected("Confirm creation of a separate new world.")
            label(data["name"])
        fingerprint = sha256(json.dumps([action, data], sort_keys=True, allow_nan=False).encode()).hexdigest()
        if not self.operation.acquire(blocking=False):
            raise RequestDenied(409, "Another world operation is in progress.")
        try:
            prior = self.receipts.lookup(device, key)
            if prior:
                if prior[0] != fingerprint:
                    raise RequestDenied(409, "That request identifier already belongs to another operation.")
                if prior[1] is None:
                    raise RequestDenied(409, "The previous attempt is unconfirmed. Check the world state before retrying.")
                return json.loads(prior[1]) | {"replayed": True}
            state = self.state()
            if data["world"] != state["world"] or data["instance"] != state["instance"]:
                raise RequestDenied(409, "The selected world changed. Refresh the controls and try again.")
            if state["status"] == "starting":
                raise RequestDenied(409, "The backend is changing state. Wait a moment and try again.")
            if action == "fresh" and state["status"] != "running":
                raise RequestDenied(409, "Start the world before opening a fresh one.")
            self.receipts.begin(device, key, fingerprint)
            if action == "start" and state["status"] == "stopped":
                self.start_world(state["world"])
            elif action == "stop" and state["status"] == "running":
                self.stop_world(state["world"], state["instance"])
            elif action == "fresh":
                self.fresh_world(state["world"], state["instance"], data["name"])
            result = self.state()
            self.receipts.complete(device, key, result)
            return result
        finally:
            self.operation.release()

    def start_world(self, world):
        with closing(FileLease(desktop.DESKTOP_DATA / "launch.lock")):
            path, resolved = desktop.resolve_world(self.settings)
            if not path.is_file() or resolved != world:
                raise RequestDenied(409, "The selected world changed or its files are unavailable.")
            if desktop.existing_backend(self.settings):
                return
            _, issue = desktop.ensure_ollama(self.settings)
            if issue:
                raise RequestDenied(503, "Local Ollama is unavailable. Check the Windows launcher log.")
            desktop.start_backend(self.settings)

    def stop_world(self, world, instance):
        self.owner_api("/api/admin/shutdown", {"world": world, "revision": instance})
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            if desktop.probe(self.settings) is None:
                return
            time.sleep(.25)
        raise RequestDenied(503, "Shutdown is still in progress. Refresh the controls to check the result.")

    def fresh_world(self, world, instance, name):
        self.owner_api("/api/admin/world-manager/fresh",
                       {"world": world, "revision": instance, "confirm": True,
                        "name": name, "terrain": "new"})


class HostControlHandler(WatchtowerHandler):
    def response(self, *args, **kwargs):
        try:
            super().response(*args, **kwargs)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            # The lifecycle operation already owns its durable receipt.
            pass

    def dispatch(self, post):
        try:
            self.route(post)
        except RequestDenied as exc:
            self.response(exc.status, {"error": str(exc)})
        except (Rejected, ValueError) as exc:
            self.response(400, {"error": str(exc)})
        except HTTPError as exc:
            try:
                detail = json.loads(exc.read(4096))["error"]
            except (KeyError, TypeError, ValueError):
                detail = "The simulation did not accept the operation."
            self.response(409, {"error": detail})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except (OSError, RuntimeError):
            LOG.exception("WATCHTOWER host control request failed.")
            self.response(503, {"error": "The Windows host could not complete that operation. Check its control log."})

    def route(self, post):
        parsed = urlsplit(self.path)
        if parsed.scheme or parsed.netloc or parsed.query or parsed.fragment:
            raise RequestDenied(404, "Unknown control resource.")
        if self.server.closing:
            raise RequestDenied(503, "The Windows control helper is shutting down.")
        path = parsed.path
        if path == PREFIX or path.startswith(PREFIX + "/"):
            path = path[len(PREFIX):] or "/"
        if path.startswith("/local/"):
            self.route_local(path, post)
            return
        # Tailscale may preserve the mount path or forward the relative path.
        # Shared links can enter the static page, without granting data access.
        if not self.authorized(post):
            navigation = (not post and path == "/" and
                          self.headers.get("Host") == urlsplit(self.server.watchtower.origin).netloc and
                          self.headers.get("Sec-Fetch-Mode") == "navigate" and
                          self.headers.get("Sec-Fetch-Dest") == "document")
            if not navigation:
                if post:
                    self.discard_denied_post_body()
                raise RequestDenied(403, "Open the approved private HTTPS address.")
        if not post and path in ASSETS:
            name, mime = ASSETS[path]
            self.response(200, (desktop.PROJECT / "web" / name).read_bytes(), mime)
        elif path in {"/api/state", "/api/pair", "/api/activate", "/api/start", "/api/stop", "/api/fresh"} or (
            not post and path.startswith("/api/requests/")
        ):
            self.route_phone(path, post)
        else:
            raise RequestDenied(404, "Unknown control resource.")

    def route_local(self, path, post):
        local = local_origin(self.server.lifecycle.settings)
        authorization = self.headers.get("Authorization", "")
        if (self.headers.get("Host") != urlsplit(local).netloc or self.headers.get("Origin") != local
                or not authorization.isascii()
                or not hmac.compare_digest(authorization, "Bearer " + self.server.operator_key)):
            if post:
                self.discard_denied_post_body()
            raise RequestDenied(403, "Use Windows operator authorization.")
        access = self.server.watchtower
        if not post and path == "/local/status":
            self.response(200, {"lineage": access.world, **access.list_devices()})
            return
        if post and self.headers.get_content_type() == "application/json":
            data = self.read_json()
            if path == "/local/challenge" and not data:
                self.response(200, access.challenge([GRANT]))
                return
            if path == "/local/shutdown" and not data:
                operation = self.server.lifecycle.operation
                if not operation.acquire(blocking=False):
                    raise RequestDenied(409, "Wait for the active world operation to finish.")
                try:
                    self.server.closing = True
                    self.response(200, {"stopping": True})
                finally:
                    threading.Thread(target=self.server.shutdown, name="world-controls-shutdown", daemon=True).start()
                return
            if path in {"/local/approve", "/local/revoke"} and set(data) == {"id"}:
                self.response(200, access.approve(data["id"]) if path.endswith("/approve") else access.revoke(data["id"]))
                return
        raise RequestDenied(404, "Unknown operator action.")

    def route_phone(self, path, post):
        access = self.server.watchtower
        pending_cookie = CONTROL_COOKIE + "-pending"
        token = self.cookie(CONTROL_COOKIE)
        if not post and path == "/api/state":
            identity = access.identify(token)
            if identity and GRANT in identity[2]:
                self.response(200, {"paired": True, "csrf": access.csrf(token), **self.server.lifecycle.state()})
            else:
                self.response(200, {"paired": False, **access.pair_state(self.cookie(pending_cookie))})
            return
        if not post and path.startswith("/api/requests/"):
            identity = access.identify(token)
            if not identity or GRANT not in identity[2]:
                raise RequestDenied(403, "Pair a device with world control permission.")
            self.response(200, self.server.lifecycle.request_status(identity[1], path.removeprefix("/api/requests/")))
            return
        if not post or path == "/api/state":
            raise RequestDenied(405, "Use the supported request method.")
        data = self.read_json()
        if path == "/api/pair" and set(data) == {"code", "label"}:
            pending, confirmation = access.submit(data["code"], data["label"])
            self.response(200, {"confirmation": confirmation},
                          cookies=[self.cookie_header(pending_cookie, pending, 300)])
            return
        if path == "/api/activate" and not data:
            credential, _, _ = access.activate(self.cookie(pending_cookie))
            self.response(200, {"paired": True}, cookies=[self.cookie_header(CONTROL_COOKIE, credential, SESSION_LIMIT),
                                                          self.cookie_header(pending_cookie, "", 0)])
            return
        if path not in {"/api/start", "/api/stop", "/api/fresh"}:
            raise Rejected("Invalid pairing request.")
        identity = access.identify(token)
        if not identity or GRANT not in identity[2] or not access.check_csrf(token, self.headers.get("X-Yggdrasil-CSRF", "")):
            raise RequestDenied(403, "Pair a device with world control permission.")
        self.response(200, self.server.lifecycle.perform(path.rsplit("/", 1)[-1], data, identity[1]))


class HostControlServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, settings, lifecycle, access, operator_key):
        self.lifecycle, self.watchtower, self.operator_key = lifecycle, access, operator_key
        self.closing = False
        super().__init__(("127.0.0.1", settings.watchtower_control_port), HostControlHandler)


def serve(settings):
    settings.runtime.mkdir(parents=True, exist_ok=True)
    with closing(FileLease(settings.runtime / "host-control.lock")):
        desktop.resolve_world(settings)
        file = credential_file(settings)
        if not file.exists():
            with file.open("x", encoding="ascii") as new:
                new.write(token_urlsafe(32))
        key = file.read_text(encoding="ascii")
        if not TOKEN.fullmatch(key):
            raise desktop.StartupError("The phone control operator key is invalid.")
        access = DeviceAccess(settings.runtime / "host-control.sqlite3", settings.world_id,
                              settings.watchtower_origin, pairing_modes={GRANT}, idle_seconds=IDLE_LIMIT,
                              absolute_seconds=SESSION_LIMIT)
        with HostControlServer(settings, Lifecycle(settings), access, key) as server:
            server.serve_forever(poll_interval=.25)


def ensure_running(settings, config_path):
    def healthy():
        try:
            return local_command(settings, "status")["lineage"] == settings.world_id
        except (OSError, ValueError, KeyError):
            return False

    if healthy():
        return
    if desktop.port_accepts_connections(settings.watchtower_control_port):
        raise desktop.StartupError("The configured world control port is occupied by an unknown listener.")
    settings.runtime.mkdir(parents=True, exist_ok=True)
    python = desktop.installed_python("python.exe")
    if not python:
        raise desktop.StartupError("Python is required to start phone world controls.")
    process, _ = desktop.background_process([python, "-m", "yggdrasil.host_control", "serve",
                                              "--config", Path(config_path).resolve()],
                                             settings.runtime / "host-control.log")
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline and process.poll() is None:
        if healthy():
            return
        time.sleep(.2)
    raise desktop.StartupError("Phone world controls did not become ready. See the host-control log.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["serve", "start-helper", "stop-helper", "status", "challenge", "approve", "revoke"])
    parser.add_argument("--config", type=Path, default=desktop.CONFIG_FILE)
    parser.add_argument("--device")
    args = parser.parse_args()
    settings = desktop.load_settings(args.config)
    if settings.watchtower_control_port is None:
        parser.error("Phone world controls are disabled in this installation.")
    if args.action == "serve":
        logging.basicConfig(level=logging.INFO)
        serve(settings)
    elif args.action == "start-helper":
        ensure_running(settings, args.config)
    elif args.action == "stop-helper":
        print(json.dumps(local_command(settings, "shutdown", {})))
    else:
        if args.action in {"approve", "revoke"} and not args.device:
            parser.error("Use --device with the matching request or device identifier.")
        body = {"id": args.device} if args.device else (None if args.action == "status" else {})
        print(json.dumps(local_command(settings, args.action, body), indent=2))


if __name__ == "__main__":
    main()
