"""Process-isolated world workers with host-owned, serialized inference admission.

The primary world remains owned by WorldManager. Secondary registered worlds
run in spawned OS processes; they never share a Store, resident, or prompt.
Their local provider proxy is authenticated loopback IPC to this host, which
submits each request through the installation's existing InferenceBroker.
"""
from contextlib import closing
import multiprocessing
import os
import secrets
import hashlib
from pathlib import Path
import psutil
import threading
import time
from multiprocessing.connection import Client, Listener

from .inference_broker import InferenceBroker
from .management_projection import Catalog
from .world_manager import checked_path, directory, registry_path, readonly
from .resource_governance import ResourceGovernance


def worker_source_identity():
    """Hash the host/worker/simulation source contract without private runtime data."""
    root = Path(__file__).resolve().parent
    digest = hashlib.sha256()
    for name in ("process_world_workers.py", "simulation.py", "server.py"):
        path = root / name
        digest.update(name.encode("ascii") + b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


class _QualificationClock:
    def __init__(self): self.value = 0.0
    def __call__(self): return self.value
    def advance_to(self, target):
        if target < self.value: raise ValueError("Qualification clock cannot move backward.")
        self.value = float(target)


def _worker_main(path, world, installation, options, address, authkey, expected_source, control):
    simulation = None
    try:
        actual_source = worker_source_identity()
        if actual_source != expected_source:
            raise RuntimeError("Worker source identity differs from the host runtime.")
        from .knowledge import LocalArchive
        from .simulation import Simulation
        from .store import Store
        from resident_compute.runtime import WasiRuntime
        from resident_compute.admission import HostAdmission
        provider = _WorkerProvider(address, authkey, world, installation)
        store = Store(path, create=False, expected_world=world)
        controlled_clock = _QualificationClock() if options.get("controlled", False) else None
        compute_runtime = None
        runtime_options = options.get("compute_runtime")
        if runtime_options is not None:
            if (not isinstance(runtime_options, dict) or set(runtime_options) != {"python_wasm", "python_lib"}
                    or not all(isinstance(runtime_options[key], str) and runtime_options[key]
                               for key in runtime_options)):
                raise ValueError("Computing runtime worker options are malformed.")
            compute_runtime = WasiRuntime(None, runtime_options["python_wasm"], runtime_options["python_lib"])
        compute_admission = None
        admission_options = options.get("compute_admission")
        if admission_options is not None:
            required_admission = {"path", "host_programs", "per_world", "per_resident"}
            if (not isinstance(admission_options, dict) or set(admission_options) != required_admission
                    or not isinstance(admission_options["path"], str)
                    or any(type(admission_options[key]) is not int or admission_options[key] < 1
                           for key in ("host_programs", "per_world", "per_resident"))):
                raise ValueError("Computing admission worker options are malformed.")
            compute_admission = HostAdmission(admission_options["path"],
                host_programs=admission_options["host_programs"],
                per_world=admission_options["per_world"], per_resident=admission_options["per_resident"])
        simulation = Simulation(store, provider, LocalArchive(), held=True,
            sky_settings=options.get("sky_settings"),
            research_settings=options.get("research_settings"),
            clock=controlled_clock or time.monotonic, controlled=controlled_clock is not None,
            installation_id=installation, compute_runtime=compute_runtime,
            compute_admission=compute_admission)
        provider.bind(simulation.resident_id, simulation.runtime_id)
        child_process = psutil.Process(os.getpid())
        control.send({"ready": True, "runtime": simulation.runtime_id,
                      "resident": simulation.resident_id, "pid": os.getpid(),
                      "created_at": child_process.create_time(), "executable": os.path.normcase(child_process.exe()),
                      "source_identity": actual_source})
        heartbeat_stop = threading.Event()
        host_lost = threading.Event()
        def parent_watchdog():
            failures = 0
            while not heartbeat_stop.wait(1.0):
                try:
                    with Client(address, authkey=authkey) as connection:
                        connection.send({"kind": "heartbeat", "world": world,
                            "resident": simulation.resident_id, "runtime": simulation.runtime_id,
                            "installation": installation})
                        response = connection.recv()
                    failures = 0 if isinstance(response, dict) and response.get("ok") else failures + 1
                except (OSError, EOFError):
                    failures += 1
                if failures >= 3:
                    # A child must not keep an unowned simulation alive after
                    # its host disappears. Persist and close under normal rules.
                    try: simulation.stop()
                    except BaseException: pass
                    host_lost.set()
                    return
        watchdog = threading.Thread(target=parent_watchdog, name="yggdrasil-host-watchdog", daemon=True)
        watchdog.start()
        while not host_lost.is_set():
            if not control.poll(.25): continue
            request = control.recv()
            request_id, operation = request.get("id"), request.get("operation")
            try:
                if operation == "release":
                    simulation.release_hold(); result = {"released": True}
                elif operation == "snapshot":
                    result = simulation.snapshot(mode="admin", controller=None, owner_view=True)
                elif operation == "admin":
                    result = simulation.admin(request["command"], request.get("data", {}))
                elif operation == "computer":
                    if simulation.computer is None:
                        raise ValueError("This world has no computer capability.")
                    result = simulation.computer.dispatch(request["computer_operation"],
                        request.get("arguments", {}), request["request_id"])
                elif operation == "owner-computer":
                    if simulation.computer is None:
                        raise ValueError("This world has no computer capability.")
                    result = simulation.computer.owner_action(request["owner_id"],
                        request["owner_operation"], request.get("arguments", {}), request["request_id"])
                elif operation == "controlled-decision":
                    if not simulation.controlled:
                        raise ValueError("Accelerated decisions require a controlled disposable worker.")
                    simulation.advance_to_ready()
                    with simulation.store.lock:
                        before = simulation.store.db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
                    simulation.controlled_decision()
                    with simulation.store.lock:
                        rows = simulation.store.db.execute(
                            "SELECT id,utc,tick,kind,summary,details FROM events "
                            "WHERE id>? AND origin='inhabitant' ORDER BY id LIMIT 2", (before,)).fetchall()
                    if len(rows) != 1:
                        raise RuntimeError("A controlled cycle did not commit exactly one inhabitant action.")
                    import json
                    row = rows[0]
                    result = {"id": row["id"], "utc": row["utc"], "tick": row["tick"],
                              "kind": row["kind"], "summary": row["summary"],
                              "details": json.loads(row["details"]),
                              "inference_seconds": simulation.controlled_inference_seconds,
                              "activity_seconds": simulation.controlled_activity_seconds}
                elif operation == "stop":
                    simulation.stop()
                    heartbeat_stop.set()
                    control.send({"id": request_id, "ok": True, "result": {"stopped": True}})
                    return
                elif operation == "crash":
                    # Only directly reachable from the isolated qualification harness.
                    os._exit(73)
                else:
                    raise ValueError("Unsupported worker control operation.")
                control.send({"id": request_id, "ok": True, "result": result})
            except BaseException as exc:
                control.send({"id": request_id, "ok": False,
                              "error": f"{type(exc).__name__}: {exc}"})
    except BaseException as exc:
        try: control.send({"ready": False, "error": f"{type(exc).__name__}: {exc}"})
        except (OSError, EOFError): pass
        if simulation is not None and not simulation.closed:
            try: simulation.stop()
            except BaseException: pass
    finally:
        try: heartbeat_stop.set()
        except UnboundLocalError: pass
        try: control.close()
        except OSError: pass


class _WorkerProvider:
    def __init__(self, address, authkey, world, installation):
        self.address, self.authkey, self.world, self.installation = address, authkey, world, installation
        self.resident = self.runtime = None
        self.stopped = False

    def bind(self, resident, runtime):
        self.resident, self.runtime = resident, runtime

    def complete(self, system, observation, schema, config):
        from .inference import InferenceError, MalformedOutput
        if self.stopped or not self.resident or not self.runtime:
            raise InferenceError("World inference channel is not active.")
        request = {"world": self.world, "resident": self.resident, "runtime": self.runtime,
                   "installation": self.installation, "system": system,
                   "observation": observation, "schema": schema, "config": config}
        try:
            with Client(self.address, authkey=self.authkey) as connection:
                connection.send(request)
                response = connection.recv()
        except (OSError, EOFError) as exc:
            raise InferenceError("Host inference broker is unavailable.") from exc
        if not isinstance(response, dict) or not response.get("ok"):
            error = response.get("error", "Host inference request failed.") if isinstance(response, dict) else "Invalid host inference response."
            if isinstance(response, dict) and response.get("kind") == "MalformedOutput":
                raise MalformedOutput(error)
            raise InferenceError(error)
        return response["proposal"], response.get("metrics", {})

    def status(self):
        return {"reachable": not self.stopped, "models": [], "admitted_by_host": True}

    def cancel(self):
        self.stopped = True


class _ProcessProxy:
    def __init__(self, world, process, control, hello):
        self.world, self.process, self.control = world, process, control
        self.runtime_id, self.resident_id, self.pid = hello["runtime"], hello["resident"], process.pid
        self.execution = "isolated-process"
        self.source_identity = hello["source_identity"]
        self.lock = threading.RLock()
        self.serial = 0

    def call(self, operation, timeout=12, **fields):
        with self.lock:
            if not self.process.is_alive():
                raise RuntimeError(f"World worker process exited (code {self.process.exitcode}).")
            self.serial += 1
            identifier = self.serial
            try:
                self.control.send({"id": identifier, "operation": operation, **fields})
                if not self.control.poll(timeout):
                    raise TimeoutError(f"World worker did not answer {operation!r} within {timeout} seconds.")
                response = self.control.recv()
            except (OSError, EOFError) as exc:
                raise RuntimeError("World worker control channel closed.") from exc
            if not isinstance(response, dict) or response.get("id") != identifier:
                raise RuntimeError("World worker returned a mismatched control response.")
            if not response.get("ok"):
                raise RuntimeError(response.get("error", "World worker operation failed."))
            return response.get("result")

    def snapshot(self, mode="admin", controller=None, owner_view=True):
        if mode != "admin" or controller is not None or owner_view is not True:
            raise ValueError("Concurrent worker proxy supports owner snapshots only.")
        return self.call("snapshot")

    def admin(self, command, data):
        return self.call("admin", command=command, data=data)

    def computer_action(self, operation, arguments, request_id):
        """Perform a contract-v1 computer operation through this world's private worker pipe."""
        if (not isinstance(operation, str) or not operation or len(operation) > 64
                or not isinstance(arguments, dict) or not isinstance(request_id, str)
                or not request_id or len(request_id) > 80):
            raise ValueError("Computer worker request is malformed.")
        return self.call("computer", computer_operation=operation, arguments=arguments,
                         request_id=request_id)

    def owner_computer_action(self, owner_id, operation, arguments, request_id):
        """Application host passes only its authenticated owner session identity."""
        if (not isinstance(owner_id, str) or not owner_id or len(owner_id) > 80
                or not isinstance(operation, str) or not operation or len(operation) > 40
                or not isinstance(arguments, dict) or not isinstance(request_id, str)
                or not request_id or len(request_id) > 80):
            raise ValueError("Owner computer worker request is malformed.")
        return self.call("owner-computer", owner_id=owner_id, owner_operation=operation,
                         arguments=arguments, request_id=request_id)


class ProcessWorldWorkers:
    """Supervise registered worlds in separate OS processes; inference stays host-owned."""
    def __init__(self, base, installation_id, *, provider_factory, broker=None,
                 worker_options=None, clock=time.monotonic, resources=None):
        self.base = base.resolve()
        self.installation_id = installation_id
        self.provider_factory = provider_factory
        self.worker_options = dict(worker_options or {})
        self.broker = broker or InferenceBroker(clock=clock)
        self.owns_broker = broker is None
        self.clock = clock
        self.catalog = Catalog(self.base)
        self.resources = resources or ResourceGovernance(directory(self.base) / "resource-governance.sqlite3")
        self.owns_resources = resources is None
        self.reservations = {}
        self.primary_reservation = None
        self.broker.priority_resolver = self._inference_priority
        self.broker.policy_resolver = self.resources.policy
        self.context = multiprocessing.get_context("spawn")
        self.authkey = secrets.token_bytes(32)
        self.listener = Listener(("127.0.0.1", 0), authkey=self.authkey)
        # A bounded accept poll lets graceful shutdown close this loop on
        # Windows, where closing a socket from another thread may not wake accept.
        self.listener._listener._socket.settimeout(.5)
        self.address = self.listener.address
        self.source_identity = worker_source_identity()
        self.lock = threading.RLock()
        self.workers = {}
        self.providers = {}
        self.retired = set()
        self.closed = False
        self.gateway = threading.Thread(target=self._gateway, name="yggdrasil-process-inference-gateway", daemon=True)
        self.gateway.start()
        self.monitor_stop = threading.Event()
        self.monitor = threading.Thread(target=self._monitor_workers,
            name="yggdrasil-world-process-monitor", daemon=True)
        self.monitor.start()

    def classification(self, world):
        item = self._item(world)
        if item is None:
            raise ValueError("World is not registered with this installation.")
        if not item.managed:
            return "permanent"
        with closing(readonly(registry_path(self.base))) as db:
            row = db.execute("SELECT classification FROM world_lab WHERE world=?", (world,)).fetchone()
        return row[0] if row else "permanent"

    def _inference_priority(self, world, requested):
        return self.resources.effective_priority(world, self.classification(world), requested)

    def attach_primary(self, world, runtime):
        """Reserve the existing in-host world without starting or mutating it."""
        if self.primary_reservation:
            current = self.resources.reservation(world)
            if current and current.get("runtime") == runtime:
                return current
            self.resources.release(self.primary_reservation)
            self.primary_reservation = None
        reservation = self.resources.reserve(world, self.classification(world), "primary-runtime")
        process = psutil.Process(os.getpid())
        self.resources.activate(reservation["id"], os.getpid(), process.create_time(), runtime)
        self.primary_reservation = reservation["id"]
        return self.resources.reservation(world)

    def _monitor_workers(self):
        while not self.monitor_stop.wait(.25):
            with self.lock:
                dead = [(world, entry) for world, entry in self.workers.items()
                        if not entry[1].is_alive() and world not in self.retired]
                for world, (proxy, process, _) in dead:
                    self.broker.retire_runtime(self.installation_id, world,
                                               proxy.resident_id, proxy.runtime_id)
                    provider = self.providers.get(world)
                    if provider:
                        try: provider.cancel()
                        except BaseException: pass
                    self.retired.add(world)
                    reservation = self.reservations.pop(world, None)
                    if reservation:
                        self.resources.release(reservation)

    def _gateway(self):
        while not self.closed:
            try: connection = self.listener.accept()
            except TimeoutError:
                continue
            except (OSError, EOFError): return
            threading.Thread(target=self._serve, args=(connection,), daemon=True,
                             name="yggdrasil-process-inference-request").start()

    def _serve(self, connection):
        with connection:
            try:
                request = connection.recv()
                if isinstance(request, dict) and request.get("kind") == "heartbeat":
                    if set(request) != {"kind", "world", "resident", "runtime", "installation"}:
                        raise ValueError("Worker heartbeat is malformed.")
                    with self.lock: entry = self.workers.get(request["world"])
                    ok = bool(not self.closed and request["installation"] == self.installation_id and entry and
                              (entry[0].resident_id, entry[0].runtime_id) ==
                              (request["resident"], request["runtime"]))
                    connection.send({"ok": ok})
                    return
                required = {"world", "resident", "runtime", "installation", "system", "observation", "schema", "config"}
                if (not isinstance(request, dict) or set(request) != required
                        or request["installation"] != self.installation_id
                        or not isinstance(request["system"], str) or len(request["system"]) > 40_000
                        or not isinstance(request["observation"], str) or len(request["observation"]) > 200_000
                        or not isinstance(request["config"], dict)):
                    raise ValueError("Worker inference request failed host validation.")
                world, resident, runtime = request["world"], request["resident"], request["runtime"]
                with self.lock:
                    entry = self.workers.get(world)
                    provider = self.providers.get(world)
                if entry is None or provider is None or (entry[0].resident_id, entry[0].runtime_id) != (resident, runtime):
                    raise RuntimeError("Worker inference identity is stale or not registered.")
                config = request["config"]
                if not isinstance(config.get("model"), str) or type(config.get("timeout")) is not int:
                    raise ValueError("Worker inference configuration is malformed.")
                def invoke(cancelled):
                    finished = threading.Event()
                    def interrupt_provider():
                        while not finished.wait(.05):
                            if cancelled.is_set():
                                provider.cancel()
                                return
                    watcher = threading.Thread(target=interrupt_provider, daemon=True,
                                               name="yggdrasil-inference-cancel-watch")
                    watcher.start()
                    try:
                        return provider.complete(request["system"], request["observation"],
                                                 request["schema"], config)
                    finally:
                        finished.set()
                result = self.broker.complete(self.installation_id, world, resident, runtime,
                    int(config.get("inference_priority", 0)), self.clock() + config["timeout"],
                    invoke)
                connection.send({"ok": True, "proposal": result[0], "metrics": result[1]})
            except BaseException as exc:
                try: connection.send({"ok": False, "kind": type(exc).__name__, "error": str(exc)[:1000]})
                except (OSError, EOFError): pass

    def _item(self, world):
        return next((item for item in self.catalog.registered()[0] if item.id == world), None)

    def list(self):
        with self.lock:
            return [self._record(item.id) for item in self.catalog.registered()[0]]

    def simulation(self, world):
        with self.lock:
            entry = self.workers.get(world)
            return entry[0] if entry else None

    def _record(self, world, snapshot=None):
        item = self._item(world)
        if item is None: raise ValueError("World is not registered with this installation.")
        path = checked_path(self.base, item)
        with self.lock: entry = self.workers.get(world)
        if entry is None:
            return {"world": world, "name": item.label, "state": "stopped", "resident": None,
                    "runtime": None, "pid": None, "execution": "isolated-process", "database": str(path)}
        proxy, process, started = entry
        if not process.is_alive():
            return {"world": world, "name": item.label, "state": "failure", "resident": None,
                    "runtime": proxy.runtime_id, "pid": process.pid, "execution": "isolated-process",
                    "database": str(path), "worker_alive": False, "exit_code": process.exitcode,
                    "process_created_at": entry[0].created_at,
                    "process_executable": entry[0].executable,
                    "source_identity": entry[0].source_identity,
                    "error": f"World worker exited unexpectedly (code {process.exitcode})."}
        try:
            measured = psutil.Process(process.pid)
            resources = {"rss_bytes": measured.memory_info().rss,
                         "cpu_percent": measured.cpu_percent(interval=None),
                         "threads": measured.num_threads(), "sampled_at": time.time()}
        except psutil.Error:
            resources = None
        try:
            if snapshot is None:
                snapshot = proxy.snapshot()
        except (RuntimeError, TimeoutError) as exc:
            return {"world": world, "name": item.label, "state": "unknown", "resident": None,
                    "runtime": proxy.runtime_id, "pid": process.pid, "execution": "isolated-process",
                    "database": str(path), "worker_alive": process.is_alive(), "error": str(exc),
                    "process_created_at": proxy.created_at, "process_executable": proxy.executable,
                    "source_identity": proxy.source_identity}
        status = snapshot["status"]
        state = ("failure" if status.get("error") else "stopping" if status.get("stopping") else
                 "paused" if status.get("paused") else "inference_in_progress" if status.get("busy") else "running")
        return {"world": world, "name": item.label, "state": state, "resident": snapshot.get("identity"),
                "runtime": proxy.runtime_id, "pid": process.pid, "execution": "isolated-process",
                "started_monotonic": started, "database": str(path), "tick": snapshot.get("tick"),
                "process_created_at": proxy.created_at, "process_executable": proxy.executable,
                "source_identity": proxy.source_identity,
                "busy": status.get("busy"), "worker_alive": True, "resources": resources,
                "queue": self.broker.status(),
                "error": status.get("error")}

    def start(self, world):
        with self.lock:
            existing = self.workers.get(world)
            if existing and existing[1].is_alive(): return self._record(world)
            if existing:
                proxy, process, _ = existing
                self.broker.retire_runtime(self.installation_id, world, proxy.resident_id, proxy.runtime_id)
                process.join(timeout=0)
                self.workers.pop(world, None); self.providers.pop(world, None)
                self.retired.discard(world)
            item = self._item(world)
            if item is None: raise ValueError("World is not registered with this installation.")
            path = checked_path(self.base, item)
            reservation = self.resources.reserve(world, self.classification(world), "world-worker")
            process = parent = child = None
            try:
                provider = self.provider_factory(world)
                parent, child = self.context.Pipe(duplex=True)
                process = self.context.Process(target=_worker_main,
                    args=(str(path), world, self.installation_id, self.worker_options,
                          self.address, self.authkey, self.source_identity, child),
                    name="yggdrasil-world-" + world[:8], daemon=False)
                self.providers[world] = provider
                process.start(); child.close()
                if not parent.poll(20):
                    self.providers.pop(world, None); parent.close()
                    raise RuntimeError("World worker did not complete its 20-second startup handshake.")
                hello = parent.recv()
                if not isinstance(hello, dict) or not hello.get("ready"):
                    process.join(timeout=2); self.providers.pop(world, None); parent.close()
                    raise RuntimeError((hello or {}).get("error", "World worker failed before readiness."))
            except BaseException:
                if child is not None:
                    try: child.close()
                    except OSError: pass
                if process is not None and process.is_alive():
                    process.join(timeout=1)
                    if process.is_alive():
                        # Do not terminate a process with ambiguous ownership.
                        reservation = self.resources.reservation(world)
                        if reservation:
                            self.resources.activate(reservation["id"], process.pid,
                                psutil.Process(process.pid).create_time(), "startup-pending")
                        raise
                self.providers.pop(world, None)
                self.resources.release(reservation["id"])
                raise
            try:
                actual = psutil.Process(process.pid)
                created_at = actual.create_time()
                executable = os.path.normcase(actual.exe())
                valid_identity = (abs(created_at - hello["created_at"]) < .01
                    and executable == hello["executable"]
                    and hello["source_identity"] == self.source_identity)
            except (psutil.Error, KeyError, TypeError, ValueError):
                valid_identity = False
                created_at, executable = None, None
            if not valid_identity:
                try:
                    parent.send({"id": 1, "operation": "stop"})
                    if parent.poll(10): parent.recv()
                except (OSError, EOFError): pass
                process.join(timeout=10); self.providers.pop(world, None); parent.close()
                self.resources.release(reservation["id"])
                raise RuntimeError("World worker PID, process creation identity, executable or source fingerprint could not be verified.")
            proxy = _ProcessProxy(world, process, parent, hello)
            proxy.created_at, proxy.executable = created_at, executable
            self.workers[world] = (proxy, process, self.clock())
            try:
                self.resources.activate(reservation["id"], process.pid, created_at, proxy.runtime_id)
                self.reservations[world] = reservation["id"]
                self.broker.register_runtime(self.installation_id, world, proxy.resident_id, proxy.runtime_id)
                proxy.call("release")
            except BaseException:
                try: proxy.call("stop")
                except BaseException: pass
                process.join(timeout=10)
                self.resources.release(reservation["id"])
                self.reservations.pop(world, None)
                self.workers.pop(world, None)
                raise
            return self._record(world)

    def operate(self, world, operation):
        with self.lock:
            entry = self.workers.get(world)
            if operation == "start": return self.start(world)
            if entry is None: raise ValueError("World has no worker to operate.")
            proxy, process, _ = entry
            if not process.is_alive():
                self.broker.retire_runtime(self.installation_id, world, proxy.resident_id, proxy.runtime_id)
                process.join(timeout=0)
                try: proxy.control.close()
                except OSError: pass
                self.workers.pop(world, None); self.providers.pop(world, None)
                self.retired.discard(world)
                reservation = self.reservations.pop(world, None)
                if reservation:
                    self.resources.release(reservation)
                if operation == "restart": return self.start(world)
                if operation == "stop": return self._record(world)
                raise RuntimeError(f"World worker exited unexpectedly (code {process.exitcode}).")
            if operation in {"pause", "resume"}:
                proxy.admin(operation, {})
            elif operation == "stop":
                self.broker.retire_runtime(self.installation_id, world, proxy.resident_id, proxy.runtime_id)
                try:
                    proxy.call("stop")
                except RuntimeError:
                    process.join(timeout=1)
                    if process.is_alive(): raise
                process.join(timeout=10)
                if process.is_alive():
                    raise RuntimeError("World worker is still shutting down; it was not forcibly terminated.")
                self.workers.pop(world, None); self.providers.pop(world, None)
                self.retired.discard(world)
                reservation = self.reservations.pop(world, None)
                if reservation:
                    self.resources.release(reservation)
            elif operation == "restart":
                self.operate(world, "stop")
                return self.start(world)
            else: raise ValueError("Unsupported world lifecycle operation.")
            return self._record(world)

    def close(self):
        errors = []
        for world in list(self.workers):
            try: self.operate(world, "stop")
            except BaseException as exc: errors.append((world, str(exc)))
        if self.primary_reservation:
            self.resources.release(self.primary_reservation)
            self.primary_reservation = None
        self.closed = True
        self.monitor_stop.set()
        self.monitor.join(timeout=2)
        try: self.listener.close()
        except OSError: pass
        self.gateway.join(timeout=3)
        if self.owns_broker and not self.broker.close(): errors.append(("broker", "shutdown timeout"))
        if errors: raise RuntimeError(f"Some world worker processes did not stop cleanly: {errors}")
