import collections
import json
import threading
import time
from urllib.request import Request, urlopen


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
    header = {"Origin": origin, "Content-Type": "application/json"}
    header.update(headers or {})
    data = json.dumps(payload).encode() if payload is not None else None
    with urlopen(Request(origin + path, data, header), timeout=6) as response:
        return json.load(response)
