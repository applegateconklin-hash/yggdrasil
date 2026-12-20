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
import uuid

from tests.support import MockProvider, until
from yggdrasil.desktop import Settings
from yggdrasil.inference_broker import InferenceBroker
from yggdrasil.knowledge import LocalArchive
from yggdrasil.management import Management, ManagementServer, ROLES, RuntimeBridge
from yggdrasil.server import LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.watchtower import DeviceAccess
from yggdrasil.world_manager import WorldManager
from yggdrasil.process_world_workers import ProcessWorldWorkers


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
                state["config"].update(paused=False, interval=3600, retries=0)
                state['identity']={'id':store.resident_id,'name':'Synthetic primary',
                    'description':'A disposable browser-qualification resident.',
                    **{key:[] for key in ('interest','preference','goal','project','relationship')}}
                store.save(db, state)
        manager = WorldManager(base, first)
        world_ids = [first]
        for name, seed in (("Browser Ash", 9001), ("Browser Birch", 9002)):
            item = manager.spawn({"confirm": True, "name": name, "terrain": "custom", "seed": seed,
                                  "welcome_letter": False, "classification": "test"}, manager.selection())
            with manager.update() as db:
                manager.insert(db, item)
                db.execute("INSERT INTO world_lab(world,classification) VALUES(?,?)", (item.id, "test"))
            world_ids.append(item.id)
            from yggdrasil.world_manager import checked_path
            with closing(Store(checked_path(base, item), create=False, expected_world=item.id)) as store, store.transaction() as db:
                state = store.state(db)
                state["config"].update(paused=False, interval=3600, retries=0)
                state['identity']={'id':store.resident_id,'name':'Synthetic '+name,
                    'description':'A disposable browser-qualification resident.',
                    **{key:[] for key in ('interest','preference','goal','project','relationship')}}
                store.save(db, state)
        worlds = world_ids
        broker=InferenceBroker()
        installation='watchtower-browser-'+first
        def make_primary(store):
            return Simulation(store,MockProvider(),LocalArchive(),held=True,
                inference_broker=broker,installation_id=installation)
        primary=manager.start(make_primary)
        primary.release_hold()
        workers=ProcessWorldWorkers(base,installation,provider_factory=lambda world:MockProvider(),broker=broker)
        workers.attach_primary(first, primary.runtime_id)
        app=LocalServer(0,primary)
        app.manager=manager; app.world_workers=workers; app.inference_broker=broker
        app_thread=threading.Thread(target=app.serve_forever,kwargs={'poll_interval':.02},daemon=True)
        app_thread.start()
        bridge=RuntimeBridge(Settings(port=app.server_port,world=base,world_id=first))
        service = Management(base, root / "management", bridge, first)
        # The browser fixture exposes a synthetic installed-model list. It must
        # not query the host Ollama service or submit real inference during UI
        # qualification.
        service.lab.capabilities = lambda owner_gpu=False: {
            "fixtures": ["fresh"], "features": {"memory": True, "working": True,
                "procedural": True, "curiosity": True, "interests": True,
                "intentions": True, "learning": True, "opportunities": True,
                "habituation": False}, "models": ["qwen3.8:27b"],
            "ollama_reachable": True, "mock_available": True,
            "gpu_calendar_bridge": False, "can_start_gpu": False,
            "remote_devices": ["mock", "cpu"], "gpu_available_remotely": False,
            "limits": {"arms": 4, "decisions": 1000, "total_decisions": 2000,
                       "context": 32768, "tokens": 4096}}
        notification_world = worlds[2]
        notification_resident = service.catalog.observe(notification_world, summary=True)["resident_id"]
        for index in range(3):
            service.notifications.emit(f"browser-fixture:new-creation:{index}", notification_world, notification_resident,
                "new_creation", "New creation", "A synthetic disposable browser-fixture notification.")
        service.notifications.configure({"world": notification_world, "resident": notification_resident,
            "category": "new_creation", "enabled": False, "quiet_start": None, "quiet_end": None,
            "priority": "high", "private_content": False})
        operation_diagnostics = []
        original_perform = service.perform
        def traced_perform(device, action, data):
            try:
                result = original_perform(device, action, data)
                operation_diagnostics.append({"action": action, "world": data.get("world"), "result": "completed"})
                return result
            except BaseException as exc:
                operation_diagnostics.append({"action": action, "world": data.get("world"),
                                              "request_instance": data.get("instance"),
                                              "current_runtime": service.runtime_for(data.get("world", "")),
                                              "result": "refused_or_unconfirmed", "error": f"{type(exc).__name__}: {exc}"})
                raise
        service.perform = traced_perform
        access = DeviceAccess(root / "management" / "devices.sqlite3", "browser-fixture",
                              "https://fixture.invalid", pairing_modes=ROLES)
        server = ManagementServer(0, service, access, "f" * 43)
        # The qualification fixture owns these SQLite files. Wait for every
        # request handler before the temporary directory is removed.
        server.daemon_threads = False
        server.block_on_close = True
        access.origin = server.local_origin
        server.origin = server.local_origin
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .02}, daemon=True)
        thread.start()
        try:
            code = access.challenge(["observe", "mail", "control", "lab"])["code"]
            for world in worlds[1:]:
                service.perform('browser-fixture','start',{'world':world,'instance':None,
                    'request_id':str(uuid.uuid4()),'data':{}})
            for world in worlds:
                until(lambda: service.runtime_for(world).get("state") in {
                    'running','waiting','inference_in_progress'}, timeout=8)
            # Capture worker identity while both secondary fixtures are live.
            # The browser later stops one disposable worker to free the
            # reserved slot for its remote Test Lab mock worker.
            process_evidence = [workers._record(world) for world in worlds[1:]]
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
                (args.output / "operation-diagnostics.json").write_text(
                    json.dumps(operation_diagnostics, indent=2) + "\n", encoding="utf-8")
                raise RuntimeError(f"Chrome browser qualification failed ({browser.returncode}): {out} {err}")
            report = json.loads((args.output / "browser-report.json").read_text(encoding="utf-8"))
            if (any(item.get("execution") != "isolated-process" for item in process_evidence)
                    or len({item.get("pid") for item in process_evidence}) != len(process_evidence)
                    or any(item.get("pid") == os.getpid() for item in process_evidence)):
                raise RuntimeError(f"Secondary browser worlds are not isolated OS processes: {process_evidence}")
            report["worker_processes"] = [{"world": item["world"], "pid": item["pid"],
                                           "created_at": item["process_created_at"],
                                           "runtime": item["runtime"], "source_identity": item["source_identity"],
                                           "execution": item["execution"]}
                                          for item in process_evidence]
            report["checks"].append("secondary workers have independent OS process IDs")
            report["result"] = "PASS"
            (args.output / "operation-diagnostics.json").write_text(
                json.dumps(operation_diagnostics, indent=2) + "\n", encoding="utf-8")
            (args.output / "browser-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            (args.output / "host-approved").unlink(missing_ok=True)
            (args.output / "pairing-requested").unlink(missing_ok=True)
        finally:
            server.shutdown()
            thread.join(3)
            server.server_close()
            app.shutdown();app.server_close();app_thread.join(3)
            workers.close();manager.close();broker.close()


if __name__ == "__main__":
    main()
