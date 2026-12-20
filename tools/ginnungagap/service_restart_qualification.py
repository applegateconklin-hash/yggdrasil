"""Qualify resident project recovery across two real local app process starts.

Uses a disposable World Manager database, one synthetic VOID resident and the
bundled WASI runtime. It does not open a browser, contact Ollama, or use a model.
"""
from __future__ import annotations

import json
import hashlib
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from resident_compute.service import ServiceComputeResources
from resident_compute.runtime import WasiRuntime
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.world_manager import WorldManager
from tests.support import MockProvider


ASSETS = ROOT / "resident_compute" / ".runtime"


def available_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def request(origin, path, payload=None, token=None):
    body = None if payload is None else json.dumps(payload).encode()
    headers = {"Origin": origin, "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        with urlopen(Request(origin + path, body, headers), timeout=8) as response:
            return json.load(response)
    except HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code}: {exc.read().decode(errors='replace')}") from exc


def launch(data, port, ollama_port, log_path):
    command = [sys.executable, "-m", "yggdrasil", "--data", str(data), "--port", str(port),
               "--ollama-port", str(ollama_port), "--enable-resident-computing-lab"]
    stream = log_path.open("ab")
    process = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL,
                               stdout=stream, stderr=subprocess.STDOUT,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                               env={**os.environ, "PYTHONUNBUFFERED": "1"})
    stream.close()
    origin = f"http://127.0.0.1:{port}"
    started = time.monotonic()
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Application process exited with {process.returncode}")
        try:
            ready = request(origin, "/api/ready")
            if ready.get("ready"):
                return process, origin, time.monotonic() - started
        except OSError:
            pass
        time.sleep(.05)
    process.terminate()
    process.wait(timeout=8)
    raise TimeoutError("Disposable application did not become ready")


def stop(process, origin, token):
    request(origin, "/api/admin/shutdown", {}, token)
    process.wait(timeout=30)
    if process.returncode != 0:
        raise RuntimeError(f"Application shutdown returned {process.returncode}")


def main():
    runtime = WasiRuntime(None, ASSETS / "python-wasi/python.wasm", ASSETS / "python-wasi/lib")
    if not runtime.available():
        raise RuntimeError("Pinned CPython-WASI runtime is unavailable")
    with tempfile.TemporaryDirectory(prefix="ygg-046-06b-process-restart-") as temporary:
        root = Path(temporary)
        data = root / "synthetic.sqlite3"
        service = ServiceComputeResources(root / ".resident-computing-service",
            bundled_runtime=ASSETS, laboratory_enabled=True)
        installation_id = hashlib.sha256(os.fsencode(os.path.normcase(str(data.resolve())))).hexdigest()[:32]
        manager = None
        try:
            manager = WorldManager(data, create=True)
            base = manager.selection()
            def factory(store):
                return Simulation(store, MockProvider(), LocalArchive(), held=True,
                    compute_runtime=service.runtime, compute_admission=service.admission,
                    installation_id=installation_id)
            manager.start(factory)
            current = manager.selection()
            created = manager.execute("create", {"world": current.id,
                "revision": manager.active.runtime_id, "name": "Disposable Restart Void",
                "classification": "test", "confirm": True,
                "world_definition": {"version": 1, "world_type": "GINNUNGAGAP",
                    "environment_preset": "VOID", "seed": 460606,
                    "configuration": {"laboratory_mode": True, "computing_enabled": True}}},
                factory, lambda world: None, lambda simulation, access: None)["created"]
            manager.execute("switch", {"world": current.id, "revision": manager.active.runtime_id,
                "target": created}, factory, lambda world: None, lambda simulation, access: None)
            computer = manager.active.computer
            project = computer.dispatch("project_create", {"name": "return-to-game",
                "purpose": "A synthetic project preserved through an app restart"}, "restart-project")
            project_id = project["result"]["project_id"]
            source = "print('Recovered after real service restart')\n"
            computer.dispatch("file_create", {"project_id": project_id, "path": "main.py", "text": source},
                              "restart-source")
            revision = computer.dispatch("revision_save", {"project_id": project_id,
                "label": "before-service-restart"}, "restart-revision")["result"]["revision_id"]
            resident_id = manager.active.store.resident_id
            manager.close()
            manager = None
        finally:
            if manager is not None:
                manager.close()
            service.close()

        port, ollama_port = available_port(), available_port()
        while ollama_port == port:
            ollama_port = available_port()
        log_path = root / "application.log"
        records = []
        first, origin, startup_latency = launch(data, port, ollama_port, log_path)
        try:
            session = request(origin, "/api/session", {"mode": "admin"})
            token = session["token"]
            listing = request(origin, "/api/admin/resident-computing/projects?world=" + created,
                              token=token)
            if project_id not in {item.get("id") for item in listing.get("projects", [])}:
                raise RuntimeError(f"Project missing after app startup: expected {project_id}; got {listing}")
            before = request(origin, "/api/admin/resident-computing/project?world=" + created +
                "&project=" + project_id, token=token)
            before_source = request(origin, "/api/admin/resident-computing/source?world=" + created +
                "&project=" + project_id + "&path=main.py&start=1&end=2", token=token)
            assert before_source["excerpt"]["text"] == source
            records.append({"phase": "first-process", "project_id": before["project"]["project"]["id"],
                            "revision_count": len(before["project"]["revisions"])})
            stop(first, origin, token)
        except BaseException:
            if first.poll() is None:
                first.terminate()
                first.wait(timeout=10)
            raise

        second, origin, recovery_latency = launch(data, port, ollama_port, log_path)
        try:
            token = request(origin, "/api/session", {"mode": "admin"})["token"]
            after = request(origin, "/api/admin/resident-computing/project?world=" + created +
                "&project=" + project_id, token=token)
            after_source = request(origin, "/api/admin/resident-computing/source?world=" + created +
                "&project=" + project_id + "&path=main.py&start=1&end=2", token=token)
            assert after_source["excerpt"]["text"] == source
            assert any(item.get("revision_id", item.get("id")) == revision
                       for item in after["project"]["revisions"])
            after_listing = request(origin, "/api/admin/resident-computing/projects?world=" + created,
                                    token=token)
            assert after_listing["resident_id"] == resident_id
            records.append({"phase": "second-process", "project_id": after["project"]["project"]["id"],
                            "revision_count": len(after["project"]["revisions"])})
            stop(second, origin, token)
        except BaseException:
            if second.poll() is None:
                second.terminate()
                second.wait(timeout=10)
            raise
        report = {"contract": "ResidentComputeProcessRestartQualificationV1",
            "synthetic": True, "genuine_wasi": True, "world_type": "GINNUNGAGAP",
            "environment_preset": "VOID", "world_id": created, "resident_id": resident_id,
            "project_id": project_id, "revision_id": revision,
            "application_process_starts": 2, "records": records,
            "ready_seconds_after_second_start": round(recovery_latency, 4),
            "ready_seconds_after_first_start": round(startup_latency, 4),
            "ollama_contact": False, "model_inference": False, "gpu": False,
            "desktop_ui": False, "log_bytes": log_path.stat().st_size}
        destination = ROOT / "evidence" / "046-06b" / "process-restart.json"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
