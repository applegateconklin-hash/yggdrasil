from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import csv
import http.client
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from tests.support import MockProvider, until
from tests.test_test_lab import config as test_lab_config
from tools.local_api import local_request
from yggdrasil.knowledge import LocalArchive
from yggdrasil.server import LocalServer, WatchtowerServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.test_lab import TestLab
from yggdrasil.watchtower import COOKIE, DeviceAccess, PairingRejected


class WatchtowerTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        store = Store(Path(directory.name) / "watched.sqlite3")
        with store.transaction() as db:
            state = store.state(db)
            state["config"]["paused"] = True
            store.save(db, state)
        self.sim = Simulation(store, MockProvider(), LocalArchive())
        self.addCleanup(self.sim.stop)
        self.now = 50_000
        self.origin = "https://private-fixture.example"
        self.access = DeviceAccess(Path(directory.name) / "devices.sqlite3", store.world_id, self.origin,
                                   clock=lambda: self.now)
        self.remote = WatchtowerServer(0, self.sim, self.access)
        self.local = LocalServer(0, self.sim)
        self.start(self.remote)
        self.start(self.local)

    def start(self, server):
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": .05})
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join, 2)
        self.addCleanup(server.shutdown)

    def request(self, path, payload=None, headers=None):
        default = {"Host": "private-fixture.example", "Origin": self.origin, "Content-Type": "application/json"}
        with closing(http.client.HTTPConnection("127.0.0.1", self.remote.server_port, timeout=3)) as connection:
            connection.request("GET" if payload is None else "POST", path,
                         None if payload is None else json.dumps(payload), default | (headers or {}))
            with connection.getresponse() as response:
                body = response.read()
                if response.headers.get_content_type() == "application/json":
                    body = json.loads(body)
                return response.status, body, response.headers

    def pair(self, modes):
        code = self.access.challenge(modes)["code"]
        status, data, pending_headers = self.request("/api/pair", {"code": code, "label": "Test phone"})
        self.assertEqual(status, 200)
        pending_cookie = pending_headers.get("Set-Cookie")
        headers = {"Cookie": pending_cookie.split(";", 1)[0]}
        self.assertEqual(self.request("/api/pair", {"code": code, "label": "Replay"})[0], 400)
        self.assertEqual(self.request("/api/pair/activate", {}, headers)[0], 400)
        approval = self.access.list_devices()["pending"][0]
        self.assertEqual(data["confirmation"], approval["confirmation"])
        self.access.approve(approval["id"])
        status, issued, response_headers = self.request("/api/pair/activate", {}, headers)
        self.assertEqual(status, 200)
        credentials = response_headers.get_all("Set-Cookie")[0]
        for flag in ("Secure", "HttpOnly", "SameSite=Strict", "Path=/"):
            self.assertIn(flag, credentials)
        self.assertTrue(credentials.startswith(COOKIE + "="))
        self.assertEqual(self.request("/api/pair/activate", {}, headers)[0], 400)
        return {"Cookie": credentials.split(";", 1)[0], "X-Yggdrasil-CSRF": issued["csrf"]}, approval["id"]

    def test_lab_requires_separate_approved_grant(self):
        lab = TestLab(self.sim.store.path.parent / "test-lab", mock_enabled=True)
        self.remote.test_lab = lab
        ordinary, _ = self.pair(["observer"])
        self.assertEqual(self.request("/api/test-lab/configs", headers=ordinary)[0], 403)
        allowed, device = self.pair(["lab"])
        status, session, switched = self.request("/api/session", {"mode": "lab"}, allowed)
        self.assertEqual(status, 200)
        allowed["X-Yggdrasil-CSRF"] = session["csrf"]
        allowed["Cookie"] = switched.get("Set-Cookie").split(";", 1)[0]
        self.assertEqual(self.request("/api/test-lab/configs", headers=allowed)[0], 200)
        self.assertEqual(self.request("/api/test-lab/readiness", {"config": {"device": "gpu"}},
                                      allowed)[0], 403,
                         "GPU process diagnostics remain local to the Windows Administrator session.")
        self.assertEqual(self.request("/api/test-lab/gpu/clearance", {}, allowed)[0], 410)
        gpu_config = test_lab_config()
        gpu_config.update(device="gpu", model="qwen3.8:27b")
        status, saved, _ = self.request("/api/test-lab/config/save", {"config": gpu_config}, allowed)
        self.assertEqual(status, 200)
        self.assertEqual(self.request("/api/test-lab/run/start",
                                      {"config_id": saved["id"], "request_id": "a" * 32}, allowed)[0], 403,
                         "Remote lab grants cannot start GPU work.")
        self.access.revoke(device)
        self.assertEqual(self.request("/api/test-lab/configs", headers=allowed)[0], 401)

    def test_shared_link_opens_shell_without_cross_site_api_access(self):
        navigation = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate",
                      "Sec-Fetch-Dest": "document"}
        status, body, headers = self.request("/", headers=navigation)
        self.assertEqual(status, 200)
        self.assertIn(b"Pair WATCHTOWER", body)
        self.assertIsNone(headers.get("Set-Cookie"))
        self.assertEqual(self.request("/", headers=navigation | {"Host": "other.example"})[0], 403)
        self.assertEqual(self.request("/", headers=navigation | {"Sec-Fetch-Dest": "iframe"})[0], 403)
        self.assertEqual(self.request("/", headers=navigation | {"Sec-Fetch-Mode": "cors"})[0], 403)
        self.assertEqual(self.request("/api/client", headers=navigation)[0], 403)
        self.assertEqual(self.request("/api/state", headers=navigation)[0], 403)
        self.assertEqual(self.request("/api/pair", {}, navigation)[0], 403)

    def test_action_export_contains_all_inhabitant_events_in_both_clients(self):
        with self.sim.store.transaction() as db:
            state = self.sim.store.state(db)
            self.sim.store.event(db, state, "admin", "pause", "Other actor")
            ids = [self.sim.store.event(db, state, "inhabitant", "write",
                                        ' =HELLO("quoted")\nNext line · café' if index == 0 else str(index),
                                        document="working-note")
                   for index in range(73)]
            self.sim.store.event(db, state, "visitor", "say", "Other actor")
        path = "/api/events/export"
        self.assertEqual(self.request(path)[0], 401)
        headers, _ = self.pair(["observer", "visitor"])
        status, content, response_headers = self.request(path, headers=headers)
        self.assertEqual(status, 200)
        self.assertIn("yggdrasil-actions.csv", response_headers["Content-Disposition"])
        self.assertEqual(response_headers["Cache-Control"], "no-store")
        rows = list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"), newline="")))
        self.assertEqual([int(row["id"]) for row in rows], ids)
        self.assertTrue(all(row["origin"] == "inhabitant" and row["kind"] == "write" for row in rows))
        self.assertEqual(rows[0]["summary"], '\' =HELLO("quoted")\nNext line · café')
        self.assertEqual(json.loads(rows[0]["details"]), {"document": "working-note"})
        self.assertEqual(self.request(path, headers=headers | {"Sec-Fetch-Site": "cross-site"})[0], 403)
        _, _, visitor = self.request("/api/session", {"mode": "visitor"}, headers)
        self.assertEqual(self.request(path, headers={"Cookie": visitor["Set-Cookie"].split(";", 1)[0]})[0], 403)
        for mode, expected in (("observer", 200), ("admin", 200), ("visitor", 403)):
            token = local_request(self.local.origin, "/api/session", {"mode": mode})["token"]
            with closing(http.client.HTTPConnection("127.0.0.1", self.local.server_port, timeout=3)) as connection:
                connection.request("GET", path, headers={"Authorization": "Bearer " + token})
                with connection.getresponse() as response:
                    self.assertEqual(response.status, expected)
                    if expected == 200:
                        self.assertEqual(response.read(), content)

    def test_role_boundaries_and_revocation(self):
        self.assertEqual(self.request("/api/state")[0], 401)
        self.assertEqual(self.request("/api/archive/writings")[0], 401)
        self.assertEqual(self.request("/api/ready")[0], 404)
        self.assertEqual(self.request("/api/world", headers={"Host": "other.example"})[0], 403)
        self.assertEqual(self.request("/api/session", {"mode": "admin"})[0], 401)
        self.assertFalse(local_request(self.local.origin, "/api/watchtower-admin")["enabled"])
        headers, device = self.pair(["visitor"])
        client = self.request("/api/client", headers=headers)[1]
        self.assertEqual(client["modes"], ["observer", "visitor"])
        self.assertFalse(client["archive"])
        self.assertEqual(self.request("/api/archive/writings", headers=headers)[0], 403)
        self.assertNotIn("config", self.request("/api/state", headers=headers)[1])
        self.assertEqual(self.request("/api/session", {"mode": "admin"}, headers)[0], 400)
        self.assertEqual(self.request("/api/session", {"mode": "visitor"},
                                      {"Cookie": headers["Cookie"]})[0], 403)
        self.assertEqual(self.request("/api/session", {"mode": "visitor"},
                                      headers | {"Origin": "https://other.example"})[0], 403)
        status, result, out = self.request("/api/session", {"mode": "visitor"}, headers)
        self.assertEqual(status, 200)
        self.assertEqual(self.request("/api/state", headers=headers)[0], 401)
        visitor = {"Cookie": out["Set-Cookie"].split(";", 1)[0], "X-Yggdrasil-CSRF": result["csrf"]}
        self.assertEqual(self.request("/api/visitor/enter", {}, visitor)[0], 200)
        self.assertEqual(self.request("/api/admin/shutdown", {}, visitor)[0], 403)
        self.assertEqual(self.request("/api/mail", headers=visitor)[0], 403)
        with closing(self.access.connect()) as db:
            tokens = [row[0] for row in db.execute("SELECT digest FROM sessions")]
        self.assertTrue(all(len(token) == 64 and token not in visitor["Cookie"] for token in tokens))
        self.access.revoke(device)
        self.assertEqual(self.request("/api/state", headers=visitor)[0], 401)

    def test_diagnostics_export_is_owner_only(self):
        endpoint = "/api/decision-diagnostics"
        self.assertEqual(self.request(endpoint)[0], 401)
        visitor, _ = self.pair(["visitor"])
        self.assertEqual(self.request(endpoint + "/export", headers=visitor)[0], 403)
        owner, _ = self.pair(["observer"])
        self.assertEqual(self.request("/api/admin/decision-diagnostics", {"enabled": True}, owner)[0], 403)
        self.assertFalse(self.request(endpoint, headers=owner)[1]["enabled"])
        local_request(self.local.origin, "/api/admin/decision-diagnostics", {"enabled": True})
        self.sim.provider.outputs.append({"choice": "awaken", "title": "Alder", "body": "An independent fixture."})
        local_request(self.local.origin, "/api/admin/step", {})
        until(lambda: self.sim.diagnostics.records() or None)
        status, exported, headers = self.request(endpoint + "/export", headers=owner)
        self.assertEqual(status, 200)
        self.assertIn("yggdrasil-decision-diagnostics.jsonl", headers["Content-Disposition"])
        self.assertEqual(json.loads(exported)["outcome"], "committed")
        self.assertNotIn(b"An independent fixture.", exported)

    def test_foundry_grant_only_and_simultaneous_delivery_retry(self):
        payload = {"world": self.sim.store.world_id, "material": "wood", "quantity": 100,
                   "request_id": "delivery-both-clients", "note": ""}
        observer, _ = self.pair(["observer"])
        self.assertEqual(self.request("/api/foundry", headers=observer)[0], 403)
        self.assertEqual(self.request("/api/foundry/give", payload, observer)[0], 403)
        headers, device = self.pair(["foundry"])
        self.assertEqual(self.request("/api/foundry", headers=headers)[0], 403)
        status, data, cookie = self.request("/api/session", {"mode": "foundry"}, headers)
        self.assertEqual(status, 200)
        mobile = {"Cookie": cookie["Set-Cookie"].split(";", 1)[0], "X-Yggdrasil-CSRF": data["csrf"]}
        self.assertEqual(self.request("/api/foundry/give", payload, {"Cookie": mobile["Cookie"]})[0], 403)
        self.assertEqual(self.request("/api/foundry/give", payload, mobile | {"Origin": "https://example.org"})[0], 403)
        self.assertEqual(self.request("/api/foundry/give", payload | {"world": "different"}, mobile)[0], 400)
        self.assertEqual(self.request("/api/admin/world-manager/fresh", {}, mobile)[0], 403)
        self.assertEqual(self.request("/api/admin/shutdown", {}, mobile)[0], 403)
        self.assertEqual(self.request("/api/mail/send", {}, mobile)[0], 403)
        with ThreadPoolExecutor(max_workers=2) as executor:
            a = executor.submit(local_request, self.local.origin, "/api/foundry/give", payload)
            b = executor.submit(self.request, "/api/foundry/give", payload, mobile)
            desktop, (status, phone, _) = a.result(), b.result()
        self.assertEqual(status, 200)
        self.assertEqual(desktop["receipt"]["id"], phone["receipt"]["id"])
        self.assertNotEqual(desktop["receipt"]["duplicate"], phone["receipt"]["duplicate"])
        self.assertEqual(next(item["quantity"] for item in phone["stock"] if item["material"] == "wood"), 100)
        self.assertEqual(len(phone["deliveries"]), 1)
        self.access.revoke(device)
        self.assertEqual(self.request("/api/foundry", headers=mobile)[0], 401)

    def test_expiry_and_distinct_grants(self):
        code = self.access.challenge(["observer"])["code"]
        self.now += 301
        with self.assertRaises(PairingRejected):
            self.access.submit(code, "Expired fixture")
        observer, _ = self.pair(["observer"])
        self.assertEqual(self.request("/api/archive/memories", headers=observer)[0], 200)
        self.assertEqual(self.request("/api/mail/send", {"body": "No access."}, observer)[0], 403)
        self.now += 1801
        self.assertEqual(self.request("/api/state", headers=observer)[0], 401)
        box, _ = self.pair(["mail"])
        status, result, issued = self.request("/api/session", {"mode": "mail"}, box)
        self.assertEqual(status, 200)
        mail_client = {"Cookie": issued["Set-Cookie"].split(";", 1)[0], "X-Yggdrasil-CSRF": result["csrf"]}
        self.assertEqual(self.request("/api/mail", headers=mail_client)[0], 200)
        self.access.invalidate()
        self.assertEqual(self.request("/api/mail", headers=mail_client)[0], 401)
