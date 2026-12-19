from contextlib import closing
import json
from http.client import HTTPConnection
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import patch
from uuid import uuid4

from tests.support import until
from yggdrasil import desktop
from yggdrasil.host_control import CONTROL_COOKIE, GRANT, PREFIX, HostControlServer, Lifecycle, ReceiptBook
from yggdrasil.server import RequestDenied
from yggdrasil.watchtower import COOKIE, DeviceAccess


WORLD = "1" * 32
NEW_WORLD = "2" * 32
ORIGIN = "https://controls.example:8443"
KEY = "a" * 43


def payload(instance, world=WORLD, **fields):
    return {"world": world, "instance": instance, "request_id": str(uuid4()), **fields}


class HostLifecycleTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.receipts = ReceiptBook(Path(directory.name) / "receipts.sqlite3")
        self.lifecycle = Lifecycle(desktop.Settings(), self.receipts)

    def test_stop_and_start_use_validated_local_capabilities(self):
        lifecycle = self.lifecycle
        with (patch.object(lifecycle, "state", side_effect=[{"world": WORLD, "status": status, "instance": instance}
                                                          for status, instance in (("running", "g1"), ("stopped", None),
                                                                                   ("stopped", None), ("running", "g2"))]),
              patch.object(lifecycle, "stop_world") as stop,
              patch.object(lifecycle, "start_world") as start):
            self.assertEqual(lifecycle.perform("stop", payload("g1"), "phone")["status"], "stopped")
            self.assertEqual(lifecycle.perform("start", payload(None), "phone")["status"], "running")
            start.assert_called_once_with(WORLD)
            stop.assert_called_once_with(WORLD, "g1")

    def test_fresh_awakening_routes_through_world_manager_with_stale_guard(self):
        lifecycle = self.lifecycle
        request = payload("stamp", name="Separate", confirm=True)
        with (patch.object(lifecycle, "state", side_effect=[{"world": WORLD, "status": "running", "instance": "stamp"},
                                                           {"world": NEW_WORLD, "status": "running", "instance": "g2"}]),
              patch.object(lifecycle, "owner_api", return_value={}) as api):
            result = lifecycle.perform("fresh", request, "phone")
            self.assertEqual(result["world"], NEW_WORLD)
            api.assert_called_with("/api/admin/world-manager/fresh",
                                   {"world": WORLD, "revision": "stamp", "name": "Separate",
                                    "confirm": True, "terrain": "new"})
        reopened = Lifecycle(desktop.Settings(), ReceiptBook(self.receipts.path))
        self.assertTrue(reopened.perform("fresh", request, "phone")["replayed"])
        with self.assertRaisesRegex(RequestDenied, "already belongs"):
            reopened.perform("fresh", request | {"name": "Another"}, "phone")
        self.assertEqual(reopened.request_status("other-device", request["request_id"]), {"receipt": "unknown"})
        with (patch.object(lifecycle, "state", return_value={"world": WORLD, "status": "running", "instance": "g2"}),
              patch.object(lifecycle, "owner_api") as api):
            with self.assertRaisesRegex(RequestDenied, "selected world changed"):
                lifecycle.perform("stop", payload("stamp"), "phone")
            api.assert_not_called()

    def test_uncertain_operation_is_not_replayed_after_helper_restart(self):
        request = payload("g1", name="Separate", confirm=True)
        with (patch.object(self.lifecycle, "state", return_value={"world": WORLD, "status": "running", "instance": "g1"}),
              patch.object(self.lifecycle, "fresh_world", side_effect=ConnectionResetError)):
            with self.assertRaises(ConnectionResetError):
                self.lifecycle.perform("fresh", request, "phone")
        reopened = Lifecycle(desktop.Settings(), ReceiptBook(self.receipts.path))
        self.assertEqual(reopened.request_status("phone", request["request_id"]), {"receipt": "unconfirmed"})
        with self.assertRaisesRegex(RequestDenied, "unconfirmed"):
            reopened.perform("fresh", request, "phone")


class HostDeviceTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        access = DeviceAccess(Path(directory.name) / "fixture.sqlite3", WORLD, ORIGIN, pairing_modes={GRANT})
        settings = desktop.Settings(watchtower_origin=ORIGIN, watchtower_control_port=0)
        self.lifecycle = Lifecycle(settings, ReceiptBook(Path(directory.name) / "receipts.sqlite3"))
        self.state = {"world": WORLD, "status": "running", "instance": "g1"}
        self.lifecycle.state = lambda: self.state.copy()
        self.commands = []

        def stop(world, instance):
            self.commands.append(("stop", world))
            self.state.update(status="stopped", instance=None)

        def start(world):
            self.commands.append(("start", world))
            self.state.update(status="running", instance="g2")

        self.lifecycle.stop_world = stop
        self.lifecycle.start_world = start
        self.server = HostControlServer(settings, self.lifecycle, access, KEY)
        self.lifecycle.settings = desktop.Settings(watchtower_origin=ORIGIN, watchtower_control_port=self.server.server_port)
        worker = Thread(target=self.server.serve_forever, kwargs={"poll_interval": .05})
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(worker.join, 3)
        self.addCleanup(self.server.shutdown)

    def request(self, path, body=None, headers=None, *, local=False):
        host = f"127.0.0.1:{self.server.server_port}" if local else "controls.example:8443"
        origin = "http://" + host if local else ORIGIN
        fields = {"Host": host, "Origin": origin, "Content-Type": "application/json"} | (headers or {})
        with closing(HTTPConnection("127.0.0.1", self.server.server_port, timeout=4)) as connection:
            connection.request("GET" if body is None else "POST", PREFIX + path,
                               json.dumps(body) if body is not None else None, fields)
            with connection.getresponse() as response:
                raw = response.read()
                return response.status, json.loads(raw) if response.headers.get_content_type() == "application/json" else raw, response.headers

    def pair(self):
        operator = {"Authorization": f"Bearer {KEY}"}
        self.assertEqual(self.request("/local/challenge", {}, operator)[0], 403)
        self.assertEqual(self.request("/local/challenge", {}, local=True)[0], 403)
        code = self.request("/local/challenge", {}, operator, local=True)[1]["code"]
        status, paired, response = self.request("/api/pair", {"code": code, "label": "Fixture phone"})
        self.assertEqual(status, 200)
        waiting = {"Cookie": response["Set-Cookie"].split(";", 1)[0]}
        self.assertEqual(self.request("/api/activate", {}, waiting)[0], 400)
        pending = self.request("/local/status", headers=operator, local=True)[1]["pending"][0]
        self.assertEqual((pending["confirmation"], pending["modes"]), (paired["confirmation"], [GRANT]))
        self.assertEqual(self.request("/local/approve", {"id": pending["id"]}, operator, local=True)[0], 200)
        status, _, response = self.request("/api/activate", {}, waiting)
        self.assertEqual(status, 200)
        cookie = response.get_all("Set-Cookie")[0]
        self.assertTrue(cookie.startswith(CONTROL_COOKIE + "="))
        self.assertIn("Secure", cookie)
        signed = {"Cookie": cookie.split(";", 1)[0]}
        signed["X-Yggdrasil-CSRF"] = self.request("/api/state", headers=signed)[1]["csrf"]
        return signed, pending["id"]

    def test_only_a_paired_control_grant_can_stop_and_start(self):
        self.assertEqual(self.request("/")[0], 200)
        self.assertEqual(self.request("/api/state")[1], {"paired": False, "pending": False})
        self.assertEqual(self.request("/api/stop", payload("g1"))[0], 403)
        ordinary = DeviceAccess(self.directory / "regular-watchtower.sqlite3", WORLD, ORIGIN)
        code = ordinary.challenge(["observer", "visitor"])["code"]
        pending, _ = ordinary.submit(code, "Normally paired phone")
        ordinary.approve(ordinary.list_devices()["pending"][0]["id"])
        regular_token, _, _ = ordinary.activate(pending)
        self.assertEqual(self.request("/api/stop", payload("g1"), {
            "Cookie": f"{COOKIE}={regular_token}", "X-Yggdrasil-CSRF": ordinary.csrf(regular_token)
        })[0], 403)
        phone, device = self.pair()
        stop = payload("g1")
        self.assertEqual(self.request("/api/stop", stop, {"Cookie": phone["Cookie"]})[0], 403)
        self.assertEqual(self.request("/api/stop", stop, phone | {"Origin": "https://other.example"})[0], 403)
        self.assertEqual(self.request("/api/stop", stop, phone)[1]["status"], "stopped")
        self.assertEqual(self.request("/api/state", headers=phone)[1]["status"], "stopped")
        self.assertEqual(self.request("/api/start", payload(None), phone)[1]["status"], "running")
        self.assertTrue(self.request("/api/stop", stop, phone)[1]["replayed"])
        self.assertEqual(self.request("/api/state", headers=phone)[1]["status"], "running")
        self.assertEqual(self.commands, [("stop", WORLD), ("start", WORLD)])
        self.request("/local/revoke", {"id": device}, {"Authorization": f"Bearer {KEY}"}, local=True)
        self.assertEqual(self.request("/api/stop", payload("g2"), phone)[0], 403)

    def test_disconnected_phone_and_simultaneous_requests(self):
        phone, _ = self.pair()
        second, _ = self.pair()
        operation_started, release = Event(), Event()
        self.addCleanup(release.set)
        original_stop = self.lifecycle.stop_world

        def slow_stop(world, instance):
            operation_started.set()
            if not release.wait(4):
                raise RuntimeError("Test did not release its pending request.")
            original_stop(world, instance)

        self.lifecycle.stop_world = slow_stop
        operation = payload("g1")
        lookup = "/api/requests/" + operation["request_id"]
        with closing(HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)) as connection:
            connection.request("POST", PREFIX + "/api/stop", json.dumps(operation),
                               phone | {"Host": "controls.example:8443", "Origin": ORIGIN,
                                        "Content-Type": "application/json"})
            self.assertTrue(operation_started.wait(3))
            connection.sock.shutdown(socket.SHUT_RDWR)
        self.assertEqual(self.request("/api/stop", operation, phone)[0], 409)
        self.assertEqual(self.request("/api/fresh", payload("g1", name="Separate", confirm=True), second)[0], 409)
        self.assertEqual(self.request(lookup, headers=second)[1], {"receipt": "unknown"})
        self.assertEqual(self.request(lookup, headers=phone)[1], {"receipt": "unconfirmed"})
        release.set()
        until(lambda: self.request(lookup, headers=phone)[1]["receipt"] == "completed")
        self.assertEqual(self.request("/api/state", headers=phone)[1]["status"], "stopped")
        self.assertTrue(self.request("/api/stop", operation, phone)[1]["replayed"])
        self.assertEqual(self.commands, [("stop", WORLD)])
