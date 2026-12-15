"""Loopback-only JSON API and static browser presentation."""

import argparse
import hashlib
import json
import logging
import os
import re
import socket
import sqlite3
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .access import LocalSessions
from .archive import browse as browse_personal_archive, detail as archive_detail
from .actions import Rejected
from .inference import Ollama
from .knowledge import LocalArchive
from .migrations import CURRENT_VERSION, valid_world_id
from .simulation import Simulation
from .store import FileLease, Store
from .terrain import CHUNK, SIZE

PROJECT = Path(__file__).resolve().parent.parent
DEFAULT_PORT = 8765
DEFAULT_OLLAMA_PORT = 11434
DEFAULT_WORLD = PROJECT / "data" / "world.sqlite3"
DESKTOP_PROTOCOL = 2
LOG = logging.getLogger("yggdrasil")
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/art.js": ("art.js", "text/javascript; charset=utf-8"),
    "/artwork": ("asset-preview.html", "text/html; charset=utf-8"),
    "/asset-preview.js": ("asset-preview.js", "text/javascript; charset=utf-8"),
    "/asset-preview.css": ("asset-preview.css", "text/css; charset=utf-8"),
    "/world.js": ("world.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/favicon.ico": ("yggdrasil.ico", "image/x-icon"),
}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")


def world_key(path):
    canonical = os.path.normcase(str(Path(path).resolve()))
    return hashlib.sha256(os.fsencode(canonical)).hexdigest()



def endpoint_lease_dir(project):
    """Linked checkouts share the installation's legacy endpoint lease."""
    marker = project / ".git"
    if marker.is_file():
        prefix, separator, value = marker.read_text(encoding="utf-8").strip().partition(": ")
        if prefix == "gitdir" and separator:
            worktree_git = (project / value).resolve()
            common_path = (worktree_git / "commondir").read_text(encoding="utf-8").strip()
            common_git = (worktree_git / common_path).resolve()
            if common_git.name == ".git" and (common_git / "HEAD").is_file():
                return common_git.parent / "data"
    return project / "data"


class LocalServer(ThreadingHTTPServer):
    request_queue_size = 12
    allow_reuse_address = os.name != "nt"

    def __init__(self, port, simulation, ollama_port=DEFAULT_OLLAMA_PORT):
        self.sim = simulation
        self.closing = False
        self.sessions = LocalSessions()
        self.ollama_port = ollama_port
        super().__init__(("127.0.0.1", port), LocalHandler)
        self.origin = f"http://127.0.0.1:{self.server_port}"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def readiness(self):
        sim = self.sim
        ready = bool(sim and not self.closing and sim.worker.is_alive())
        model = None
        if ready:
            with sim.store.lock:
                model = sim.store.state(sim.store.db)["config"]["model"]
        return {
            "application": "YGGDRASIL", "desktop_protocol": DESKTOP_PROTOCOL, "ready": ready,
            "stopping": self.closing, "pid": os.getpid(), "ollama_port": self.ollama_port,
            "world": world_key(sim.store.path) if sim else None, "model": model,
            "world_id": sim.store.world_id if sim else None, "schema_version": CURRENT_VERSION,
        }


