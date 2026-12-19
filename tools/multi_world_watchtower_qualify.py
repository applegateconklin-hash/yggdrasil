"""Browser qualification for independent disposable WATCHTOWER world controls."""
from contextlib import closing
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time

from tests.support import MockProvider, until
from yggdrasil.inference_broker import InferenceBroker
from yggdrasil.knowledge import LocalArchive
from yggdrasil.management import Management, ManagementServer, ROLES
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.watchtower import DeviceAccess
from yggdrasil.world_manager import WorldManager
from yggdrasil.world_workers import WorldWorkers


class ConcurrentFixtureBridge:
    supports_concurrency = True

    def __init__(self, base):
        self.base = base
        self.broker = InferenceBroker()
        def factory(path, world, broker, installation):
            store = Store(path, create=False, expected_world=world)
            provider = MockProvider([{"choice": "awaken", "title": "Resident " + world[:5],
                                     "body": "An isolated browser-qualification resident."}])
            return Simulation(store, provider, LocalArchive(), held=True, inference_broker=broker,
                              installation_id=installation)
        self.workers = WorldWorkers(base, "watchtower-browser-fixture", factory, broker=self.broker)

    def status_for(self, world):
        record = self.workers._record(world)
        if world in self.workers.workers:
            sim = self.workers.workers[world][0]
            snapshot = sim.snapshot()
            record.update(instance=record["runtime"], activity=snapshot["activity"],
                          location=snapshot["place"], status=snapshot["status"],
                          world_tick=snapshot["tick"], resident_id=sim.store.resident_id)
        else:
            record["instance"] = None
        return record

    def status(self):
        worlds = self.workers.list()
        active = next((row for row in worlds if row["state"] not in {"stopped", "failure"}), None)
        return self.status_for(active["world"]) if active else {"state": "stopped", "world": None, "instance": None}

    def perform(self, action, world, instance, data):
        return self.perform_world(action, world, instance, data)

    def perform_world(self, action, world, instance, data):
        if action == "start":
            return self.status_for(world) if world in self.workers.workers else self.workers.start(world)
        if action in {"pause", "resume", "restart", "stop"}:
            result = self.workers.operate(world, action)
            return self.status_for(world) if action != "stop" else result
        raise ValueError("Unsupported fixture operation")

    def close(self):
        self.workers.close()
        self.broker.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="ygg-04603-browser-") as folder:
        root = Path(folder)
        base = root / "world.sqlite3"
        with closing(Store(base)) as store:
            first = store.world_id
            with store.transaction() as db:
                state = store.state(db)
                state["config"].update(paused=False, interval=2, retries=0)
                store.save(db, state)
        manager = WorldManager(base, first)
        world_ids = [first]
        for name, seed in (("Browser Ash", 9001), ("Browser Birch", 9002)):
            item = manager.spawn({"confirm": True, "name": name, "terrain": "custom", "seed": seed,
                                  "welcome_letter": False}, manager.selection())
            with manager.update() as db:
                manager.insert(db, item)
            world_ids.append(item.id)
            from yggdrasil.world_manager import checked_path
            with closing(Store(checked_path(base, item), create=False, expected_world=item.id)) as store, store.transaction() as db:
                state = store.state(db)
                state["config"].update(paused=False, interval=2, retries=0)
                store.save(db, state)
        with closing(Store(base, create=False, expected_world=first)) as store, store.transaction() as db:
            state = store.state(db)
            state["config"].update(paused=False, interval=2, retries=0)
            store.save(db, state)
        worlds = world_ids
        manager.close()

        bridge = ConcurrentFixtureBridge(base)
        service = Management(base, root / "management", bridge, first)
        access = DeviceAccess(root / "management" / "devices.sqlite3", "browser-fixture",
                              "https://fixture.invalid", pairing_modes=ROLES)
        server = ManagementServer(0, service, access, "f" * 43)
        access.origin = server.local_origin
        server.origin = server.local_origin
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .02}, daemon=True)
        thread.start()
        try:
            code = access.challenge(["observe", "mail", "control"])["code"]
            for world in worlds:
                bridge.workers.start(world)
            for world in worlds:
                until(lambda: bridge.status_for(world).get("resident") is not None, timeout=8)
            chrome = os.environ.get("YGGDRASIL_CHROME") or r"C:\Program Files\Google\Chrome\Application\chrome.exe"
            if not Path(chrome).is_file():
                raise RuntimeError("Installed Google Chrome is unavailable for browser qualification.")
            browser = subprocess.Popen(["node", str(Path(__file__).with_name("multi_world_watchtower_browser.mjs")),
                                        server.local_origin, str(args.output.resolve()), chrome, code,
                                        worlds[1], worlds[2], worlds[0]],
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            deadline = time.monotonic() + 30
            approved = False
            while time.monotonic() < deadline and browser.poll() is None:
                pending = access.list_devices()["pending"]
                if pending:
                    access.approve(pending[0]["id"])
                    (args.output / "host-approved").write_text("approved\n", encoding="utf-8")
                    approved = True
                    break
                time.sleep(.05)
            if not approved:
                out, err = browser.communicate(timeout=5)
                raise RuntimeError(f"Browser pairing request did not arrive. {out} {err}")
            out, err = browser.communicate(timeout=60)
            if browser.returncode:
                raise RuntimeError(f"Chrome browser qualification failed ({browser.returncode}): {out} {err}")
            report = json.loads((args.output / "browser-report.json").read_text(encoding="utf-8"))
            report["result"] = "PASS"
            (args.output / "browser-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            (args.output / "host-approved").unlink(missing_ok=True)
            (args.output / "pairing-requested").unlink(missing_ok=True)
        finally:
            server.shutdown()
            thread.join(3)
            server.server_close()
            bridge.close()


if __name__ == "__main__":
    main()
