from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from io import BytesIO
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.support import StalledChatHandler, stalled_ollama
from yggdrasil.inference import InferenceError, Ollama


class InferenceShutdownTests(unittest.TestCase):
    def test_mock_peer_records_windows_connection_abort_as_closed(self):
        class AbortedPeer:
            def settimeout(self, _seconds):
                pass

            def recv(self, _size):
                raise ConnectionAbortedError(10053, "peer aborted")

        handler = StalledChatHandler.__new__(StalledChatHandler)
        handler.path = "/api/chat"
        handler.headers = {"Content-Length": "2"}
        handler.rfile = BytesIO(b"{}")
        handler.wfile = BytesIO()
        handler.connection = AbortedPeer()
        handler.server = SimpleNamespace(chat_options=[], body_started=Event(),
                                         peer_closed=Event(), release=Event())
        handler.send_response = lambda *_args: None
        handler.send_header = lambda *_args: None
        handler.end_headers = lambda: None
        handler.do_POST()
        self.assertTrue(handler.server.body_started.is_set())
        self.assertTrue(handler.server.peer_closed.is_set())

        class OtherSocketError(AbortedPeer):
            def recv(self, _size):
                raise OSError(12345, "unrelated failure")

        handler.connection = OtherSocketError()
        handler.rfile = BytesIO(b"{}")
        handler.wfile = BytesIO()
        handler.server.peer_closed.clear()
        with self.assertRaises(OSError):
            handler.do_POST()
        self.assertFalse(handler.server.peer_closed.is_set())

        class TimeoutThenRelease(AbortedPeer):
            def recv(self, _size):
                handler.server.release.set()
                raise TimeoutError("no peer signal")

        handler.connection = TimeoutThenRelease()
        handler.rfile = BytesIO(b"{}")
        handler.wfile = BytesIO()
        handler.server.release.clear()
        handler.do_POST()
        self.assertFalse(handler.server.peer_closed.is_set())

        handler.connection = AbortedPeer()
        handler.rfile = BytesIO(b"{}")
        handler.wfile = BytesIO()
        handler.do_POST()
        self.assertFalse(handler.server.peer_closed.is_set())

    def test_cancels_partial_body_when_http_response_owns_socket(self):
        headers_read = Event()
        original = HTTPConnection.getresponse

        def observe(connection):
            response = original(connection)
            headers_read.set()
            return response

        with stalled_ollama() as endpoint, ThreadPoolExecutor() as jobs:
            provider = Ollama(endpoint.server_port)
            with patch.object(HTTPConnection, "getresponse", observe):
                request = jobs.submit(provider.request, "/api/chat", {}, 15, True)
                try:
                    self.assertTrue(headers_read.wait(3))
                    provider.cancel()
                    with self.assertRaises(InferenceError):
                        request.result(timeout=2)
                    self.assertTrue(endpoint.peer_closed.wait(2))
                finally:
                    endpoint.release.set()

    def test_cancel_during_connect_prevents_sending_chat(self):
        connected, release = Event(), Event()
        original = HTTPConnection.connect

        def wait_to_return(connection):
            original(connection)
            connected.set()
            release.wait(5)

        with stalled_ollama() as endpoint, ThreadPoolExecutor() as jobs:
            provider = Ollama(endpoint.server_port)
            with patch.object(HTTPConnection, "connect", wait_to_return):
                request = jobs.submit(provider.request, "/api/chat", {}, 15, True)
                try:
                    self.assertTrue(connected.wait(3))
                    provider.cancel()
                    release.set()
                    with self.assertRaises(InferenceError):
                        request.result(timeout=2)
                    self.assertEqual(endpoint.chat_options, [])
                finally:
                    release.set()
                    endpoint.release.set()

    def test_cpu_budget_is_optional_and_never_offloads_model_layers(self):
        model = "test:local"
        metadata = {"model_info": {"fixture": True}, "modelfile": "FROM C:/fixture/blobs/sha256-" + "a" * 64}
        replies = [{"models": [{"name": model}]}, metadata, {"done": True, "message": {"content": '{"choice":"idle"}'}}]
        config = {"model": model, "context": 4096, "tokens": 640, "timeout": 120}
        for threads in (None, 4):
            with self.subTest(threads=threads):
                provider = Ollama(cpu_threads=threads)
                with patch.object(provider, "request", side_effect=replies) as request:
                    action, _ = provider.complete("system", "observation", {}, config)
                self.assertEqual(action, {"choice": "idle"})
                options = request.call_args.args[1]["options"]
                expected = {"num_ctx": 4096, "num_predict": 640, "temperature": .65}
                if threads is not None:
                    expected.update(num_gpu=0, num_thread=threads)
                self.assertEqual(options, expected)

    def test_startup_model_profile_settings_reach_ollama_request(self):
        model = "test:local"
        metadata = {"model_info": {"fixture": True},
                    "modelfile": "FROM C:/fixture/blobs/sha256-" + "a" * 64,
                    "thinking": {"values": ["low"]}}
        replies = [{"models": [{"name": model}]}, metadata,
                   {"done": True, "message": {"content": '{"choice":"idle"}'}}]
        config = {"model": model, "context": 8192, "tokens": 1200, "temperature": 0.4,
                  "thinking": "low", "timeout": 120}
        provider = Ollama()
        with patch.object(provider, "request", side_effect=replies) as request:
            provider.complete("system", "observation", {}, config)
        payload = request.call_args.args[1]
        self.assertEqual(payload["think"], "low")
        self.assertEqual(payload["options"], {"num_ctx": 8192, "num_predict": 1200, "temperature": 0.4})

    def test_unavailable_startup_thinking_mode_fails_before_chat(self):
        model = "test:local"
        metadata = {"model_info": {"fixture": True},
                    "modelfile": "FROM C:/fixture/blobs/sha256-" + "a" * 64,
                    "thinking": {"values": [False]}}
        provider = Ollama()
        config = {"model": model, "context": 4096, "tokens": 640, "temperature": .65,
                  "thinking": "high", "timeout": 120}
        with patch.object(provider, "request", side_effect=[{"models": [{"name": model}]}, metadata]) as request:
            with self.assertRaisesRegex(InferenceError, "thinking mode"):
                provider.complete("system", "observation", {}, config)
        self.assertEqual(request.call_count, 2)
