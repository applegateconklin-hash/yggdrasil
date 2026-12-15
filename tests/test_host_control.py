from contextlib import closing
import json
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from yggdrasil import desktop
from yggdrasil.host_control import CONTROL_COOKIE, GRANT, PREFIX, HostControlServer, Lifecycle
from yggdrasil.watchtower import DeviceAccess


WORLD = "1" * 32
NEW_WORLD = "2" * 32
ORIGIN = "https://controls.example:8443"
KEY = "a" * 43


class HostLifecycleTests(unittest.TestCase):
    def test_stop_and_start_use_validated_local_capabilities(self):
        lifecycle = Lifecycle(desktop.Settings())
        with (patch.object(lifecycle, "state", side_effect=[{"world": WORLD, "status": status}
                                                          for status in ("running", "stopped", "stopped", "running")]),
              patch.object(lifecycle, "stop_world") as stop,
              patch.object(lifecycle, "start_world") as start):
            self.assertEqual(lifecycle.perform("stop", {"world": WORLD})["status"], "stopped")
            self.assertEqual(lifecycle.perform("start", {"world": WORLD})["status"], "running")
            start.assert_called_once_with(WORLD)
            stop.assert_called_once_with(WORLD)

    def test_fresh_awakening_routes_through_world_manager_with_stale_guard(self):
        lifecycle = Lifecycle(desktop.Settings())
        with (patch.object(lifecycle, "state", side_effect=[{"world": WORLD, "status": "running"},
                                                           {"world": NEW_WORLD, "status": "running"}]),
              patch.object(lifecycle, "owner_api", side_effect=[{"current": WORLD, "revision": "stamp"}, {}]) as api):
            result = lifecycle.perform("fresh", {"world": WORLD, "name": "Separate", "confirm": True})
            self.assertEqual(result["world"], NEW_WORLD)
            api.assert_called_with("/api/admin/world-manager/fresh",
                                   {"world": WORLD, "revision": "stamp", "name": "Separate",
                                    "confirm": True, "terrain": "new"})
        with (patch.object(lifecycle, "state", return_value={"world": NEW_WORLD, "status": "running"}),
              patch.object(lifecycle, "owner_api") as api):
            with self.assertRaisesRegex(Exception, "selected world changed"):
                lifecycle.perform("fresh", {"world": WORLD, "name": "Duplicate", "confirm": True})
            api.assert_not_called()


class HostDeviceTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        access = DeviceAccess(Path(directory.name) / "fixture.sqlite3", WORLD, ORIGIN, pairing_modes={GRANT})
        settings = desktop.Settings(watchtower_origin=ORIGIN, watchtower_control_port=0)
        self.lifecycle = Lifecycle(settings)
        self.state = {"world": WORLD, "status": "running"}
        self.lifecycle.state = lambda: self.state.copy()
        self.commands = []

        def perform(action, data):
            self.commands.append((action, data))
            self.state["status"] = "stopped" if action == "stop" else "running"
            return self.state.copy()

        self.lifecycle.perform = perform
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
        self.assertEqual(self.request("/api/stop", {"world": WORLD})[0], 403)
        phone, device = self.pair()
        self.assertEqual(self.request("/api/stop", {"world": WORLD}, {"Cookie": phone["Cookie"]})[0], 403)
        self.assertEqual(self.request("/api/stop", {"world": WORLD}, phone | {"Origin": "https://other.example"})[0], 403)
        self.assertEqual(self.request("/api/stop", {"world": WORLD}, phone)[1]["status"], "stopped")
        self.assertEqual(self.request("/api/state", headers=phone)[1]["status"], "stopped")
        self.assertEqual(self.request("/api/start", {"world": WORLD}, phone)[1]["status"], "running")
        self.assertEqual(self.commands, [("stop", {"world": WORLD}), ("start", {"world": WORLD})])
        self.request("/local/revoke", {"id": device}, {"Authorization": f"Bearer {KEY}"}, local=True)
        self.assertEqual(self.request("/api/stop", {"world": WORLD}, phone)[0], 403)
