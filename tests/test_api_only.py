import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import ExitStack, closing
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from tests.support import until
from tools.local_api import local_request
from tools.release_switch_qualify import ModelFixture, port
from yggdrasil.store import Store


class DecisionFixture(ModelFixture):
    def do_POST(self):
        if self.path != "/api/chat":
            return super().do_POST()
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        choices = json.loads(request["messages"][-1]["content"])["choices"]
        action = ({"choice": "awaken", "title": "Rowan", "body": "A resident in an API fixture."}
                  if "awaken" in choices else
                  {"choice": "reflect", "title": "First entry", "body": "I observed my home."})
        self.reply({"done": True, "message": {"content": json.dumps(action)}})


class ApiOnlyTests(unittest.TestCase):
    def test_autonomous_actions_and_api_work_without_browser_assets(self):
        with ExitStack() as scope:
            root = Path(scope.enter_context(tempfile.TemporaryDirectory(prefix="yggdrasil-api-only-")))
            shutil.copytree(Path(__file__).resolve().parents[1] / "yggdrasil", root / "yggdrasil",
                            ignore=shutil.ignore_patterns("__pycache__"))
            self.assertFalse((root / "web").exists())
            world = root / "fixture.sqlite3"
            with closing(Store(world)) as store, store.transaction() as db:
                state = store.state(db)
                state["config"].update(interval=2, retries=0, paused=False)
                store.save(db, state)

            model = scope.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), DecisionFixture))
            worker = threading.Thread(target=model.serve_forever, daemon=True)
            worker.start()
            scope.callback(model.shutdown)
            with ThreadingHTTPServer(("127.0.0.1", 0), DecisionFixture) as reserved:
                app_port, private_port = port(), reserved.server_port
            origin = f"http://127.0.0.1:{app_port}"
            private = f"http://127.0.0.1:{private_port}"
            output = scope.enter_context((root / "backend.log").open("wb"))
            process = subprocess.Popen(
                [sys.executable, "-m", "yggdrasil", "--api-only", "--data", str(world),
                 "--require-existing", "--port", str(app_port), "--ollama-port", str(model.server_port),
                 "--watchtower-origin", "https://fixture.example", "--watchtower-port", str(private_port)],
                cwd=root, env=os.environ | {"PYTHONPATH": str(root), "LOCALAPPDATA": str(root / "appdata")},
                stdout=output, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )

            def cleanup():
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=8)

            scope.callback(cleanup)

            def journal_exists():
                if process.poll() is not None:
                    self.fail((root / "backend.log").read_text(encoding="utf8", errors="replace"))
                with closing(sqlite3.connect(world)) as db:
                    return bool(db.execute("SELECT 1 FROM artifacts WHERE title = 'First entry'").fetchone())

            # The first autonomous actions occur before any browser or API request.
            until(journal_exists, timeout=15)
            self.assertTrue(local_request(origin, "/api/ready")["ready"])
            state = local_request(origin, "/api/state", mode="observer")
            self.assertEqual(state["identity"]["name"], "Rowan")
            for base, headers in ((origin, {}), (private, {"Host": "fixture.example"})):
                with self.assertRaises(HTTPError) as unavailable:
                    urlopen(Request(base + "/", headers=headers), timeout=2)
                self.assertEqual(unavailable.exception.code, 404)
            with urlopen(Request(private + "/api/client", headers={"Host": "fixture.example"}), timeout=2) as reply:
                self.assertFalse(json.load(reply)["paired"])
            with self.assertRaises(HTTPError) as unauthorized:
                urlopen(Request(private + "/api/state", headers={"Host": "fixture.example"}), timeout=2)
            self.assertEqual(unauthorized.exception.code, 401)
            local_request(origin, "/api/admin/shutdown", {}, mode="admin")
            self.assertEqual(process.wait(timeout=10), 0)
