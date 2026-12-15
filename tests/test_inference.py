from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from threading import Event
import unittest
from unittest.mock import patch

from tests.support import stalled_ollama
from yggdrasil.inference import InferenceError, Ollama


class InferenceShutdownTests(unittest.TestCase):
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
