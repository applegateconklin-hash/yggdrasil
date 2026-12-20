"""Independent private WATCHTOWER management, backed by the existing World Manager."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
import re
import shutil
import sqlite3
from pathlib import Path
from secrets import token_urlsafe
import threading
import time
from urllib.parse import urlsplit, parse_qs
import uuid

import psutil

from . import desktop, world_manager
from .actions import Rejected
from .host_control import HostControlHandler, Lifecycle, ReceiptBook, REQUEST_ID, send
from .management_projection import Catalog, ReviewCursors, activity_progress
from .server import RequestDenied
from .store import FileLease
from .watchtower import DeviceAccess, TOKEN
from .resource_governance import ResourceGovernance
from .notification_center import NotificationCenter
from .test_lab import ResourceAdmissionError
from .test_lab import TestLab


PREFIX = "/watchtower"
COOKIE = "__Host-yggdrasil-management"
ROLES = {"observe", "mail", "control", "lab"}
ASSETS = {"/": ("management.html", "text/html; charset=utf-8"),
          "/management.js": ("management.js", "text/javascript; charset=utf-8"),
          "/management.css": ("management.css", "text/css; charset=utf-8")}


class RuntimeBridge:
    """Owner-local bridge to the backend's shared, world-scoped worker host."""

    def __init__(self, settings):
        self.settings = settings
        self.lifecycle = Lifecycle(settings)

    @property
    def supports_concurrency(self):
        """Only expose multi-world operations when the live host advertises them."""
        try:
            status = desktop.probe(self.settings)
        except (OSError, RuntimeError, ValueError):
            return False
        return bool(status and status.get("ready") and status.get("concurrent_worlds") is True)

    def status(self):
        probe = desktop.probe(self.settings)
        if probe is None:
            return {"state": "stopped", "world": None, "instance": None}
        if not probe.get("ready"):
            return {"state": "starting", "world": probe.get("world_id"),
                    "instance": probe.get("world_runtime")}
        state = self.lifecycle.owner_api("/api/state")
        if state.get("world_id") != probe.get("world_id") or state.get("world_runtime") != probe.get("world_runtime"):
            raise RuntimeError("World changed during health sampling; refresh before operating.")
        status = state["status"]
        progress = activity_progress(state["activity"], state["tick"])
        phase = ("stopping" if status["stopping"] else "inference_in_progress" if status["busy"]
                 else "failure" if status["error"] or not status["worker_alive"] else "paused" if status["paused"]
                 else "waiting" if progress["duration_elapsed"] or state["activity"]["kind"] in {
                     "idle", "waiting", "resting"} else "running")
        return {"state": phase, "world": state["world_id"], "instance": state["world_runtime"],
                "status": status, "activity": state["activity"], "location": state["place"],
                "activity_progress": progress,
                "waiting_reason": ("Activity duration elapsed; waiting for the next decision" if
                    progress["duration_elapsed"] else "Resident-selected quiet activity") if phase == "waiting" else None,
                "pid": probe["pid"], "world_tick": state["tick"]}

    def status_for(self, world):
        if not isinstance(world, str) or not re.fullmatch(r"[0-9a-f]{32}", world, re.ASCII):
            return {"state": "unknown", "world": world, "instance": None,
                    "error": "Invalid registered world identity."}
        primary = desktop.probe(self.settings)
        if primary is None:
            return {"state": "stopped", "world": world, "instance": None}
        if primary and primary.get("ready") and primary.get("world_id") == world:
            if self.supports_concurrency:
                try:
                    return self.lifecycle.owner_api("/api/admin/watchtower-world-runtime?world=" + world)
                except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
                    return {"state": "unknown", "world": world,
                            "instance": primary.get("world_runtime"),
                            "error": f"The host could not authoritatively sample this world: {exc}"}
            return self.status()
        try:
            return self.lifecycle.owner_api("/api/admin/watchtower-world-runtime?world=" + world)
        except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
            return {"state": "unknown", "world": world, "instance": None,
                    "error": f"The host could not authoritatively sample this world: {exc}"}

    def perform_world(self, action, world, instance, data):
        if not isinstance(world, str) or not re.fullmatch(r"[0-9a-f]{32}", world, re.ASCII):
            raise Rejected("Choose a registered world.")
        current = self.status()
        _, selected = desktop.resolve_world(self.settings)
        if current.get("world") == world or (
                action == "start" and current.get("state") == "stopped" and selected == world):
            return self.perform(action, world, instance, data)
        if current.get("state") == "stopped":
            raise RequestDenied(409, "Start the selected YGGDRASIL backend before starting a secondary world.")
        if action not in {"start", "stop", "pause", "resume", "restart"}:
            raise Rejected("Unsupported concurrent world operation.")
        return self.lifecycle.owner_api("/api/admin/watchtower-world-command",
                                        {"world": world, "instance": instance, "action": action})

    def perform(self, action, world, instance, data):
        if action == "start":
            # Acquire the established launcher mutex; WorldManager protects selection with its own lease.
            desktop.DESKTOP_DATA.mkdir(parents=True, exist_ok=True)
            with closing(FileLease(desktop.DESKTOP_DATA / "launch.lock")):
                if desktop.probe(self.settings) is not None:
                    raise Rejected("An existing runtime must stop before starting a different world.")
                with closing(world_manager.WorldManager(self.settings.world, self.settings.world_id, empty=True)) as manager:
                    item = manager.find(world)
                    manager.verify_world(item)
                    with manager.update() as db:
                        db.execute("UPDATE selection SET selected=? WHERE singleton=1", (world,))
                        manager.audit(db, "watchtower-select", world)
                _, problem = desktop.ensure_ollama(self.settings)
                if problem:
                    raise Rejected("Local Ollama is unavailable. No model was downloaded.")
                desktop.start_backend(self.settings)
            return self.status()
        if action == "stop":
            self.lifecycle.stop_world(world, instance)
            return self.status()
        if action == "restart":
            self.lifecycle.owner_api("/api/admin/world-manager/restart", {"world": world, "revision": instance})
            return self.status()
        return self.lifecycle.owner_api("/api/admin/watchtower-command",
                                        {"world": world, "instance": instance, "action": action, "data": data})


