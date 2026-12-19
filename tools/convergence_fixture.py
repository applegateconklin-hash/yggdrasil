"""Bounded, disposable 046-01 browser targets; never calls Ollama."""

import argparse
from contextlib import ExitStack, closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import time

from tests.support import MockProvider, until
from yggdrasil.knowledge import LocalArchive
from yggdrasil.server import LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.test_lab import TestLab
from yggdrasil.world_manager import WorldManager


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(prefix="ygg-046-browser-") as folder, ExitStack() as stack:
        root = Path(folder)
        base = root / "synthetic.sqlite3"
        with closing(Store(base)) as store, store.transaction() as db:
            state = store.state(db)
            state["config"].update(paused=True, retries=0)
            store.save(db, state)
        manager = stack.enter_context(closing(WorldManager(base)))

        def factory(store):
            return Simulation(store, MockProvider(), LocalArchive(), held=True)

        sim = manager.start(factory)
        sim.release_hold()
        for proposal in [
            {"choice": "awaken", "title": "Fixture Rowan", "body": "Synthetic browser fixture only."},
            {"choice": "reflect", "title": "Fixture journal", "body": "A disposable record for integrated reader verification."},
        ]:
            sim.provider.outputs.append(proposal)
            count = len(sim.provider.calls)
            sim.admin("step", {})
            until(lambda: len(sim.provider.calls) > count and not sim.snapshot()["status"]["busy"])
        lab = TestLab(root / "lab", mock_enabled=True)
        midgard = stack.enter_context(LocalServer(0, sim, ollama_port=1, test_lab=lab))
        midgard.manager = manager
        midgard.make_world = factory
        midgard.prepare_world = lambda world: None
        midgard.attach_world = lambda replacement, access: setattr(midgard, "sim", replacement)
        standalone = stack.enter_context(LocalServer(0, None, ollama_port=1, test_lab=lab))
        standalone.test_lab_only = True
        empty_manager = stack.enter_context(closing(WorldManager(root / "empty.sqlite3", empty=True)))
        empty = stack.enter_context(LocalServer(0, None, ollama_port=1))
        empty.manager = empty_manager
        empty.make_world = factory
        empty.prepare_world = lambda world: None
        empty.attach_world = lambda replacement, access: setattr(empty, "sim", replacement)
        for server in (midgard, standalone, empty):
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .05}, daemon=True)
            thread.start()
            stack.callback(thread.join, 3)
            stack.callback(server.shutdown)
        manifest = {"midgard": midgard.origin, "test_lab": standalone.origin, "empty": empty.origin,
                    "mock_only": True, "production_access": False}
        (args.output / "targets.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(json.dumps(manifest), flush=True)
        deadline = time.monotonic() + 3600
        while time.monotonic() < deadline and not (args.output / "stop").exists():
            time.sleep(.2)
        assert empty_manager.active is None or empty_manager.active.paused
        (args.output / "closed.json").write_text(json.dumps({"graceful": True, "mock_only": True}), encoding="utf-8")


if __name__ == "__main__":
    main()
