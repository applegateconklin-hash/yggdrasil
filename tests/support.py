import collections
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time
from tools.local_api import local_request


class StalledChatHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def reply(self, payload):
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/api/tags":
            return self.send_error(404)
        self.reply({"models": [{"name": "test:local"}]})

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/show":
            self.reply({"model_info": {"fixture": True}, "modelfile": "FROM C:/fixture/blobs/sha256-" + "a" * 64})
            return
        if self.path != "/api/chat":
            return self.send_error(404)
        self.server.chat_options.append({key: data.get(key) for key in ("stream", "keep_alive")})
        self.close_connection = True
        self.send_response(200)
        self.send_header("Connection", "close")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", "200")
        self.end_headers()
        self.wfile.write(b"{")
        self.wfile.flush()
        self.server.body_started.set()
        self.connection.settimeout(.1)
        while not self.server.release.is_set():
            try:
                if not self.connection.recv(1):
                    self.server.peer_closed.set()
                    break
            except TimeoutError:
                continue
            except (ConnectionResetError, ConnectionAbortedError):
                self.server.peer_closed.set()
                break


@contextmanager
def stalled_ollama():
    """Offer an Ollama-shaped loopback response whose advertised body never arrives."""
    with ThreadingHTTPServer(("127.0.0.1", 0), StalledChatHandler) as server:
        server.release = threading.Event()
        server.body_started = threading.Event()
        server.peer_closed = threading.Event()
        server.chat_options = []
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .05})
        worker.start()
        try:
            yield server
        finally:
            server.release.set()
            server.shutdown()
            worker.join(3)


class MockProvider:
    def __init__(self, outputs=()):
        self.outputs = collections.deque(outputs)
        self.calls = []
        self.ids = []

    def complete(self, system, observation, schema, config):
        self.calls.append(json.loads(observation))
        self.ids.append(config["model"])
        result = self.outputs.popleft() if self.outputs else {"choice": "idle"}
        if isinstance(result, Exception):
            raise result
        if callable(result):
            return result(system, observation, schema, config)
        return result, {"eval_count": 1}

    def status(self):
        return {"reachable": True, "models": ["mock:primary", "mock:secondary"]}

    def cancel(self):
        pass


def until(predicate, timeout=5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        result = predicate()
        if result is not None and result is not False:
            return result
        time.sleep(0.025)
    raise AssertionError("Condition did not become true.")


def local_json(origin, path, payload=None, headers=None):
    return local_request(origin, path, payload, headers)
