"""Loopback-only JSON API and static browser presentation."""

import argparse
from contextlib import ExitStack, closing
import hashlib
import io
import json
import logging
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import threading
import webbrowser
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import SpooledTemporaryFile, TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from .access import LocalSessions, MODES
from .archive import browse as browse_personal_archive, detail as archive_detail
from .actions import Rejected
from .diagnostics import LIMIT as DIAGNOSTIC_LIMIT
from .history_export import write_workbook
from .inference import Ollama
from .inference_broker import InferenceBroker
from .knowledge import LocalArchive
from .internet_archive import Settings as ResearchSettings
from .migrations import CURRENT_VERSION, valid_world_id
from .simulation import Simulation
from .sky import SkySettings
from .store import FileLease, Store
from .test_lab import TEST_LAB_API_VERSION, TestLab
from .terrain import CHUNK, SIZE
from .world_manager import WorldManager, registry_path, default_model_settings, directory as world_data_directory
from .world_workers import WorldWorkers
from .process_world_workers import ProcessWorldWorkers
from .resource_governance import ResourceGovernance
from resident_compute.service import ServiceComputeResources
from resident_compute.adapter import AdapterError
from . import resident_computing_http
from .watchtower import COOKIE, TOKEN, DeviceAccess, safe_origin

PROJECT = Path(__file__).resolve().parent.parent
DEFAULT_PORT = 8765
DEFAULT_OLLAMA_PORT = 11434
DEFAULT_WORLD = PROJECT / "data" / "world.sqlite3"
DESKTOP_PROTOCOL = 2
LOG = logging.getLogger("yggdrasil")


def build_information(project=PROJECT):
    """Return a small, path-free build identity for the local owner UI."""
    manifest_path = project / "release.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        revision = manifest.get("source_commit")
        version = manifest.get("version")
        if (manifest.get("application") == "YGGDRASIL" and isinstance(version, str)
                and isinstance(revision, str) and re.fullmatch(r"[0-9a-f]{40}", revision)):
            return {"version": version, "source_revision": revision, "identity_source": "release manifest"}
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    try:
        revision = subprocess.run(["git", "rev-parse", "--verify", "HEAD"], cwd=project,
                                  capture_output=True, text=True, check=True, timeout=2).stdout.strip()
        if not re.fullmatch(r"[0-9a-f]{40}", revision):
            revision = None
    except (OSError, subprocess.SubprocessError):
        revision = None
    return {"version": "Development source", "source_revision": revision,
            "identity_source": "Git" if revision else "Unavailable"}