class Management:
    def __init__(self, base, root, bridge, expected_base=None, *, clock=time.time):
        self.root, self.bridge, self.clock = root.resolve(), bridge, clock
        self.root.mkdir(parents=True, exist_ok=True)
        self.catalog = Catalog(base, expected_base)
        self.catalog.registered()  # fail before creating authority if registry is unavailable
        self.receipts = ReceiptBook(self.root / "operations.sqlite3")
        self.cursors = ReviewCursors(self.root / "reviews.sqlite3")
        self.base = Path(base).resolve()
        self.resources = ResourceGovernance(world_manager.directory(self.base) / "resource-governance.sqlite3")
        self.notifications = NotificationCenter(
            self.root / "notifications.sqlite3",
            clock=lambda: datetime.fromtimestamp(self.clock(), timezone.utc).isoformat())
        self.lab = TestLab(self.base.parent / ".test-lab", mock_enabled=True,
                           project=desktop.PROJECT, resources=self.resources)
        self.operation = threading.Lock()

    def health(self):
        try:
            result = self.bridge.status()
        except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
            result = {"state": "disconnected", "world": None, "instance": None,
                      "error": str(exc)}
        return {**result, "sampled_at": self.clock(), "expires_at": self.clock()+10,
                "concurrency": ("Shared serialized inference across registered workers."
                                if getattr(self.bridge, "supports_concurrency", False) else
                                "One world runtime; simultaneous workers are not supported.")}

    def runtime_for(self, world):
        """Return a fresh, world-scoped runtime sample without changing selection."""
        now = self.clock()
        if hasattr(self.bridge, "status_for"):
            try:
                result = self.bridge.status_for(world)
            except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
                result = {"state": "disconnected", "world": world, "instance": None, "error": str(exc)}
        else:
            health = self.health()
            result = health if health.get("world") == world else {
                "state": "unknown" if health["state"] in {"disconnected", "starting"} else "stopped",
                "world": world, "instance": None}
        return {**result, "world": world, "sampled_at": now, "expires_at": now+10}

    def overview(self, observe=True):
        items, selected = self.catalog.registered()
        health = self.health()
        worlds = []
        for item in items:
            runtime = self.runtime_for(item.id)
            view = {"world": item.id, "name": item.label, "selected": item.id == selected, "runtime": runtime}
            if observe:
                try:
                    record = self.catalog.observe(item.id, summary=True)
                    view.update({key: record[key] for key in ("resident", "resident_id", "location",
                                "last_successful_decision", "seconds_since_decision", "last_reading", "latest_event")})
                except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
                    view["error"] = str(exc)
            worlds.append(view)
        self.notifications.ingest(self.catalog, [item.id for item in items], self.runtime_for)
        try:
            for run in self.lab.runs():
                status = run.get("status", {})
                if status.get("state") == "COMPLETE":
                    self.notifications.emit("run:" + run["id"] + ":complete", "test-lab", None,
                        "experiment_complete", "Experiment complete", "A disposable experiment completed.")
                elif status.get("state") in {"FAILED", "BLOCKED", "INTERRUPTED"}:
                    self.notifications.emit("run:" + run["id"] + ":" + status["state"], "test-lab", None,
                        "experiment_failed", "Experiment did not complete", "A disposable experiment stopped before successful completion.")
        except (OSError, RuntimeError, ValueError, sqlite3.Error):
            pass
        return {"worlds": worlds, "health": health, "selected": selected, "observed_at": self.clock()}

    def configure_resources(self, device, request_id, operation, data):
        if not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id):
            raise Rejected("Invalid resource-management request identifier.")
        if operation not in {"policy", "priority"}:
            raise Rejected("Unknown resource-management operation.")
        fingerprint = sha256(json.dumps([operation, data], sort_keys=True, allow_nan=False).encode()).hexdigest()
        if not self.operation.acquire(blocking=False):
            raise RequestDenied(409, "Another management operation is in progress.")
        try:
            prior = self.receipts.lookup(device, request_id)
            if prior:
                if prior[0] != fingerprint:
                    raise RequestDenied(409, "Request identifier belongs to another resource change.")
                if prior[1] is None:
                    raise RequestDenied(409, "Prior resource change is unconfirmed; refresh effective policy before retrying.")
                return json.loads(prior[1]) | {"replayed": True}
            if operation == "policy":
                if not isinstance(data, dict) or set(data) != set(self.resources.policy()):
                    raise Rejected("Supply the complete versioned resource policy.")
                result = self.resources.configure(data)
            else:
                if not isinstance(data, dict) or set(data) != {"world", "priority"}:
                    raise Rejected("Supply a registered world and a priority value or null for automatic.")
                worlds, _ = self.catalog.registered()
                if data["world"] not in {item.id for item in worlds}:
                    raise Rejected("World is not registered with this installation.")
                result = self.resources.set_priority(data["world"], data["priority"])
            self.receipts.begin(device, request_id, fingerprint)
            self.receipts.complete(device, request_id, result)
            return result
        finally:
            self.operation.release()

    def request_status(self, device, key):
        if not isinstance(key, str) or not REQUEST_ID.fullmatch(key):
            raise Rejected("Invalid operation identifier.")
        receipt = self.receipts.lookup(device, key)
        return ({"receipt": "unknown"} if receipt is None else {"receipt": "unconfirmed"} if receipt[1] is None
                else {"receipt": "completed", "result": json.loads(receipt[1])})

    def perform(self, device, action, data):
        if action not in {"start", "stop", "pause", "resume", "restart", "mail-send", "mail-read"}:
            raise Rejected("Unknown management operation.")
        if not isinstance(data, dict) or set(data) != {"world", "instance", "request_id", "data"}:
            raise Rejected("Use the current world runtime and a durable request identifier.")
        key = data["request_id"]
        if not isinstance(key, str) or not REQUEST_ID.fullmatch(key) or not isinstance(data["data"], dict):
            raise Rejected("Invalid operation envelope.")
        if not action.startswith("mail-") and data["data"]:
            raise Rejected("Lifecycle commands do not accept additional fields.")
        digest = sha256(json.dumps([action, data], sort_keys=True, allow_nan=False).encode()).hexdigest()
        if not self.operation.acquire(blocking=False):
            raise RequestDenied(409, "Another management operation is in progress.")
        try:
            prior = self.receipts.lookup(device, key)
            if prior:
                if prior[0] != digest:
                    raise RequestDenied(409, "Request identifier belongs to another command.")
                if prior[1] is None:
                    raise RequestDenied(409, "Previous operation is unconfirmed. Inspect state; do not repeat it.")
                return json.loads(prior[1]) | {"replayed": True}
            items, _ = self.catalog.registered()
            if data["world"] not in {item.id for item in items}:
                raise Rejected("Unknown registered world.")
            health = self.runtime_for(data["world"])
            if health["state"] in {"unknown", "disconnected", "starting", "stopping"}:
                raise RequestDenied(409, "Runtime health is not authoritative enough for this operation.")
            if action == "start":
                if health["state"] != "stopped" or data["instance"] is not None:
                    raise RequestDenied(409, "This world already has a runtime; Concurrent start is refused. Refresh before operating.")
                if not getattr(self.bridge, "supports_concurrency", False) and self.health()["state"] != "stopped":
                    raise RequestDenied(409, "Concurrent worlds are unavailable; stop the existing runtime first.")
            elif (health["state"] == "stopped" or health["world"] != data["world"]
                  or not data["instance"] or data["instance"] != health["instance"]):
                raise RequestDenied(409, "World is stopped or runtime changed. Refresh before operating.")
            self.receipts.begin(device, key, digest)
            # Failures after this point are unconfirmed unless the adapter proves no effect.
            # Never replay a possibly applied write following a network or process failure.
            operation = getattr(self.bridge, "perform_world", self.bridge.perform)
            result = operation(action, data["world"], data["instance"], data["data"])
            result = {"operation": action, "world": data["world"], "result": result, "completed_at": self.clock()}
            self.receipts.complete(device, key, result)
            return result
        finally:
            self.operation.release()


