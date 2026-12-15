import json
import socket
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from tests.support import MockProvider, local_json
from yggdrasil.desktop import Settings, StartupError, check_model, existing_backend, load_settings, probe
from yggdrasil.knowledge import LocalArchive
from yggdrasil.server import LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


class UnrelatedHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"application":"unrelated","ready":true}')

    def log_message(self, *_):
        pass


class DesktopTests(unittest.TestCase):
    def run_server(self, server):
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        return server.server_port

    def test_settings_are_project_relative_and_reject_conflicts(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "desktop.json"
            path.write_text(json.dumps({"world": "data/alternative.sqlite3", "ollama_port": 15000}), encoding="utf-8")
            settings = load_settings(path)
            self.assertEqual(settings.world.parent.name, "data")
            self.assertTrue(settings.world.is_absolute())
            self.assertFalse(settings.start_ollama)
            path.write_text('{"port":11434}', encoding="utf-8")
            with self.assertRaisesRegex(StartupError, "must be different"):
                load_settings(path)

    def test_malformed_configuration_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "desktop.json"
            path.write_text("{broken", encoding="utf-8")
            with self.assertRaisesRegex(StartupError, "Could not read the desktop configuration"):
                load_settings(path)

    def test_unrelated_server_is_a_port_conflict(self):
        port = self.run_server(ThreadingHTTPServer(("127.0.0.1", 0), UnrelatedHandler))
        with self.assertRaisesRegex(StartupError, "occupied by another program"):
            existing_backend(Settings(port=port))

    def test_unused_loopback_port_is_available_for_launch(self):
        with socket.socket() as unused:
            unused.bind(("127.0.0.1", 0))
            self.assertIsNone(probe(Settings(port=unused.getsockname()[1])))
        with patch("yggdrasil.desktop.http.client.HTTPConnection.connect", side_effect=TimeoutError):
            self.assertIsNone(probe(Settings()))

    def test_readiness_treats_a_peer_disconnect_during_shutdown_as_transient(self):
        with (patch("yggdrasil.desktop.http.client.HTTPConnection.connect"),
              patch("yggdrasil.desktop.http.client.HTTPConnection.request"),
              patch("yggdrasil.desktop.http.client.HTTPConnection.getresponse", side_effect=ConnectionResetError)):
            self.assertEqual(probe(Settings()), {"ready": False, "starting": True})

    def test_readiness_matches_database_and_reports_shutdown(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        world = Path(temp.name) / "desktop.sqlite3"
        store = Store(world)
        with store.transaction() as db:
            state = store.state(db)
            state["config"]["paused"] = True
            store.save(db, state)
        sim = Simulation(store, MockProvider(), LocalArchive())
        self.addCleanup(sim.stop)
        server = LocalServer(0, sim)
        port = self.run_server(server)
        ready = existing_backend(Settings(port=port, world=world))
        self.assertTrue(ready["ready"])
        self.assertEqual(ready["model"], "qwen3.8:27b")
        with self.assertRaisesRegex(StartupError, "another YGGDRASIL world"):
            probe(Settings(port=port, world=world.with_name("other.sqlite3")))
        with self.assertRaisesRegex(StartupError, "another YGGDRASIL world or Ollama endpoint"):
            probe(Settings(port=port, world=world, ollama_port=14000))
        with self.assertRaises(HTTPError) as response:
            local_json(server.origin, "/api/ready", headers={"Host": "other.example"})
        self.assertEqual(response.exception.code, 403)
        server.closing = True
        stopping = probe(Settings(port=port, world=world))
        self.assertFalse(stopping["ready"])
        self.assertTrue(stopping["stopping"])

    def test_model_preflight_requires_local_manifest(self):
        provider = MockProvider()
        with (patch.object(provider, "status", return_value=provider.status()),
              patch.object(provider, "request", create=True) as request):
            request.return_value = {"modelfile": "FROM remote:model", "model_info": {}}
            self.assertEqual(check_model(provider, "mock:primary")[0], "Configured model unavailable")
            request.return_value = {"modelfile": "FROM C:/ollama/blobs/sha256-" + "a" * 64,
                                    "model_info": {"architecture": "local"}}
            self.assertIsNone(check_model(provider, "mock:primary"))
            before = request.call_count
            self.assertEqual(check_model(provider, "missing:local")[0], "Configured model unavailable")
            self.assertEqual(request.call_count, before)

    @patch("yggdrasil.desktop.installed_chrome", return_value=None)
    def test_missing_chrome_explains_browser_fallback(self, _):
        from yggdrasil.desktop import launch

        with self.assertRaisesRegex(StartupError, "Google Chrome was not found"):
            launch(Settings())


if __name__ == "__main__":
    unittest.main()