BUILD_INFO = build_information()
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/foundry.js": ("foundry.js", "text/javascript; charset=utf-8"),
    "/world-manager.js": ("world-manager.js", "text/javascript; charset=utf-8"),
    "/world-lab-empty.js": ("world-lab-empty.js", "text/javascript; charset=utf-8"),
    "/archive-reader.js": ("archive-reader.js", "text/javascript; charset=utf-8"),
    "/stewardship.js": ("stewardship.js", "text/javascript; charset=utf-8"),
    "/sky.js": ("sky.js", "text/javascript; charset=utf-8"),
    "/watchtower.js": ("watchtower.js", "text/javascript; charset=utf-8"),
    "/test-lab.js": ("test-lab.js", "text/javascript; charset=utf-8"),
    "/test-lab-console.js": ("test-lab-console.js", "text/javascript; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/sw.js": ("sw.js", "text/javascript; charset=utf-8"),
    "/offline.html": ("offline.html", "text/html; charset=utf-8"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/icon-512.png": ("icon-512.png", "image/png"),
    "/mail.js": ("mail.js", "text/javascript; charset=utf-8"),
    "/conversation.js": ("conversation.js", "text/javascript; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/art.js": ("art.js", "text/javascript; charset=utf-8"),
    "/artwork": ("asset-preview.html", "text/html; charset=utf-8"),
    "/asset-preview.js": ("asset-preview.js", "text/javascript; charset=utf-8"),
    "/asset-preview.css": ("asset-preview.css", "text/css; charset=utf-8"),
    "/world.js": ("world.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/favicon.ico": ("yggdrasil.ico", "image/x-icon"),
    "/test-lab-standalone.js": ("test-lab-standalone.js", "text/javascript; charset=utf-8"),
    "/test-lab-standalone.css": ("test-lab-standalone.css", "text/css; charset=utf-8"),
    "/resident-computing/": ("resident-computing.html", "text/html; charset=utf-8"),
    "/resident-computing.css": ("resident-computing.css", "text/css; charset=utf-8"),
    "/resident-computing.js": ("resident-computing.js", "text/javascript; charset=utf-8"),
}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")


class RequestDenied(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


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

    def __init__(self, port, simulation, ollama_port=DEFAULT_OLLAMA_PORT, test_lab=None):
        self.sim = simulation
        self.closing = False
        self.sessions = LocalSessions()
        self.flow = threading.RLock()
        self.manager = None
        self.world_workers = None
        self.inference_broker = None
        self.ollama_port = ollama_port
        self.watchtower = None
        self.test_lab = test_lab
        self.test_lab_only = False
        super().__init__(("127.0.0.1", port), LocalHandler)
        self.origin = f"http://127.0.0.1:{self.server_port}"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def readiness(self):
        sim = self.sim
        ready = bool(not self.closing and ((sim and sim.worker.is_alive()) or
                     (self.manager and self.manager.active is None)))
        model = None
        if ready and sim:
            with sim.store.lock:
                model = sim.store.state(sim.store.db)["config"]["model"]
        return {
            "application": "YGGDRASIL", "desktop_protocol": DESKTOP_PROTOCOL, "ready": ready,
            "stopping": self.closing, "pid": os.getpid(), "ollama_port": self.ollama_port,
            "world": world_key(sim.store.path) if sim else None, "model": model,
            "world_id": sim.store.world_id if sim else None, "schema_version": CURRENT_VERSION,
            "world_runtime": sim.runtime_id if sim else None,
            "concurrent_worlds": self.world_workers is not None,
        }

    def world_runtime(self, world):
        """Owner-only, world-scoped runtime sample for WATCHTOWER."""
        if not valid_world_id(world) or self.manager is None or self.world_workers is None:
            raise RequestDenied(404, "Choose a registered world.")
        item = self.manager.find(world)
        active = self.manager.active
        sim = active if active and active.store.world_id == world else self.world_workers.simulation(world)
        if sim is None:
            return {"world": world, "state": "stopped", "instance": None}
        try:
            snapshot = sim.snapshot(mode="admin", controller=None, owner_view=True)
        except (RuntimeError, TimeoutError) as exc:
            process = getattr(sim, "process", None)
            alive = process.is_alive() if process is not None else False
            return {"world": world, "instance": sim.runtime_id,
                    "state": "unknown" if alive else "failure",
                    "status": {"error": str(exc), "busy": None, "paused": None,
                               "stopping": not alive, "worker_alive": alive,
                               "exit_code": (process.exitcode if process is not None and not alive else None)},
                    "activity": {}, "location": None, "world_tick": None,
                    "pid": getattr(sim, "pid", None),
                    "execution": getattr(sim, "execution", "in-process-thread")}
        worker_info = {}
        if getattr(sim, "execution", None) == "isolated-process":
            try: worker_info = self.world_workers._record(world, snapshot=snapshot)
            except (OSError, RuntimeError, ValueError): worker_info = {}
        status = snapshot["status"]
        if getattr(sim, "execution", None) == "isolated-process":
            status["simulation_thread_alive"] = status.get("worker_alive")
            status["worker_alive"] = bool(sim.process.is_alive())
        activity = snapshot["activity"]
        raw_config = snapshot.get("config", {})
        effective_settings = {key: raw_config.get(key, value)
                              for key, value in default_model_settings().items()}
        effective_settings.update({key: raw_config.get(key, value) for key, value in
                                   (("model", "qwen3.8:27b"), ("cognitive", {}), ("behavior", {"version": 1, "journal_limit": None}))})
        if status.get("stopping"):
            phase = "stopping"
        elif status.get("busy"):
            phase = "inference_in_progress"
        elif status.get("error") or not status.get("worker_alive"):
            phase = "failure"
        elif status.get("paused"):
            phase = "paused"
        else:
            phase = "running"
        return {"world": item.id, "instance": sim.runtime_id, "state": phase,
                "status": status, "activity": activity, "location": snapshot.get("place"),
                "world_tick": snapshot.get("tick"), "pid": getattr(sim, "pid", os.getpid()),
                "execution": getattr(sim, "execution", "in-process-thread"),
                "process_created_at": getattr(sim, "created_at", None),
                "source_identity": getattr(sim, "source_identity", None),
                "configuration": effective_settings,
                "resources": worker_info.get("resources"),
                "inference_queue": self.inference_broker.status() if self.inference_broker else None}

    def command_world_runtime(self, world, instance, action):
        if not valid_world_id(world) or self.manager is None or self.world_workers is None:
            raise RequestDenied(404, "Choose a registered world.")
        current = self.world_runtime(world)
        if action == "start":
            if current["state"] != "stopped" or instance is not None:
                raise RequestDenied(409, "This world already has a runtime. Refresh before operating.")
            try:
                self.world_workers.start(world)
            except (OSError, RuntimeError, ValueError) as exc:
                raise RequestDenied(409, f"World worker could not start: {exc}") from exc
        else:
            if (current["state"] in {"stopped", "unknown", "stopping"}
                    or current["state"] == "failure" and action not in {"stop", "restart"}
                    or current["instance"] != instance):
                raise RequestDenied(409, "World is stopped or its runtime changed. Refresh before operating.")
            try:
                self.world_workers.operate(world, action)
            except (OSError, RuntimeError, ValueError) as exc:
                raise RequestDenied(409, f"World worker operation failed: {exc}") from exc
        return self.world_runtime(world)


class LocalHandler(BaseHTTPRequestHandler):
    server_version = "YGGDRASIL/0.1"
    timeout = 6
    private_transport = False

    def log_message(self, message, *args):
        LOG.debug(message, *args)

    def response(self, status, content, mime="application/json; charset=utf-8", cookies=()):
        if not isinstance(content, bytes):
            content = json.dumps(content, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
        self.start_response(status, mime, len(content), cookies)
        self.wfile.write(content)

    def start_response(self, status, mime, length, cookies=(), *, filename=None):
        self.send_response(status)
        for key, value in {
            "Content-Type": mime, "Content-Length": str(length), "Cache-Control": "no-store",
            "Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff",
            "Cross-Origin-Resource-Policy": "same-origin", "Referrer-Policy": "no-referrer",
        }.items():
            self.send_header(key, value)
        for cookie in cookies:
            self.send_header("Set-Cookie", cookie)
        if filename is not None:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        if self.private_transport:
            self.send_header("Strict-Transport-Security", "max-age=86400")
        self.end_headers()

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

    def session(self):
        return self.server.sessions.identify(self.bearer())

    def do_GET(self):
        self.dispatch(False)

    def do_POST(self):
        self.dispatch(True)

    def dispatch(self, post):
        with self.server.flow:
            deferred = self.dispatch_current(post)
        if deferred is not None:
            # Slow downloads and Ollama diagnostics must not hold up control traffic.
            try:
                deferred()
            except ValueError as exc:
                self.response(400, {"error": str(exc)})
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                pass
            except (OSError, RuntimeError, sqlite3.Error):
                LOG.exception("Deferred request failed")
                self.response(500, {"error": "Local operation failed. See the application console."})

    def dispatch_current(self, post):
        try:
            if not self.authorized(post):
                self.response(403, {"error": "Loopback requests require the application origin."})
                return
            path = urlsplit(self.path)
            if path.scheme or path.netloc:
                raise Rejected("Use an application path.")
            if not post and path.path == "/api/client":
                self.respond_client()
                return
            if not post and path.path == "/api/ready":
                if self.private_transport:
                    self.response(404, {"error": "Unknown resource."})
                    return
                readiness = self.server.readiness()
                self.response(200 if readiness["ready"] else 503, readiness)
                return
            if self.server.closing:
                self.response(503, {"error": "The simulation is stopping."})
                return
            if post:
                return self.handle_post(path.path)
            else:
                return self.handle_get(path.path, parse_qs(path.query, max_num_fields=12))
        except RequestDenied as exc:
            self.response(exc.status, {"error": str(exc)})
        except (Rejected, ValueError) as exc:
            self.response(400, {"error": str(exc)})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except (OSError, RuntimeError, sqlite3.Error):
            LOG.exception("Request failed")
            self.response(500, {"error": "Local operation failed. See the application console."})

    def foundry_allowed(self, mode):
        return mode == ("foundry" if self.private_transport else "admin")

    def can_view_archive(self, mode):
        return mode in {"observer", "admin"}

    def respond_client(self):
        self.response(200, {"transport": "local", "mode": "observer", "modes": sorted(MODES),
                            "archive": True, "paired": True})

    def send_action_log(self, sim, session):
        with SpooledTemporaryFile(max_size=1024 * 1024) as download:
            output = io.TextIOWrapper(download, encoding="utf-8-sig", newline="")
            try:
                sim.store.write_action_log(output)
                output.flush()
            finally:
                output.detach()
            length = download.tell()
            download.seek(0)
            with self.server.flow:
                if self.server.sim is not sim or self.session() != session or not self.can_view_archive(session[0]):
                    self.response(403, {"error": "The viewing session changed. Open Events and try again."})
                    return
                self.start_response(200, "text/csv; charset=utf-8", length, filename="yggdrasil-actions.csv")
            shutil.copyfileobj(download, self.wfile)

    def send_history_workbook(self, sim, session):
        with TemporaryDirectory(prefix="yggdrasil-history-") as directory:
            root = Path(directory)
            snapshot = root / "world.sqlite3"
            source = sqlite3.connect(sim.store.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
            try:
                with closing(sqlite3.connect(snapshot)) as target:
                    with target:
                        source.backup(target)
            finally:
                source.close()
            with sim.diagnostics.queue.mutex:
                pending = list(sim.diagnostics.queue.queue)
            diagnostics = []
            if sim.diagnostics.path.is_file():
                with closing(sim.diagnostics.connect(readonly=True)) as records:
                    diagnostics = [{"id": key, "collected": collected, "payload": payload}
                                   for key, collected, payload in records.execute(
                                       "SELECT id,collected,payload FROM records ORDER BY id")]
            persisted_decisions = set()
            for item in diagnostics:
                try:
                    persisted_decisions.add(json.loads(item["payload"]).get("decision"))
                except (TypeError, ValueError):
                    pass
            for collected, record in pending:
                if record.get("decision") not in persisted_decisions:
                    diagnostics.append({"id": None, "collected": collected,
                                        "payload": json.dumps(record, ensure_ascii=False)})
            workbook = root / "resident-history.xlsx"
            with closing(sqlite3.connect(snapshot)) as db:
                write_workbook(db, workbook, diagnostics=diagnostics,
                               diagnostics_dropped=sim.diagnostics.dropped)
            with self.server.flow:
                if (self.server.sim is not sim or self.session() != session
                        or session[0] != "admin" or self.private_transport):
                    self.response(403, {"error": "The Administrator session changed. Reopen it and try again."})
                    return
                self.start_response(200,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    workbook.stat().st_size, filename="yggdrasil-resident-history.xlsx")
            with workbook.open("rb") as content:
                shutil.copyfileobj(content, self.wfile)

    def send_decision_diagnostics(self, sim, session, before, download):
        rows = sim.diagnostics.records(before, DIAGNOSTIC_LIMIT if download else 50)
        queued = {row["event_id"]: row for row in rows if row.get("outcome") == "queued" and row.get("event_id")}
        if queued:
            with self.server.flow, sim.store.lock:
                if self.server.sim is sim:
                    receipts = sim.store.db.execute(
                        "SELECT e.id,e.kind,d.event_id,d.id FROM events e JOIN decisions d "
                        "ON d.event_id=json_extract(e.details,'$.request_event') "
                        "WHERE e.id>=? AND e.kind IN ('archive_result','archive_unavailable') ORDER BY e.id",
                        (min(queued),)).fetchall()
                    for event, kind, request, decision in receipts:
                        if request in queued and queued[request]["decision"] == decision:
                            queued[request]["archive_receipt"] = {"event_id": event, "kind": kind}
        if download:
            content = "".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in rows).encode()
        with self.server.flow:
            if self.server.sim is not sim or self.session() != session or not self.can_view_archive(session[0]):
                self.response(403, {"error": "The viewing session changed. Open Events and try again."})
                return
            if not download:
                self.response(200, {"records": rows, "enabled": sim.diagnostics.enabled, "dropped": sim.diagnostics.dropped})
                return
            self.start_response(200, "application/x-ndjson; charset=utf-8", len(content),
                                filename="yggdrasil-decision-diagnostics.jsonl")
        self.wfile.write(content)

    def lab_allowed(self, mode):
        return mode == ("lab" if self.private_transport else "admin")

    def send_lab_export(self, session, identifier, item):
        if (item == "sable-evidence/private-execution.jsonl" and
                (session[0] != "admin" or self.private_transport)):
            self.response(403, {"error": "Private sealed Sable request traces are available only from the local Windows Administrator session."})
            return
        path = self.server.test_lab.export(identifier, item)
        with path.open("rb") as source:
            with self.server.flow:
                if self.session() != session or not self.lab_allowed(session[0]):
                    self.response(403, {"error": "The Test Lab session changed."})
                    return
                mime = ("text/csv; charset=utf-8" if path.suffix == ".csv" else
                        "text/markdown; charset=utf-8" if path.suffix == ".md" else
                        "application/x-ndjson; charset=utf-8" if path.suffix == ".jsonl" else
                        "application/json; charset=utf-8")
                self.start_response(200, mime, path.stat().st_size,
                                    filename=f"test-lab-{identifier[:8]}-{path.parent.name}-{path.name}")
            shutil.copyfileobj(source, self.wfile)

    def handle_get(self, path, query):
        sim = self.server.sim
        if path == "/api/test-lab/ready" and self.server.test_lab_only:
            self.response(200, {"ready": True, "pid": os.getpid(), "mode": "standalone-test-lab",
                                "api_version": TEST_LAB_API_VERSION})
            return
        if path == "/" and self.server.test_lab_only:
            self.response(200, (PROJECT / "web" / "test-lab-standalone.html").read_bytes(),
                          "text/html; charset=utf-8")
            return
        if path == "/" and self.server.manager and self.server.manager.active is None:
            self.response(200, (PROJECT / "web" / "world-lab-empty.html").read_bytes(),
                          "text/html; charset=utf-8")
            return
        if path in ASSETS:
            file, mime = ASSETS[path]
            asset = PROJECT / "web" / file if file else None
            if asset is not None and not asset.is_file():
                self.response(503, {"error": "The browser assets are missing."})
                return
            self.response(200 if asset else 204, asset.read_bytes() if asset else b"", mime)
            return
        session = self.session()
        if session is None:
            self.response(401, {"error": "Open an application session."})
            return
        mode, controller = session
        if path == "/api/admin/resident-computing/worlds":
            if mode != "admin":
                raise RequestDenied(403, "Resident computing inspection requires an Administrator session.")
            result = resident_computing_http.active_worlds(self.server, controller)
            if self.session() != session:
                raise RequestDenied(401, "The Administrator session changed.")
            self.response(200, result)
            return
        if path == "/api/admin/resident-computing/projects":
            if mode != "admin":
                raise RequestDenied(403, "Resident computing inspection requires an Administrator session.")
            world_id = query.get("world", [""])[0]
            result = resident_computing_http.inspect_projects(self.server, world_id, controller)
            if self.session() != session:
                raise RequestDenied(401, "The Administrator session changed.")
            self.response(200, result)
            return
        if path == "/api/admin/resident-computing/project":
            if mode != "admin":
                raise RequestDenied(403, "Resident computing inspection requires an Administrator session.")
            result = resident_computing_http.inspect_project(self.server,
                query.get("world", [""])[0], query.get("project", [""])[0], controller)
            if self.session() != session:
                raise RequestDenied(401, "The Administrator session changed.")
            self.response(200, result)
            return
        if path == "/api/admin/resident-computing/source":
            if mode != "admin":
                raise RequestDenied(403, "Resident computing inspection requires an Administrator session.")
            start = query.get("start", ["1"])[0]
            end = query.get("end", ["40"])[0]
            if not start.isascii() or not start.isdecimal() or not end.isascii() or not end.isdecimal():
                raise Rejected("Source line numbers must be positive integers.")
            result = resident_computing_http.read_source(self.server,
                query.get("world", [""])[0], query.get("project", [""])[0],
                query.get("path", [""])[0], controller, int(start), int(end))
            if self.session() != session:
                raise RequestDenied(401, "The Administrator session changed.")
            self.response(200, result)
            return
        if path.startswith("/api/test-lab/"):
            if not self.lab_allowed(mode) or self.server.test_lab is None:
                raise RequestDenied(403, "Open the authorized Test Lab controls.")
            section = path.removeprefix("/api/test-lab/")
            lab = self.server.test_lab
            if section == "capabilities":
                return lambda: self.response(200, lab.capabilities(owner_gpu=mode == "admin" and not self.private_transport))
            if section == "configs":
                self.response(200, {"configs": lab.configs()})
            elif section == "runs":
                self.response(200, {"runs": lab.runs()})
            elif section.startswith("status/"):
                self.response(200, lab.status(section.removeprefix("status/")))
            elif section.startswith("actions/"):
                identifier, separator, arm = section.removeprefix("actions/").partition("/")
                if not separator or not arm.isascii() or not arm.isdecimal():
                    raise Rejected("Choose a Test Lab arm.")
                cursor = query.get("after", ["0"])[0]
                if not cursor.isascii() or not cursor.isdecimal() or len(cursor) > 18:
                    raise Rejected("Invalid Test Lab action cursor.")
                self.response(200, lab.actions(identifier, int(arm), int(cursor)))
            elif section.startswith("export/"):
                identifier, separator, item = section.removeprefix("export/").partition("/")
                if not separator:
                    raise Rejected("Choose a Test Lab export.")
                return lambda: self.send_lab_export(session, identifier, item)
            else:
                self.response(404, {"error": "Unknown Test Lab resource."})
            return
        if path == "/api/watchtower-admin":
            if mode != "admin" or self.private_transport:
                self.response(403, {"error": "Manage devices on the Windows host."})
                return
            access = self.server.watchtower
            self.response(200, {"enabled": bool(access), **(access.list_devices() if access else {})})
        elif path == "/api/foundry":
            if not self.foundry_allowed(mode):
                raise RequestDenied(403, "Open the authorized Foundry controls.")
            self.response(200, sim.foundry_stock())
        elif path == "/api/world-manager":
            if mode != "admin" or self.private_transport:
                raise RequestDenied(403, "Manage worlds on the Windows host in Administrator mode.")
            manager = self.server.manager
            self.response(200, {"available": bool(manager), **(manager.describe() if manager else {})})
        elif path == "/api/admin/build-info":
            if mode != "admin" or self.private_transport:
                raise RequestDenied(403, "System build information is available in local Administrator mode.")
            self.response(200, BUILD_INFO)
        elif path == "/api/admin/watchtower-world-runtime":
            if mode != "admin" or self.private_transport:
                raise RequestDenied(403, "Multi-world runtime diagnostics are available to the local owner only.")
            world = query.get("world", [""])[0]
            self.response(200, self.server.world_runtime(world))
        elif path == "/api/internet-archive":
            if mode not in {"admin", "observer"} or self.private_transport:
                raise RequestDenied(403, "Reading records are available to the local owner.")
            self.response(200, sim.archive_research())
        elif path == "/api/world":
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
            state = sim.snapshot(mode=mode, controller=controller, owner_view=self.can_view_archive(mode))
            if mode == "admin":
                state["world_manager"] = self.server.manager is not None
            self.response(200, state)
        elif path == "/api/mail":
            if mode != "mail":
                self.response(403, {"error": "Correspondence requires the mailbox session."})
                return
            before = query.get("before", [""])[0]
            if before and (not before.isascii() or not before.isdecimal() or len(before) > 18):
                raise Rejected("Invalid mail cursor.")
            self.response(200, sim.correspondence(int(before) if before else None))
        elif path == "/api/conversation":
            if mode != "visitor":
                self.response(403, {"error": "Conversation history requires Visitor mode."})
                return
            before = query.get("before", [""])[0]
            if before and (not before.isascii() or not before.isdecimal() or len(before) > 18):
                raise Rejected("Invalid conversation cursor.")
            self.response(200, sim.conversation(int(before) if before else None))
        elif path == "/api/stewardship":
            if mode != "admin" or self.private_transport:
                self.response(403, {"error": "Stewardship requires local Administrator mode."})
                return
            self.response(200, sim.stewardship())
        elif path == "/api/models":
            if mode != "admin":
                self.response(403, {"error": "Administrator mode is required."})
                return
            provider = sim.provider
            return lambda: self.response(200, provider.status())
        elif path == "/api/history/export":
            if mode != "admin" or self.private_transport:
                raise RequestDenied(403, "Complete history export requires local Administrator mode.")
            return lambda: self.send_history_workbook(sim, session)
        elif path == "/api/events/export":
            if not self.can_view_archive(mode):
                self.response(403, {"error": "Export requires an owner observation session."})
                return
            return lambda: self.send_action_log(sim, session)
        elif path in {"/api/decision-diagnostics", "/api/decision-diagnostics/export"}:
            if not self.can_view_archive(mode):
                raise RequestDenied(403, "Decision diagnostics require an owner observation session.")
            before = query.get("before", [""])[0]
            if before and (not before.isascii() or not before.isdecimal() or len(before) > 18 or int(before) < 1):
                raise Rejected("Invalid diagnostics cursor.")
            return lambda: self.send_decision_diagnostics(sim, session, int(before) if before else None,
                                                          path.endswith("/export"))
        elif path.startswith("/api/archive/"):
            if not self.can_view_archive(mode):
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
            if path == "/api/events" and not self.can_view_archive(mode):
                self.response(403, {"error": "History access requires an owner observation session."})
                return
            before = query.get("before", [None])[0]
            if before is not None and (not before.isdecimal() or len(before) > 18):
                raise Rejected("Invalid history cursor.")
            cursor = int(before) if before else None
            with sim.store.lock:
                rows = (sim.store.events(sim.store.db, before=cursor) if path == "/api/events"
                        else sim.store.artifacts(sim.store.db, before=cursor,
                                                 shared_only=not self.can_view_archive(mode)))
            self.response(200, rows)
        elif path.startswith("/api/creations/"):
            identifier = path.removeprefix("/api/creations/")
            visitor = not self.can_view_archive(mode)
            item = sim.creation(identifier, visitor=visitor)
            self.response(200 if item else 404, item or {"error": "Creation unavailable."})
        else:
            self.response(404, {"error": "Unknown resource."})

    def read_json(self, *, max_bytes=8192):
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or len(length) > 7 or not 0 < int(length) <= max_bytes:
            raise Rejected(f"Request body must be 1 to {max_bytes} bytes.")
        try:
            data = json.loads(self.rfile.read(int(length)).decode("utf-8"))
        except (UnicodeError, ValueError, RecursionError):
            raise Rejected("Invalid JSON request.") from None
        if not isinstance(data, dict):
            raise Rejected("Expected a JSON object.")
        return data

    def open_session(self, data):
        if set(data) != {"mode"}:
            raise Rejected("Choose one local viewing mode.")
        token = self.server.sessions.issue(data["mode"], self.bearer())
        self.response(200, {"token": token, "mode": data["mode"]})

    def restrict_post(self, path, data):
        return False

    def handle_post(self, path):
        data = self.read_json(max_bytes=2_200_000 if path == "/api/test-lab/sable-bundle/import" else 8192)
        if self.restrict_post(path, data):
            return
        if path == "/api/session":
            self.open_session(data)
            return
        session = self.session()
        if session is None:
            self.response(401, {"error": "Open an application session."})
            return
        mode, controller = session
        if path.startswith("/api/admin/resident-computing/"):
            if mode != "admin":
                raise RequestDenied(403, "Resident computing requires an Administrator session.")
            if path != "/api/admin/resident-computing/action" or set(data) != {"world", "operation", "arguments"}:
                raise Rejected("Choose one supported resident-computing request.")
            try:
                result = resident_computing_http.owner_action(self.server, data["world"], controller,
                    data["operation"], data["arguments"])
            except AdapterError as exc:
                if exc.code == "forbidden":
                    raise RequestDenied(403, str(exc)) from exc
                raise RequestDenied(400, str(exc)) from exc
            if self.session() != session:
                raise RequestDenied(401, "The Administrator session changed.")
            self.response(200, result)
            return
        if path.startswith("/api/test-lab/"):
            if not self.lab_allowed(mode) or self.server.test_lab is None:
                raise RequestDenied(403, "Open the authorized Test Lab controls.")
            lab = self.server.test_lab
            section = path.removeprefix("/api/test-lab/")
            if section == "config/save":
                result = lab.save(data)
            elif section == "sable-bundle/import":
                if mode != "admin" or self.private_transport:
                    raise RequestDenied(403, "Import sealed Sable bundles from the local Windows Administrator session.")
                result = lab.import_sable_bundle(data)
            elif section == "config/duplicate":
                result = lab.duplicate(data)
            elif section.startswith("config/") and section.endswith("/delete"):
                if mode != "admin" or self.private_transport or data:
                    raise RequestDenied(403, "Delete saved configurations from the local Windows Administrator session.")
                result = lab.delete_config(section[len("config/"):-len("/delete")])
            elif section == "readiness":
                requested_config = data.get("config") if isinstance(data, dict) else None
                if (isinstance(requested_config, dict) and requested_config.get("device") == "gpu"
                        and (mode != "admin" or self.private_transport)):
                    raise RequestDenied(403, "GPU readiness details are available only in the local Windows Administrator session.")
                # dispatch() executes this after releasing the shared flow lock;
                # the stable GPU sample must not block run controls.
                return lambda: self.response(200, lab.readiness(data))
            elif section == "gpu/clearance":
                if mode != "admin" or self.private_transport:
                    raise RequestDenied(403, "Single-use GPU owner receipts are issued only by the local Windows Administrator session.")
                result = lab.authorize_gpu(data)
            elif section == "run/start":
                if (isinstance(data, dict) and (mode != "admin" or self.private_transport)
                        and lab.config_device(data.get("config_id", "")) == "gpu"):
                    raise RequestDenied(403, "GPU experiments can be started from the local owner session only.")
                result = (lab.start_owner(data) if isinstance(data, dict) and mode == "admin"
                          and not self.private_transport and lab.config_device(data.get("config_id", "")) == "gpu"
                          else lab.start(data))
            elif section == "runs/cleanup":
                if mode != "admin" or self.private_transport or data:
                    raise RequestDenied(403, "Bulk cleanup requires local Administrator confirmation.")
                result = lab.cleanup_runs()
            elif section == "shutdown":
                if mode != "admin" or self.private_transport or data:
                    raise RequestDenied(403, "Stop the standalone backend from its local controls.")
                if ((lab.process is not None and lab.process.poll() is None)
                        or lab.worker_busy()):
                    raise Rejected("An experiment worker is still active. Cancel it and wait for its result before stopping Test Lab.")
                threading.Thread(target=self.server.shutdown, name="test-lab-shutdown", daemon=True).start()
                result = {"stopping": True}
            elif section.startswith("run/"):
                identifier, separator, command = section.removeprefix("run/").partition("/")
                if not separator or data:
                    raise Rejected("Choose a Test Lab run control without extra data.")
                if command == "delete":
                    if mode != "admin" or self.private_transport:
                        raise RequestDenied(403, "Delete experiments from the local Windows Administrator session.")
                    result = lab.delete_run(identifier)
                else:
                    result = lab.control(identifier, command)
            else:
                self.response(404, {"error": "Unknown Test Lab operation."})
                return
            self.response(200, result)
            return
        if path == "/api/foundry/give":
            if not self.foundry_allowed(mode):
                raise RequestDenied(403, "This session cannot give Foundry materials.")
            self.response(200, self.server.sim.foundry_delivery(data))
            return
        family, _, action = path.removeprefix("/api/").partition("/")
        if not path.startswith("/api/") or family not in {"visitor", "admin", "mail"}:
            self.response(404, {"error": "Unknown capability group."})
            return
        if family != mode:
            self.response(403, {"error": f"Switch to {family} mode to use this capability."})
            return
        if family == "admin" and action == "watchtower-world-command":
            if self.private_transport or self.server.world_workers is None:
                raise RequestDenied(403, "Concurrent world controls are available to the local owner only.")
            if set(data) != {"world", "instance", "action"} or data["action"] not in {
                    "start", "stop", "pause", "resume", "restart"}:
                raise Rejected("Choose a supported world and lifecycle action.")
            result = self.server.command_world_runtime(data["world"], data["instance"], data["action"])
            self.response(200, result)
            return
        sim = self.server.sim
        if family == "admin" and action == "shutdown" and sim is None and self.server.manager:
            self.server.closing = True
            threading.Thread(target=self.server.shutdown, name="empty-world-lab-shutdown", daemon=True).start()
            self.response(200, {"stopping": True})
            return
        if family == "admin" and action.startswith("world-manager/"):
            manager = self.server.manager
            if self.private_transport or not manager:
                raise RequestDenied(403, "World Manager is available on the Windows host.")
            command = action.removeprefix("world-manager/")
            prepare = self.prepare_checkpoint_restore if command == "restore" else self.server.prepare_world
            result = manager.execute(command, data, self.server.make_world, prepare, self.server.attach_world)
            self.response(200, result)
            return
        with sim.condition:
            if self.session() != session:
                raise RequestDenied(401, "This viewing session has changed.")
            if family == "mail":
                result = sim.mail_command(action, data)
            elif family == "admin":
                if self.private_transport:
                    raise RequestDenied(403, "Manage the world on the Windows host.")
                if action == "watchtower-command":
                    if (set(data) != {"world", "instance", "action", "data"}
                            or data["world"] != sim.store.world_id or data["instance"] != sim.runtime_id):
                        raise RequestDenied(409, "The world runtime changed. Refresh management state.")
                    command, payload = data["action"], data["data"]
                    if command in {"pause", "resume"} and payload == {}:
                        result = sim.admin(command, {})
                    elif command in {"mail-send", "mail-read"} and isinstance(payload, dict):
                        result = sim.mail_command(command.removeprefix("mail-"), payload)
                    else:
                        raise RequestDenied(400, "Unsupported guarded management command.")
                elif action.startswith("watchtower/"):
                    result = self.manage_watchtower(action.removeprefix("watchtower/"), data)
                elif action.startswith("steward/"):
                    result = sim.steward(action.removeprefix("steward/"), data)
                else:
                    if action == "shutdown" and data and data != {
                        "world": sim.store.world_id, "revision": sim.runtime_id
                    }:
                        raise RequestDenied(409, "The selected world changed before shutdown.")
                    result = sim.admin(action, data)
                    if action == "restore" and self.server.watchtower:
                        self.server.watchtower.invalidate()
            else:
                result = sim.visitor(action, data, controller=controller)
        if family == "admin" and action == "shutdown" and not self.server.closing:
            self.server.closing = True
            threading.Thread(target=self.server.shutdown, name="http-shutdown", daemon=True).start()
        self.response(200, result)

    def prepare_checkpoint_restore(self, world):
        access = self.server.prepare_world(world)
        if access is not None:
            access.invalidate()
        return access

    def manage_watchtower(self, action, data):
        access = self.server.watchtower
        if access is None:
            raise Rejected("The private WATCHTOWER listener is disabled.")
        if action == "challenge" and set(data) == {"modes"}:
            result = access.challenge(data["modes"])
        elif action == "approve" and set(data) == {"id"}:
            result = access.approve(data["id"])
        elif action == "revoke" and set(data) == {"id"}:
            result = access.revoke(data["id"])
            self.server.sim.release_controller(data["id"])
        else:
            raise Rejected("Unsupported device management operation.")
        return result


class WatchtowerHandler(LocalHandler):
    private_transport = True

    def authorized(self, post=False):
        access = self.server.watchtower
        if self.headers.get("Host") != urlsplit(access.origin).netloc:
            return False
        if self.headers.get("Sec-Fetch-Site") not in {None, "same-origin", "none"}:
            # A shared link may open the static app shell. Data and actions
            # still require requests from the app itself.
            return (not post and self.path == "/"
                    and self.headers.get("Sec-Fetch-Mode") == "navigate"
                    and self.headers.get("Sec-Fetch-Dest") == "document")
        return not post or (self.headers.get("Origin") == access.origin
                            and self.headers.get_content_type() == "application/json")

    def cookie(self, name):
        value = self.headers.get("Cookie", "")
        if len(value) > 4096:
            return None
        try:
            cookies = SimpleCookie(value)
        except CookieError:
            return None
        token = cookies[name].value if name in cookies else ""
        return token if TOKEN.fullmatch(token) else None

    @staticmethod
    def cookie_header(name, value, ttl):
        return f"{name}={value}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age={ttl}"

    def session(self):
        identity = self.server.watchtower.identify(self.cookie(COOKIE))
        return identity[:2] if identity else None

    def can_view_archive(self, mode):
        token = self.cookie(COOKIE)
        identity = self.server.watchtower.identify(token)
        return bool(mode == "observer" and identity and "observer" in identity[2])

    def respond_client(self):
        access = self.server.watchtower
        token = self.cookie(COOKIE)
        info = access.identify(token)
        result = {"transport": "private", "paired": info is not None}
        if self.server.world_controls:
            result["world_controls"] = True
        if info:
            result.update(mode=info[0], modes=sorted(set(info[2]) | {"observer"}),
                          archive="observer" in info[2], csrf=access.csrf(token))
        else:
            result.update(access.pair_state(self.cookie(COOKIE + "-pending")))
        self.response(200, result)

    def restrict_post(self, path, data):
        access = self.server.watchtower
        if path == "/api/pair" and set(data) == {"code", "label"}:
            pending, confirmation = access.submit(data["code"], data["label"])
            self.response(200, {"pending": True, "confirmation": confirmation},
                          cookies=[self.cookie_header(COOKIE + "-pending", pending, 300)])
            return True
        if path == "/api/pair/activate" and not data:
            token, mode, modes = access.activate(self.cookie(COOKIE + "-pending"))
            self.response(200, {"transport": "private", "paired": True, "mode": mode,
                                "modes": sorted(set(modes) | {"observer"}), "archive": "observer" in modes,
                                "csrf": access.csrf(token)},
                          cookies=[self.cookie_header(COOKIE, token, 43_200), self.cookie_header(COOKIE + "-pending", "", 0)])
            return True
        token = self.cookie(COOKIE)
        if access.identify(token) is None:
            self.response(401, {"error": "Pair this device on the Windows host."})
            return True
        if not access.check_csrf(token, self.headers.get("X-Yggdrasil-CSRF", "")):
            self.response(403, {"error": "This request is missing its device session validation."})
            return True
        return False

    def open_session(self, data):
        if set(data) != {"mode"} or not isinstance(data["mode"], str):
            raise Rejected("Choose one authorized viewing mode.")
        access = self.server.watchtower
        token = access.switch(self.cookie(COOKIE), data["mode"])
        self.response(200, {"mode": data["mode"], "csrf": access.csrf(token)},
                      cookies=[self.cookie_header(COOKIE, token, 43_200)])


class WatchtowerServer(LocalServer):
    def __init__(self, port, simulation, access, *, flow=None, test_lab=None, world_controls=False):
        self.sim = simulation
        self.closing = False
        self.watchtower = access
        self.world_controls = world_controls
        self.flow = flow or threading.RLock()
        self.manager = None
        self.test_lab = test_lab
        self.test_lab_only = False
        ThreadingHTTPServer.__init__(self, ("127.0.0.1", port), WatchtowerHandler)
        self.origin = access.origin


def main():
    parser = argparse.ArgumentParser(description="Launch the local YGGDRASIL simulation.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--ollama-port", type=int, default=DEFAULT_OLLAMA_PORT)
    parser.add_argument("--ollama-cpu-threads", type=int, metavar="COUNT",
                        help="Use CPU-only Ollama generation with this thread count.")
    parser.add_argument("--data", type=Path, default=DEFAULT_WORLD)
    initialization = parser.add_mutually_exclusive_group()
    initialization.add_argument("--require-existing", action="store_true")
    initialization.add_argument("--initialize-world", action="store_true",
                                help="Permit an empty default deployment to create a world.")
    parser.add_argument("--world-id", help="Require an existing world with this stable deployment identity.")
    parser.add_argument("--archive-config", type=Path, help="Private optional Internet Archive budgets and public search keys.")
    parser.add_argument("--sky-config", type=Path, help="Private optional Shared Sky reference settings.")
    parser.add_argument("--watchtower-origin", help="Enable the restricted listener for this preapproved HTTPS origin.")
    parser.add_argument("--watchtower-port", type=int, default=8777, help="Private proxy target on 127.0.0.1.")
    parser.add_argument("--test-lab-only", action="store_true",
                        help="Run the disposable Test Lab UI without starting an inhabitant simulation.")
    parser.add_argument("--empty-world-lab", action="store_true",
                        help="Open a new isolated World Laboratory with no resident world selected.")
    parser.add_argument("--watchtower-world-controls", action="store_true", help="Show the separately hosted controls link.")
    parser.add_argument("--enable-resident-computing-lab", action="store_true",
                        help="Attach pinned CPython-WASI assets to disposable laboratory worlds; disabled by default.")
    parser.add_argument("--open", action=argparse.BooleanOptionalAction, default=False,
                        help="Open the world in the default browser.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    manager = None
    server = None
    leases = []
    try:
        if not all(1 <= port <= 65535 for port in (args.port, args.ollama_port)):
            parser.error("Ports must be between 1 and 65535.")
        if args.ollama_cpu_threads is not None and not 1 <= args.ollama_cpu_threads <= 64:
            parser.error("Choose between 1 and 64 CPU inference threads.")
        if args.world_id is not None and not valid_world_id(args.world_id):
            parser.error("World identity must be 32 lowercase hexadecimal characters.")
        if not all((PROJECT / "web" / file).is_file() for file, _ in ASSETS.values()):
            raise RuntimeError("Browser assets are missing. Repair the YGGDRASIL project files.")
        if args.watchtower_origin:
            safe_origin(args.watchtower_origin)
            if not 1 <= args.watchtower_port <= 65535 or args.watchtower_port in {args.port, args.ollama_port}:
                parser.error("The private proxy target must use a different port.")
        sky_file = args.sky_config or PROJECT / "data" / "sky.json"
        sky_settings = SkySettings.from_file(sky_file) if args.sky_config or sky_file.is_file() else None
        research_file = args.archive_config or PROJECT / "data" / "internet-archive.json"
        research_settings = ResearchSettings.from_file(research_file) if args.archive_config or research_file.is_file() else None
        with ExitStack() as runtime:
            resource_governance = ResourceGovernance(world_data_directory(args.data) / "resource-governance.sqlite3")
            lab = TestLab(args.data.resolve().parent / ".test-lab",
                          mock_enabled=os.environ.get("YGG_TEST_LAB_MOCK") == "1", project=PROJECT,
                          resources=resource_governance)
            server = runtime.enter_context(LocalServer(args.port, None, args.ollama_port, test_lab=lab))
            lock_dir = endpoint_lease_dir(PROJECT)
            account_dir = Path(os.environ["LOCALAPPDATA"]) / "YGGDRASIL" / "leases" if (
                os.name == "nt" and os.environ.get("LOCALAPPDATA")
            ) else Path.home() / ".local" / "state" / "yggdrasil" / "leases"
            if args.empty_world_lab and args.data.exists() and not registry_path(args.data).exists():
                raise RuntimeError("A world database exists without a World Manager registry; inspect it before using empty-world mode.")
            bootstrap_empty = args.empty_world_lab or (
                not args.require_existing and args.data.resolve() != DEFAULT_WORLD.resolve()
                and not args.data.exists() and not registry_path(args.data).exists())
            if not args.test_lab_only:
                try:
                    for directory in (account_dir, lock_dir):
                        directory.mkdir(parents=True, exist_ok=True)
                        leases.append(FileLease(directory / f"ollama-{args.ollama_port}.lock"))
                except OSError as exc:
                    raise RuntimeError("Another YGGDRASIL backend is using this Ollama endpoint.") from exc
            compute_resources = runtime.enter_context(ServiceComputeResources(
                args.data.resolve().parent / ".resident-computing-service",
                bundled_runtime=PROJECT / "resident_compute" / ".runtime",
                laboratory_enabled=args.enable_resident_computing_lab))
            if args.test_lab_only:
                server.test_lab_only = True
                server.manager = None
                server.sim = None
                if args.open:
                    threading.Thread(target=webbrowser.open, args=(server.origin,), daemon=True).start()
                LOG.info("Standalone Test Lab at %s | disposable data %s", server.origin, args.data)
                server.serve_forever(poll_interval=0.2)
                return 0
            create = not args.require_existing and (
                args.initialize_world or args.data.resolve() != DEFAULT_WORLD.resolve()
            )
            empty = bootstrap_empty
            manager = WorldManager(args.data, args.world_id, create=create, empty=empty)
            manager.test_lab = lab
            server.manager = manager
            broker = InferenceBroker()
            server.inference_broker = broker
            installation_id = hashlib.sha256(os.fsencode(os.path.normcase(str(args.data.resolve())))).hexdigest()[:32]
            proxy = None

            def make_world(store):
                provider = Ollama(args.ollama_port, cpu_threads=args.ollama_cpu_threads)
                return Simulation(store, provider, LocalArchive(), sky_settings=sky_settings,
                                  research_settings=research_settings, held=True,
                                  inference_broker=broker, installation_id=installation_id,
                                  compute_runtime=compute_resources.runtime,
                                  compute_admission=compute_resources.admission)

            def make_worker(path, world, shared_broker, shared_installation):
                store = Store(path, create=False, expected_world=world)
                try:
                    provider = Ollama(args.ollama_port, cpu_threads=args.ollama_cpu_threads)
                    return Simulation(store, provider, LocalArchive(), sky_settings=sky_settings,
                                      research_settings=research_settings, held=True,
                                      inference_broker=shared_broker,
                                      installation_id=shared_installation,
                                      compute_runtime=compute_resources.runtime,
                                      compute_admission=compute_resources.admission)
                except BaseException:
                    store.close()
                    raise

            def prepare_world(world):
                if not args.watchtower_origin:
                    return None
                if server.watchtower and server.watchtower.world == world.id:
                    return server.watchtower
                private_db = args.data.resolve().parent / ".watchtower" / (world.id + ".sqlite3")
                return DeviceAccess(private_db, world.id, args.watchtower_origin)

            def attach_world(simulation, access):
                server.sim = simulation
                server.watchtower = access
                if proxy:
                    proxy.sim = simulation
                    proxy.watchtower = access

            server.make_world, server.prepare_world, server.attach_world = make_world, prepare_world, attach_world
            server.world_workers = ProcessWorldWorkers(args.data, installation_id,
                provider_factory=lambda world: Ollama(args.ollama_port, cpu_threads=args.ollama_cpu_threads),
                broker=broker, worker_options={"sky_settings": sky_settings,
                                                "research_settings": research_settings,
                                                **compute_resources.worker_options()},
                resources=resource_governance)
            sim = manager.start(make_world) if manager.selection() else None
            if sim:
                manager.validate_startup_profile()
                sim = manager.active
                server.world_workers.attach_primary(sim.store.world_id, sim.runtime_id)
                access = prepare_world(manager.selection())
                attach_world(sim, access)
            else:
                access = None
            if access:
                proxy = runtime.enter_context(WatchtowerServer(args.watchtower_port, sim, access,
                    flow=server.flow, test_lab=lab, world_controls=args.watchtower_world_controls))
                worker = threading.Thread(target=proxy.serve_forever, name="yggdrasil-watchtower", daemon=True)
                worker.start()
                runtime.callback(worker.join, 3)
                runtime.callback(proxy.shutdown)
                LOG.info("WATCHTOWER restricted proxy target is listening on 127.0.0.1:%s.", proxy.server_port)
            if sim:
                sim.release_hold()
            LOG.info("YGGDRASIL at %s | world %s", server.origin, sim.store.path if sim else "none")
            if args.open:
                threading.Thread(target=webbrowser.open, args=(server.origin,), daemon=True).start()
            server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        LOG.info("Console shutdown requested.")
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
        LOG.error("Launch failed: %s", exc)
        return 1
    finally:
        if server and server.world_workers:
            try:
                server.world_workers.close()
            except (OSError, RuntimeError, ValueError):
                LOG.exception("One or more secondary world workers did not stop cleanly.")
        if manager:
            try:
                manager.close()
                LOG.info("World saved. Backend stopped.")
            except (OSError, RuntimeError, ValueError, sqlite3.Error):
                LOG.exception("The selected world runtime did not stop cleanly.")
        if server and server.inference_broker:
            if not server.inference_broker.close():
                LOG.error("Inference admission broker did not reconcile all queued requests before shutdown.")
        for lease in reversed(leases):
            lease.close()
    return 0