class LocalHandler(BaseHTTPRequestHandler):
    server_version = "YGGDRASIL/0.1"
    timeout = 6

    def log_message(self, message, *args):
        LOG.debug(message, *args)

    def response(self, status, content, mime="application/json; charset=utf-8"):
        if not isinstance(content, bytes):
            content = json.dumps(content, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
        self.send_response(status)
        for key, value in {
            "Content-Type": mime, "Content-Length": str(len(content)), "Cache-Control": "no-store",
            "Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff",
            "Cross-Origin-Resource-Policy": "same-origin", "Referrer-Policy": "no-referrer",
        }.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(content)

    def authorized(self, post=False):
        allowed_hosts = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        host = self.headers.get("Host")
        if host not in allowed_hosts or self.headers.get("Sec-Fetch-Site") == "cross-site":
            return False
        return not post or (self.headers.get("Origin") == f"http://{host}"
                            and self.headers.get_content_type() == "application/json")

    def bearer(self):
        match = re.fullmatch(r"Bearer ([A-Za-z0-9_-]{43})", self.headers.get("Authorization", ""))
        return match[1] if match else None

    def session_mode(self):
        return self.server.sessions.authorize(self.bearer())

    def do_GET(self):
        self.dispatch(False)

    def do_POST(self):
        self.dispatch(True)

    def dispatch(self, post):
        try:
            if not self.authorized(post):
                self.response(403, {"error": "Loopback requests require the application origin."})
                return
            path = urlsplit(self.path)
            if path.scheme or path.netloc:
                raise Rejected("Use an application path.")
            if not post and path.path == "/api/ready":
                readiness = self.server.readiness()
                self.response(200 if readiness["ready"] else 503, readiness)
                return
            if self.server.closing:
                self.response(503, {"error": "The simulation is stopping."})
                return
            if post:
                self.handle_post(path.path)
            else:
                self.handle_get(path.path, parse_qs(path.query, max_num_fields=12))
        except (Rejected, ValueError) as exc:
            self.response(400, {"error": str(exc)})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except (OSError, RuntimeError, sqlite3.Error):
            LOG.exception("Request failed")
            self.response(500, {"error": "Local operation failed. See the application console."})

    def handle_get(self, path, query):
        sim = self.server.sim
        if path in ASSETS:
            file, mime = ASSETS[path]
            asset = PROJECT / "web" / file if file else None
            if asset is not None and not asset.is_file():
                self.response(503, {"error": "The browser assets are missing."})
                return
            self.response(200 if asset else 204, asset.read_bytes() if asset else b"", mime)
            return
        mode = self.session_mode()
        if mode is None:
            self.response(401, {"error": "Open an application session."})
            return
        if path == "/api/world":
            self.response(200, sim.static_world())
        elif path.startswith("/api/terrain/"):
            parts = path.removeprefix("/api/terrain/").split("/")
            if len(parts) != 2 or any(len(part) > 2 or not part.isascii() or not part.isdecimal() for part in parts):
                raise Rejected("Invalid region chunk coordinates.")
            cx, cy = map(int, parts)
            if not (0 <= cx < SIZE // CHUNK and 0 <= cy < SIZE // CHUNK):
                self.response(404, {"error": "Region chunk unavailable."})
                return
            self.response(200, sim.chunk_data(cx, cy))
        elif path == "/api/state":
            self.response(200, sim.snapshot(mode=mode))
        elif path == "/api/models":
            if mode != "admin":
                self.response(403, {"error": "Administrator mode is required."})
                return
            self.response(200, sim.provider.status())
        elif path.startswith("/api/archive/"):
            if mode not in {"observer", "admin"}:
                self.response(403, {"error": "Personal Archive access requires an owner observation session."})
                return
            section, separator, key = path.removeprefix("/api/archive/").partition("/")
            if separator:
                item = archive_detail(sim.store, section, key)
                self.response(200 if item else 404, item or {"error": "Archive record unavailable."})
            else:
                cursor = query.get("before", [""])[0]
                if cursor and (not cursor.isascii() or not cursor.isdecimal() or len(cursor) > 18):
                    raise Rejected("Invalid archive cursor.")
                results = browse_personal_archive(sim.store, section, query=query.get("q", [""])[0],
                                                  before=int(cursor) if cursor else None,
                                                  category=query.get("category", [""])[0],
                                                  after_utc=query.get("from", [""])[0],
                                                  before_utc=query.get("to", [""])[0])
                self.response(200, results)
        elif path in {"/api/events", "/api/creations"}:
            if path == "/api/events" and mode == "visitor":
                self.response(403, {"error": "History access requires an owner observation session."})
                return
            before = query.get("before", [None])[0]
            if before is not None and (not before.isdecimal() or len(before) > 18):
                raise Rejected("Invalid history cursor.")
            cursor = int(before) if before else None
            with sim.store.lock:
                rows = (sim.store.events(sim.store.db, before=cursor) if path == "/api/events"
                        else sim.store.artifacts(sim.store.db, before=cursor,
                                                 shared_only=mode == "visitor"))
            self.response(200, rows)
        elif path.startswith("/api/creations/"):
            identifier = path.removeprefix("/api/creations/")
            visitor = mode == "visitor"
            item = sim.creation(identifier, visitor=visitor)
            self.response(200 if item else 404, item or {"error": "Creation unavailable."})
        else:
            self.response(404, {"error": "Unknown resource."})

    def handle_post(self, path):
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or len(length) > 5 or not 0 < int(length) <= 8192:
            raise Rejected("Request body must be 1 to 8192 bytes.")
        try:
            data = json.loads(self.rfile.read(int(length)).decode("utf-8"))
        except (UnicodeError, ValueError, RecursionError):
            raise Rejected("Invalid JSON request.") from None
        if not isinstance(data, dict):
            raise Rejected("Expected a JSON object.")
        if path == "/api/session":
            if set(data) != {"mode"}:
                raise Rejected("Choose one local viewing mode.")
            token = self.server.sessions.issue(data["mode"], self.bearer())
            self.response(200, {"token": token, "mode": data["mode"]})
            return
        mode = self.session_mode()
        if mode is None:
            self.response(401, {"error": "Open an application session."})
            return
        family, _, action = path.removeprefix("/api/").partition("/")
        if not path.startswith("/api/") or family not in {"visitor", "admin"}:
            self.response(404, {"error": "Unknown capability group."})
            return
        if family != mode:
            self.response(403, {"error": f"Switch to {family} mode to use this capability."})
            return
        sim = self.server.sim
        handler = sim.admin if family == "admin" else sim.visitor
        result = handler(action, data)
        if family == "admin" and action == "shutdown" and not self.server.closing:
            self.server.closing = True
            threading.Thread(target=self.server.shutdown, name="http-shutdown", daemon=True).start()
        self.response(200, result)


def main():
    parser = argparse.ArgumentParser(description="Launch the local YGGDRASIL simulation.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--ollama-port", type=int, default=DEFAULT_OLLAMA_PORT)
    parser.add_argument("--data", type=Path, default=DEFAULT_WORLD)
    initialization = parser.add_mutually_exclusive_group()
    initialization.add_argument("--require-existing", action="store_true")
    initialization.add_argument("--initialize-world", action="store_true",
                                help="Permit an empty default deployment to create a world.")
    parser.add_argument("--world-id", help="Require an existing world with this stable deployment identity.")
    parser.add_argument("--open", action=argparse.BooleanOptionalAction, default=False,
                        help="Open the world in the default browser.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    sim = None
    leases = []
    try:
        if not all(1 <= port <= 65535 for port in (args.port, args.ollama_port)):
            parser.error("Ports must be between 1 and 65535.")
        if args.world_id is not None and not valid_world_id(args.world_id):
            parser.error("World identity must be 32 lowercase hexadecimal characters.")
        if not all((PROJECT / "web" / file).is_file() for file, _ in ASSETS.values()):
            raise RuntimeError("Browser assets are missing. Repair the YGGDRASIL project files.")
        with LocalServer(args.port, None, args.ollama_port) as server:
            lock_dir = endpoint_lease_dir(PROJECT)
            account_dir = Path(os.environ["LOCALAPPDATA"]) / "YGGDRASIL" / "leases" if (
                os.name == "nt" and os.environ.get("LOCALAPPDATA")
            ) else Path.home() / ".local" / "state" / "yggdrasil" / "leases"
            try:
                for directory in (account_dir, lock_dir):
                    directory.mkdir(parents=True, exist_ok=True)
                    leases.append(FileLease(directory / f"ollama-{args.ollama_port}.lock"))
            except OSError as exc:
                raise RuntimeError("Another YGGDRASIL backend is using this Ollama endpoint.") from exc
            create = not args.require_existing and (
                args.initialize_world or args.data.resolve() != DEFAULT_WORLD.resolve()
            )
            store = Store(args.data, create=create, expected_world=args.world_id)
            try:
                sim = Simulation(store, Ollama(args.ollama_port), LocalArchive())
            except BaseException:
                store.close()
                raise
            server.sim = sim
            LOG.info("YGGDRASIL at %s | world %s", server.origin, args.data)
            if args.open:
                threading.Thread(target=webbrowser.open, args=(server.origin,), daemon=True).start()
            server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        LOG.info("Console shutdown requested.")
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
        LOG.error("Launch failed: %s", exc)
        return 1
    finally:
        try:
            if sim:
                sim.stop()
                LOG.info("World saved. Backend stopped.")
        finally:
            for lease in reversed(leases):
                lease.close()
    return 0