class ManagementHandler(HostControlHandler):
    def dispatch(self, post):
        try:
            super().dispatch(post)
        except sqlite3.Error:
            self.response(503, {"error": "Registered data is unavailable or incompatible. Inspect host diagnostics."})

    def route(self, post):
        parsed = urlsplit(self.path)
        path = parsed.path
        if parsed.scheme or parsed.netloc or parsed.fragment:
            raise RequestDenied(404, "Unknown management resource.")
        if path == PREFIX or path.startswith(PREFIX+"/"):
            path = path[len(PREFIX):] or "/"
        if self.server.closing:
            raise RequestDenied(503, "Management is shutting down.")
        if path.startswith("/local/"):
            self.local_route(path, post)
            return
        navigation = (not post and path == "/" and self.headers.get("Sec-Fetch-Mode") == "navigate"
                      and self.headers.get("Host") == urlsplit(self.server.watchtower.origin).netloc)
        if not self.authorized(post) and not navigation:
            raise RequestDenied(403, "Use the approved private HTTPS origin.")
        if not post and path in ASSETS:
            name, mime = ASSETS[path]
            self.response(200, (desktop.PROJECT / "web" / name).read_bytes(), mime)
            return
        access, service = self.server.watchtower, self.server.management
        token = self.cookie(COOKIE)
        identity = access.identify(token)
        if path == "/api/session" and not post:
            self.response(200, {"paired": bool(identity), "roles": sorted(identity[2]) if identity else [],
                                "csrf": access.csrf(token) if identity else None,
                                **({} if identity else access.pair_state(self.cookie(COOKIE+"-pending")))})
            return
        if post and path == "/api/pair":
            data = self.read_json()
            if set(data) != {"code", "label"}:
                raise Rejected("Enter a pairing code and device name.")
            pending, confirmation = access.submit(data["code"], data["label"])
            self.response(200, {"confirmation": confirmation}, cookies=[self.cookie_header(COOKIE+"-pending", pending, 300)])
            return
        if post and path == "/api/activate":
            if self.read_json():
                raise Rejected("Unexpected activation fields.")
            token, _, _ = access.activate(self.cookie(COOKIE+"-pending"))
            self.response(200, {"paired": True}, cookies=[self.cookie_header(COOKIE, token, 43200),
                                                         self.cookie_header(COOKIE+"-pending", "", 0)])
            return
        if not identity:
            raise RequestDenied(401, "Pair this phone with the management service on the host.")
        if post and not access.check_csrf(token, self.headers.get("X-Yggdrasil-CSRF", "")):
            raise RequestDenied(403, "Device session validation is missing.")
        roles, query = set(identity[2]), parse_qs(parsed.query)
        required = ("mail" if path == "/api/inbox" or path.startswith("/api/command/mail-") else
                    "lab" if path.startswith("/api/test-lab/") else
                    "control" if (path.startswith("/api/command/") or
                                  (post and (path.startswith("/api/resources/") or
                                             path == "/api/notifications/preferences"))) else "observe")
        if path.startswith("/api/requests/") and not post:
            self.response(200, service.request_status(identity[1], path.rsplit("/",1)[-1]))
            return
        privileged_read = (("control" in roles and path == "/api/resources") or
                           ("lab" in roles and path.startswith("/api/test-lab/")))
        if required not in roles and path != "/api/overview" and not privileged_read:
            raise RequestDenied(403, "This device does not have "+required+" permission.")
        if not post and path == "/api/overview":
            self.response(200, service.overview(observe="observe" in roles))
        elif not post and path == "/api/world":
            world = query.get("world", [""])[0]
            before = query.get("before", [None])[0]
            record = service.catalog.observe(world, before=int(before) if before else None)
            # The selected world in the desktop launcher is not the WATCHTOWER
            # observation target. Sample this exact registered world without
            # changing the desktop selection or conflating its runtime.
            record["runtime"] = service.runtime_for(world)
            self.response(200, record)
        elif not post and path == "/api/digest":
            world = query.get("world", [""])[0]
            period = query.get("period", ["since_visit"])[0]
            start, end = query.get("from", [None])[0], query.get("to", [None])[0]
            worlds = [item.id for item in service.catalog.registered()[0]] if world == "all" else [world]
            records = []
            for current in worlds:
                cursor = service.cursors.get("Matthew", current) if period == "since_visit" else 0
                records.append(service.catalog.digest(current, period, cursor, from_utc=start, to_utc=end))
            if len(records) == 1:
                self.response(200, records[0])
            else:
                names = sorted({name for record in records for name in record["groups"]})
                groups = {name: {"count": sum(record["groups"][name]["count"] for record in records),
                                 "event_ids": [{"world": record["world"], "id": event}
                                               for record in records for event in record["groups"][name]["event_ids"]],
                                 "more": any(record["groups"][name]["more"] for record in records)}
                          for name in names}
                self.response(200, {"world": "all", "period": period, "worlds": records,
                                    "through_events": {record["world"]: record["through_event"] for record in records},
                                    "from_utc": records[0]["from_utc"] if records else None,
                                    "through_utc": records[0]["through_utc"] if records else None,
                                    "groups": groups,
                                    "note": "Counts are recorded events; each source link retains its world identity."})
        elif post and path == "/api/review":
            data = self.read_json()
            if set(data) == {"world", "through_event"}:
                maximum = service.catalog.observe(data["world"])["latest_event"]
                cursor = service.cursors.acknowledge("Matthew", data["world"], data["through_event"], maximum)
                self.response(200, {"world": data["world"], "cursor": cursor})
            elif set(data) == {"worlds"} and isinstance(data["worlds"], dict):
                registered = {item.id for item in service.catalog.registered()[0]}
                if set(data["worlds"]) - registered:
                    raise Rejected("Review cursor includes an unregistered world.")
                result = {}
                for world, event_id in data["worlds"].items():
                    maximum = service.catalog.observe(world)["latest_event"]
                    result[world] = service.cursors.acknowledge("Matthew", world, event_id, maximum)
                self.response(200, {"cursors": result})
            else:
                raise Rejected("Choose the reviewed world and event boundary.")
        elif not post and path == "/api/inbox":
            world = query.get("world", [None])[0]
            before = query.get("before", [None])[0]
            worlds = [world] if world else [item.id for item in service.catalog.registered()[0]]
            self.response(200, {"runtime": service.health(),
                                "worlds": [service.catalog.inbox(item, int(before) if before else None) for item in worlds]})
        elif not post and path == "/api/resources":
            snapshot = service.resources.status()
            snapshot.update({"cpu_percent": psutil.cpu_percent(interval=None),
                             "runtime": service.health(),
                             "inference": (service.health().get("inference_queue") or
                                           {"state": "not exposed by the current primary runtime"})})
            self.response(200, snapshot)
        elif not post and path == "/api/notifications":
            items, _ = service.catalog.registered()
            service.notifications.ingest(service.catalog, [item.id for item in items], service.runtime_for)
            self.response(200, {"items": service.notifications.list(
                unread_only=query.get("unread", ["false"])[0] == "true"),
                "preferences": service.notifications.preferences([item.id for item in items]),
                "delivery": "Internal notification center. No Android push delivery is configured."})
        elif post and path == "/api/notifications/preferences":
            data = self.read_json()
            items, _ = service.catalog.registered()
            if data.get("world") not in {item.id for item in items}:
                raise Rejected("World is not registered with this installation.")
            self.response(200, service.notifications.configure(data))
        elif post and path == "/api/notifications/read":
            data = self.read_json()
            if not isinstance(data, dict) or set(data) != {"ids"}:
                raise Rejected("Choose notification IDs to mark as read.")
            self.response(200, service.notifications.acknowledge(data["ids"]))
        elif post and path == "/api/resources/policy":
            data = self.read_json()
            if not isinstance(data, dict) or set(data) != {"request_id", "policy"}:
                raise Rejected("Use an idempotent resource-policy request.")
            self.response(200, service.configure_resources(identity[1], data["request_id"], "policy", data["policy"]))
        elif post and path == "/api/resources/priority":
            data = self.read_json()
            if not isinstance(data, dict) or set(data) != {"request_id", "world", "priority"}:
                raise Rejected("Use an idempotent per-world priority request.")
            self.response(200, service.configure_resources(identity[1], data["request_id"], "priority",
                                                           {"world": data["world"], "priority": data["priority"]}))
        elif not post and path.startswith("/api/test-lab/"):
            section = path.removeprefix("/api/test-lab/")
            if section == "capabilities":
                self.response(200, {"fixtures": list(__import__("yggdrasil.test_lab", fromlist=["FIXTURES"]).FIXTURES),
                    "features": {"memory": True, "working": True, "procedural": True, "curiosity": True,
                                 "interests": True, "intentions": True, "learning": True,
                                 "opportunities": True, "habituation": False},
                    "device": "mock", "decision_limit_per_arm": 1000, "total_decision_limit": 2000,
                    "worlds": "Disposable fixture worlds only; no permanent world is read or mutated."})
            elif section == "configs":
                configs = [item for item in service.lab.configs() if item.get("device") == "mock"]
                self.response(200, {"configs": configs})
            elif section == "runs":
                self.response(200, {"runs": service.lab.runs()})
            elif section.startswith("status/"):
                self.response(200, service.lab.status(section.removeprefix("status/")))
            elif section == "actions":
                identifier = query.get("run", [""])[0]
                arm_text = query.get("arm", ["1"])[0]
                after_text = query.get("after", ["0"])[0]
                if not arm_text.isdecimal() or not after_text.isdecimal():
                    raise Rejected("Invalid Test Lab action cursor.")
                self.response(200, service.lab.actions(identifier, int(arm_text), int(after_text)))
            elif section == "export":
                identifier, artifact = query.get("run", [""])[0], query.get("artifact", [""])[0]
                artifact_path = service.lab.export(identifier, artifact)
                mime = ("text/csv; charset=utf-8" if artifact_path.suffix == ".csv" else
                        "text/markdown; charset=utf-8" if artifact_path.suffix == ".md" else
                        "application/x-ndjson; charset=utf-8" if artifact_path.suffix == ".jsonl" else
                        "application/json")
                self.start_response(200, mime, artifact_path.stat().st_size,
                                    filename=f"test-lab-{identifier[:8]}-{artifact_path.name}")
                with artifact_path.open("rb") as stream:
                    shutil.copyfileobj(stream, self.wfile)
            else:
                raise RequestDenied(404, "Unknown Test Lab resource.")
        elif post and path.startswith("/api/test-lab/"):
            section = path.removeprefix("/api/test-lab/")
            data = self.read_json()
            lab = service.lab
            if section == "config/save":
                config = data.get("config") if isinstance(data, dict) else None
                if not isinstance(config, dict) or config.get("device") != "mock":
                    raise RequestDenied(403, "Remote experiment configurations must use deterministic mock inference.")
                result = lab.save(data)
            elif section == "config/duplicate":
                config_id = data.get("id") if isinstance(data, dict) else None
                if lab.config_device(config_id) != "mock":
                    raise RequestDenied(403, "Only mock inference configurations can be duplicated remotely.")
                result = lab.duplicate(data)
            elif section == "config/delete":
                config_id = data.get("id") if isinstance(data, dict) else None
                if lab.config_device(config_id) != "mock":
                    raise RequestDenied(403, "Only mock inference configurations can be deleted remotely.")
                result = lab.delete_config(config_id)
            elif section == "readiness":
                config = data.get("config") if isinstance(data, dict) else None
                if not isinstance(config, dict) or config.get("device") != "mock":
                    raise RequestDenied(403, "Remote readiness is restricted to deterministic mock inference.")
                self.response(200, lab.readiness(data))
                return
            elif section == "run/start":
                config_id = data.get("config_id") if isinstance(data, dict) else None
                if lab.config_device(config_id) != "mock":
                    raise RequestDenied(403, "Remote runs require a saved mock-inference configuration.")
                try:
                    result = lab.start(data)
                except ResourceAdmissionError as exc:
                    service.notifications.emit("resource-refused:" + str(data.get("request_id", "unknown")),
                        service.watchtower.world, None, "resource_refused", "Test Lab resource admission refused",
                        str(exc))
                    raise
            elif section.startswith("run/") and section.endswith("/control"):
                run_id = section.removeprefix("run/").removesuffix("/control").strip("/")
                if not isinstance(data, dict) or set(data) != {"command"}:
                    raise Rejected("Choose pause, resume, or cancel.")
                result = lab.remote_control(run_id, data["command"])
            elif section == "run/delete":
                if not isinstance(data, dict) or set(data) != {"id"}:
                    raise Rejected("Choose one completed disposable run.")
                result = lab.delete_run(data["id"])
            else:
                raise RequestDenied(404, "Unknown Test Lab operation.")
            self.response(200, result)
        elif post and path.startswith("/api/command/"):
            self.response(200, service.perform(identity[1], path.rsplit("/",1)[-1], self.read_json()))
        else:
            raise RequestDenied(404, "Unknown management resource or method.")

    def local_route(self, path, post):
        import hmac
        server = self.server
        auth = self.headers.get("Authorization", "")
        if (self.headers.get("Host") != urlsplit(server.local_origin).netloc
                or self.headers.get("Origin") != server.local_origin or not auth.isascii()
                or not hmac.compare_digest(auth, "Bearer "+server.operator_key)):
            raise RequestDenied(403, "Use the local management operator credential.")
        access = server.watchtower
        if path == "/local/status" and not post:
            self.response(200, {"application": "YGGDRASIL WATCHTOWER Management", **access.list_devices()})
            return
        if not post:
            raise RequestDenied(405, "Use POST for operator actions.")
        data = self.read_json()
        if path == "/local/challenge" and set(data) == {"roles"}:
            result = access.challenge(data["roles"])
        elif path in {"/local/approve", "/local/revoke"} and set(data) == {"id"}:
            result = access.approve(data["id"]) if path.endswith("approve") else access.revoke(data["id"])
        elif path == "/local/shutdown" and not data:
            if not server.management.operation.acquire(blocking=False):
                raise RequestDenied(409, "An operation is still in progress.")
            server.closing = True
            result = {"stopping": True, "resident_runtime_unchanged": True}
            threading.Thread(target=server.shutdown, daemon=True).start()
        else:
            raise Rejected("Unknown local management operation.")
        self.response(200, result)


class ManagementServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, service, access, operator_key):
        self.management, self.watchtower, self.operator_key = service, access, operator_key
        self.closing = False
        super().__init__(("127.0.0.1", port), ManagementHandler)
        self.local_origin = f"http://127.0.0.1:{self.server_port}"
        self.origin = access.origin


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", nargs="?", default="serve", choices=[
        "serve", "status", "challenge", "approve", "revoke", "stop-service"])
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--root", required=True, type=Path, help="Separate private management data directory")
    parser.add_argument("--port", type=int, default=8780)
    parser.add_argument("--roles", nargs="+", choices=sorted(ROLES), default=["observe"])
    parser.add_argument("--device", help="Exact pending or enrolled device identity")
    args = parser.parse_args()
    settings = desktop.load_settings(args.config)
    if not settings.watchtower_origin:
        parser.error("An approved private HTTPS origin is required.")
    root = args.root.absolute()
    if root.resolve() != root:
        parser.error("Management root cannot be redirected.")
    if not 1 <= args.port <= 65535:
        parser.error("Choose a management port between 1 and 65535.")
    if args.action != "serve":
        keyfile = root / "operator.key"
        if keyfile.resolve() != keyfile:
            parser.error("Operator credential is redirected.")
        key = keyfile.read_text(encoding="ascii")
        if not TOKEN.fullmatch(key):
            parser.error("Invalid management operator credential.")
        action = "shutdown" if args.action == "stop-service" else args.action
        data = None if action == "status" else {"roles": args.roles} if action == "challenge" else {}
        if action in {"approve", "revoke"}:
            if not args.device:
                parser.error("Use --device with the exact host-confirmed device identity.")
            data = {"id": args.device}
        print(json.dumps(send(f"http://127.0.0.1:{args.port}", PREFIX+"/local/"+action, data, key), indent=2))
        return
    root.mkdir(parents=True, exist_ok=True)
    with closing(FileLease(root / "management.lock")):
        service = Management(settings.world, root, RuntimeBridge(settings), settings.world_id)
        identity = root / "installation.json"
        for file in (identity, root / "operator.key", root / "devices.sqlite3"):
            if file.resolve() != file:
                parser.error("Management identity or security storage is redirected.")
        if not identity.exists():
            with identity.open('x', encoding='utf-8') as handle:
                json.dump({"id": uuid.uuid4().hex, "base": str(settings.world.resolve())}, handle)
        record = json.loads(identity.read_text(encoding='utf-8'))
        if record['base'] != str(settings.world.resolve()):
            parser.error("Management authority belongs to another registered installation.")
        keyfile = root / "operator.key"
        if not keyfile.exists():
            with keyfile.open('x', encoding='ascii') as handle:
                handle.write(token_urlsafe(32))
        key = keyfile.read_text(encoding='ascii')
        if not TOKEN.fullmatch(key):
            parser.error("Invalid management operator credential.")
        access = DeviceAccess(root / "devices.sqlite3", record['id'], settings.watchtower_origin, pairing_modes=ROLES)
        with ManagementServer(args.port, service, access, key) as server:
            server.serve_forever(poll_interval=.25)


if __name__ == "__main__":
    main()
