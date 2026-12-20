"""Supervised CPython-WASI process. No resident source reaches host CPython."""

from __future__ import annotations

import os
import signal
import hashlib
import codecs
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
import zipfile
import ctypes
import ctypes.wintypes
from dataclasses import dataclass
from pathlib import Path
from .session_clock import SessionClock


class SandboxUnavailable(RuntimeError):
    pass


class RuntimeBusy(RuntimeError):
    pass


PYTHON_WASM_SHA256 = "706dcc16b2eeb89628b774de9fb6841896aa11e2d20b1ec40d70e5e968a43157"
PYTHON_ARCHIVE_SHA256 = "67e1c32a85d5e0600c0939f5fd4023ca0127f1a9e81f5499697467bda67af78d"


def _sha(path: Path) -> str:
    with path.open("rb") as source:
        digest = hashlib.sha256()
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
        return digest.hexdigest()


@dataclass(frozen=True)
class Limits:
    wasm_memory_bytes: int = 128 * 1024 * 1024
    host_process_bytes: int = 512 * 1024 * 1024
    fuel: int = 10_000_000_000
    wall_seconds: float = 120.0  # cumulative active execution time
    idle_seconds: float = 3600.0
    session_seconds: float = 3600.0
    file_bytes: int = 256 * 1024
    storage_bytes: int = 2 * 1024 * 1024
    history_bytes: int = 8 * 1024 * 1024
    file_count: int = 64
    directory_count: int = 128
    output_bytes: int = 16 * 1024
    console_bytes: int = 64 * 1024
    concurrent_programs: int = 2
    pending_inputs: int = 1


def _validate_limits(limits: Limits) -> None:
    if not (32 * 1024 * 1024 <= limits.wasm_memory_bytes <= 512 * 1024 * 1024
            and limits.wasm_memory_bytes <= limits.host_process_bytes <= 1024 * 1024 * 1024
            and 10_000_000 <= limits.fuel <= 20_000_000_000
            and 1 <= limits.wall_seconds <= 120 and 1 <= limits.idle_seconds <= 7200
            and 5 <= limits.session_seconds <= 86400
            and 1024 <= limits.file_bytes <= limits.storage_bytes <= 32 * 1024 * 1024
            and limits.storage_bytes <= limits.history_bytes <= 128 * 1024 * 1024
            and 1 <= limits.file_count <= 1024 and 1 <= limits.directory_count <= 4096
            and 256 <= limits.output_bytes <= 256 * 1024
            and limits.output_bytes <= limits.console_bytes <= 1024 * 1024
            and 1 <= limits.concurrent_programs <= 8 and limits.pending_inputs == 1):
        raise ValueError("Unsupported resource limits")


def safe_path(name: str) -> str:
    if (not isinstance(name, str) or not name or len(name) > 240 or "\\" in name
            or "\x00" in name or name.startswith("/") or ":" in name):
        raise ValueError("Invalid virtual path")
    parts = name.split("/")
    if any(not part or part in {".", ".."} or len(part) > 80 or part.endswith((".", " "))
           or any(ord(char) < 32 or char in '<>"|?*' for char in part)
           or part.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
                                             *(f"COM{i}" for i in range(1, 10)),
                                             *(f"LPT{i}" for i in range(1, 10))}
           for part in parts):
        raise ValueError("Invalid virtual path")
    return name


def _file_size_without_open(path: str) -> int:
    """Read a Windows directory entry size without opening a guest-held file."""
    if os.name != "nt":
        return os.stat(path, follow_symlinks=False).st_size
    class FileTime(ctypes.Structure):
        _fields_ = [("low", ctypes.wintypes.DWORD), ("high", ctypes.wintypes.DWORD)]
    class AttributeData(ctypes.Structure):
        _fields_ = [("attributes", ctypes.wintypes.DWORD), ("creation", FileTime),
                    ("access", FileTime), ("write", FileTime),
                    ("size_high", ctypes.wintypes.DWORD), ("size_low", ctypes.wintypes.DWORD)]
    data = AttributeData()
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    get_attributes = kernel32.GetFileAttributesExW
    get_attributes.argtypes = (ctypes.wintypes.LPCWSTR, ctypes.wintypes.INT, ctypes.c_void_p)
    get_attributes.restype = ctypes.wintypes.BOOL
    if not get_attributes(str(path), 0, ctypes.byref(data)):
        error = ctypes.get_last_error()
        if error == 2:
            raise FileNotFoundError(path)
        raise ctypes.WinError(error)
    return (data.size_high << 32) | data.size_low


_BOOT = r'''
import builtins, os, runpy, sys
_token = sys.argv[2]
_real_input = builtins.input
def _bounded_input(prompt=''):
    sys.stdout.write(str(prompt)); sys.stdout.flush()
    sys.stderr.write('\x1eYGG_WAIT:' + _token + '\n'); sys.stderr.flush()
    try:
        line = sys.stdin.readline()
        if not line:
            raise EOFError('No input available')
        return line.rstrip('\r\n')
    finally:
        sys.stderr.write('\x1eYGG_RESUME:' + _token + '\n'); sys.stderr.flush()
builtins.input = _bounded_input
os.chdir('/sandbox/work')
sys.argv = [sys.argv[1]]
sys.stderr.write('\x1eYGG_ACTIVE:' + _token + '\n'); sys.stderr.flush()
runpy.run_path(sys.argv[0], run_name='__main__')
'''


class WasiRuntime:
    """CPython-WASI assets are immutable inputs; each run sees only private copies."""

    def __init__(self, wasmtime: Path | None, python_wasm: Path, python_lib: Path, limits: Limits = Limits()):
        _validate_limits(limits)
        # Keep the historical argument for caller compatibility; execution is embedded in the quota host.
        self.wasmtime = Path(wasmtime).resolve() if wasmtime else None
        self.python_wasm = Path(python_wasm).resolve()
        self.python_lib = Path(python_lib).resolve()
        self.python_archive = self.python_lib.parent.parent / "python-wasi.zip"
        self.quota_host = self.python_wasm.parent / "ygg-quota-wasi-host.exe"
        self.python_compiled = self.python_wasm.with_suffix(".cwasm")
        self.python_compiled_hash = self.python_wasm.with_suffix(".cwasm.sha256")
        self.limits = limits
        self._lock = threading.RLock()
        self._active = 0

    def available(self) -> bool:
        try:
            return (self.python_wasm.is_file() and self.python_archive.is_file()
                    and self.quota_host.is_file() and self.python_compiled.is_file()
                    and self.python_compiled_hash.is_file()
                    and _sha(self.python_wasm) == PYTHON_WASM_SHA256
                    and _sha(self.python_archive) == PYTHON_ARCHIVE_SHA256
                    and _sha(self.python_compiled) == self.python_compiled_hash.read_text(encoding="ascii").strip())
        except (OSError, UnicodeError):
            return False

    def start(self, files: dict[str, bytes], entry: str, execution_id: str,
              wait_kind: str = "resident_inference") -> "RunningProgram":
        if not self.available():
            raise SandboxUnavailable("Pinned CPython-WASI or Wasmtime assets are unavailable")
        safe_path(entry)
        if entry not in files or not entry.endswith(".py"):
            raise ValueError("Choose an existing Python source file")
        with self._lock:
            if self._active >= self.limits.concurrent_programs:
                raise RuntimeBusy("Concurrent runtime limit reached")
            self._active += 1
        stage = None
        process = None
        job = None
        try:
            stage = Path(tempfile.mkdtemp(prefix="ygg-compute-"))
            with zipfile.ZipFile(self.python_archive) as bundle:
                for item in bundle.infolist():
                    name = item.filename.replace("\\", "/")
                    if not name.startswith("lib/") or item.is_dir():
                        continue
                    parts = name.split("/")
                    if any(part in {"", ".", ".."} for part in parts):
                        raise SandboxUnavailable("Pinned Python archive has an invalid path")
                    target = stage.joinpath(*parts)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with bundle.open(item) as source, target.open("wb") as output:
                        shutil.copyfileobj(source, output)
            work = stage / "work"
            work.mkdir()
            for name, body in files.items():
                safe_path(name)
                target = work.joinpath(*name.split("/"))
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(body)
            token = uuid.uuid4().hex
            command = [str(self.quota_host), str(self.python_wasm), str(stage),
                       str(self.limits.storage_bytes), str(self.limits.file_bytes),
                       str(self.limits.file_count), str(self.limits.directory_count),
                       str(self.limits.wasm_memory_bytes), str(self.limits.fuel),
                       "-u", "-c", _BOOT, f"/sandbox/work/{entry}", token]
            # The trusted native runtime receives only a small, explicit environment.
            env = {"SystemRoot": os.environ.get("SystemRoot", r"C:\Windows"),
                   "WINDIR": os.environ.get("WINDIR", r"C:\Windows")}
            if os.name != "nt":
                env = {"PATH": "/usr/bin:/bin"}
            flags = (subprocess.CREATE_NO_WINDOW | 0x00000004) if os.name == "nt" else 0  # CREATE_SUSPENDED
            if os.name == "nt":
                from .win_job import WindowsJob
                job = WindowsJob(self.limits.host_process_bytes)
            launch_requested = time.perf_counter()
            process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, cwd=stage, env=env,
                                       creationflags=flags)
            spawned = time.perf_counter()
            if job:
                job.assign(process)
                assigned = time.perf_counter()
                job.resume(process)
            else:
                assigned = time.perf_counter()
            return RunningProgram(process, stage, token, self.limits, execution_id, self._release, job,
                                  wait_kind=wait_kind,
                                  timings={"launch_requested":launch_requested,"worker_spawned":spawned,
                                           "job_assigned":assigned})
        except BaseException:
            if process is not None and process.poll() is None:
                process.kill()
                process.wait(timeout=3)
            if job:
                job.close()
            if stage is not None:
                shutil.rmtree(stage, ignore_errors=True)
            self._release()
            raise

    def _release(self):
        with self._lock:
            self._active -= 1


class RunningProgram:
    def __init__(self, process: subprocess.Popen, stage: Path, token: str, limits: Limits,
                 execution_id: str, on_close, job, wait_kind="resident_inference", timings=None):
        self.process, self.stage, self.token, self.limits = process, stage, token, limits
        self.execution_id = execution_id
        self.on_close = on_close
        self.job = job
        self.timings = dict(timings or {})
        self.timings.setdefault("supervisor_ready", time.perf_counter())
        self.timings["first_stdout"] = None
        self.timings["first_stderr"] = None
        self.timings["input_submitted"] = None
        self.timings["first_post_input_output"] = None
        self.timings["process_exit_observed"] = None
        self.timings["cleanup_finished"] = None
        self.closed = False
        self.session_clock = SessionClock(active_limit=limits.wall_seconds,
            idle_limit=limits.idle_seconds, session_limit=limits.session_seconds)
        self.started = self.session_clock.started
        self.last_input = self.started
        self.lock = threading.RLock()
        self.condition = threading.Condition(self.lock)
        self.events: list[dict] = []
        self.output_size = 0
        self.max_scanned_project_bytes = 0
        self.watchdog_scans = 0
        self.watchdog_error = None
        self.cursor = 0
        self.waiting = False
        self.wait_kind = wait_kind
        self.suspended = False
        self._resume_was_waiting = False
        self._resume_wait_kind = None
        self.termination: str | None = None
        self._stderr_pending = b""
        self._decoders = {stream: codecs.getincrementaldecoder("utf-8")("replace")
                          for stream in ("stdout", "stderr")}
        self._threads = [threading.Thread(target=self._pump, args=(process.stdout, "stdout"), daemon=True),
                         threading.Thread(target=self._pump, args=(process.stderr, "stderr"), daemon=True)]
        for thread in self._threads:
            thread.start()
        self._watchdog = threading.Thread(target=self._watch, name="resident-compute-watchdog", daemon=True)
        self._watchdog.start()

    def _watch(self):
        try:
            while not self.closed and self.process.poll() is None:
                self.watchdog_scans += 1
                self.poll()
                # The embedded WASI filesystem enforces quota before every write.
                time.sleep(.01)
        except BaseException as exc:
            # Keep supervisor failures observable and fail closed on a live guest.
            self.watchdog_error = f"{type(exc).__name__}: {exc}"
            self.terminate("service_interruption")

    def _stage_storage_exceeded(self) -> bool:
        """Stop a live worker once its disposable project exceeds its grant."""
        pending = [self.stage / "work"]
        nodes = files = total = 0
        try:
            while pending:
                with os.scandir(pending.pop()) as entries:
                    for item in entries:
                        nodes += 1
                        if nodes > self.limits.file_count * 4:
                            return True
                        try:
                            if item.is_symlink():
                                return True
                            if item.is_dir(follow_symlinks=False):
                                pending.append(item.path)
                                continue
                            if not item.is_file(follow_symlinks=False):
                                return True
                            files += 1
                            size = _file_size_without_open(item.path)
                        except FileNotFoundError:
                            # Windows can transiently hide an open WASI-created
                            # file while its directory entry is being updated.
                            continue
                        except PermissionError:
                            # An open guest file can briefly deny attribute reads.
                            continue
                        total += size
                        self.max_scanned_project_bytes = max(self.max_scanned_project_bytes,total)
                        if (files > self.limits.file_count or size > self.limits.file_bytes
                                or total > self.limits.storage_bytes):
                            return True
        except OSError:
            return True
        return False

    def _emit(self, stream: str, chunk: bytes):
        if not chunk:
            return
        with self.condition:
            now = time.perf_counter()
            if self.timings["first_" + stream] is None: self.timings["first_" + stream] = now
            if self.timings["input_submitted"] is not None:
                if self.timings["first_post_input_output"] is None: self.timings["first_post_input_output"] = now
            for offset in range(0, len(chunk), 256):
                allowed = self.limits.console_bytes - self.output_size
                if allowed <= 0:
                    break
                piece = chunk[offset:offset + min(256, allowed)]
                self.output_size += len(piece)
                content = self._decoders[stream].decode(piece)
                if content:
                    self.cursor += 1
                    self.events.append({"sequence": self.cursor, "stream": stream, "text": content})
            self.condition.notify_all()
            if self.output_size >= self.limits.console_bytes and self.termination is None:
                self.termination = "output_limit"
                self.process.kill()

    def _pump(self, pipe, stream: str):
        try:
            while True:
                chunk = os.read(pipe.fileno(), 1024)
                if not chunk:
                    break
                if stream == "stderr":
                    self._consume_stderr(chunk)
                else:
                    self._emit(stream, chunk)
        finally:
            if stream == "stderr" and self._stderr_pending:
                self._emit("stderr", self._stderr_pending)
                self._stderr_pending = b""
            tail = self._decoders[stream].decode(b"", final=True)
            if tail:
                with self.condition:
                    self.cursor += 1
                    self.events.append({"sequence": self.cursor, "stream": stream, "text": tail})
            pipe.close()
            with self.condition:
                self.condition.notify_all()

    def _consume_stderr(self, chunk: bytes):
        data = self._stderr_pending + chunk
        lines = data.split(b"\n")
        self._stderr_pending = lines.pop()
        for line in lines:
            if line == ("\x1eYGG_ACTIVE:" + self.token).encode():
                with self.condition:
                    self.session_clock.program_started()
                    self.timings["interpreter_ready"] = time.perf_counter()
                    self.condition.notify_all()
            elif line == ("\x1eYGG_WAIT:" + self.token).encode():
                with self.condition:
                    self.session_clock.waiting(self.wait_kind)
                    self.waiting = True
                    self.last_input = time.monotonic()
                    self.condition.notify_all()
            elif line == ("\x1eYGG_RESUME:" + self.token).encode():
                with self.condition:
                    self.waiting = False
                    self.session_clock.resumed()
                    self.condition.notify_all()
            else:
                self._emit("stderr", line + b"\n")
        if len(self._stderr_pending) > 4096:
            self._emit("stderr", self._stderr_pending)
            self._stderr_pending = b""

    def supply_input(self, value: str):
        if not isinstance(value, str) or len(value.encode("utf-8")) > 2048 or "\x00" in value:
            raise ValueError("Input must be at most 2048 UTF-8 bytes")
        with self.condition:
            if self.process.poll() is not None or self.termination or self.wait_kind == "program_suspended":
                raise ValueError("Execution is no longer accepting input")
            self.timings["input_submitted"] = time.perf_counter()
            self.process.stdin.write((value.rstrip("\r\n") + "\n").encode("utf-8"))
            self.process.stdin.flush()
            self.last_input = time.monotonic()
            self.session_clock.input_delivered()
            self.waiting = False
            self.session_clock.resumed()

    def suspend(self):
        with self.condition:
            if self.process.poll() is not None or self.suspended:
                raise ValueError("Program cannot be suspended in its current state")
            if self.session_clock.program_started_at is None:
                raise ValueError("Interpreter startup has not completed")
            previous=self.session_clock.suspend()
            self._resume_was_waiting=self.waiting
            self._resume_wait_kind=previous if previous is not None else self.wait_kind
            if not self._resume_was_waiting:
                try:
                    if self.job:self.job.suspend(self.process)
                    else:self.process.send_signal(signal.SIGSTOP)
                except BaseException:
                    self.session_clock.resume_suspension(previous)
                    self._resume_was_waiting=False;self._resume_wait_kind=None
                    raise
            self.wait_kind="program_suspended"
            self.suspended=True
            self.condition.notify_all()

    def resume_suspension(self, wait_kind=None):
        with self.condition:
            if not self.suspended:raise ValueError("Program is not suspended")
            previous=self._resume_wait_kind if self._resume_was_waiting else None
            target=wait_kind or self._resume_wait_kind or "resident_inference"
            if target not in {"resident_inference","owner_interaction"}:raise ValueError("Unsupported wait kind")
            if not self._resume_was_waiting:
                if self.job:self.job.resume(self.process)
                else:self.process.send_signal(signal.SIGCONT)
            self.session_clock.resume_suspension(previous)
            self.wait_kind=target
            self._resume_wait_kind=None
            self._resume_was_waiting=False
            self.suspended=False
            self.condition.notify_all()

    def poll(self) -> str:
        with self.condition:
            code = self.process.poll()
            if code is not None:
                if self.timings["process_exit_observed"] is None: self.timings["process_exit_observed"] = time.perf_counter()
                if self.termination:
                    return self.termination
                if code == 0:
                    return "completed"
                if code == 71:
                    return "execution_timeout"
                if code == 72:
                    return "memory_limit"
                if code == 73:
                    return "storage_limit"
                stderr = "".join(event["text"] for event in self.events if event["stream"] == "stderr")
                if "all fuel consumed" in stderr or "epoch deadline" in stderr:
                    return "execution_timeout"
                if ("MemoryError" in stderr or "out of memory" in stderr.lower()
                        or ("memory" in stderr.lower() and ("limit" in stderr.lower() or "grow" in stderr.lower()))):
                    return "memory_limit"
                return "runtime_error"
            now = time.monotonic()
            timeout = self.session_clock.termination()
            if timeout:
                self.termination = "execution_timeout" if timeout == "idle_timeout" else timeout
                self.process.kill()
                self.process.wait(timeout=3)
                return self.termination
            if self.suspended:
                return "suspended"
            return "waiting_for_input" if self.waiting else "running"

    def output(self, after: int = 0, budget: int | None = None) -> dict:
        budget = min(budget or self.limits.output_bytes, self.limits.output_bytes)
        with self.condition:
            selected, size = [], 0
            for event in self.events:
                if event["sequence"] <= after:
                    continue
                encoded = event["text"].encode("utf-8")
                if size + len(encoded) > budget:
                    break
                selected.append(event)
                size += len(encoded)
            return {"events": selected, "next": selected[-1]["sequence"] if selected else after,
                    "more": bool(self.events and self.events[-1]["sequence"] > (selected[-1]["sequence"] if selected else after))}

    def usage(self) -> dict:
        clock_values = self.session_clock.values()
        result = {"elapsed_seconds": round(time.monotonic() - self.started, 3),
                  "interpreter_startup_seconds": round(self.session_clock.startup_seconds(), 3),
                  "active_seconds": round(self.session_clock.values()["active_seconds"], 3),
                  "waiting_seconds": round(self.session_clock.values()["idle_seconds"], 3),
                  "wait_kind": clock_values["wait_kind"],
                  "wait_seconds": {key: round(value, 3) for key,value in clock_values["wait_seconds"].items()},
                  "session_limit_seconds": self.limits.session_seconds,
                  "output_bytes": self.output_size,
                  "max_scanned_project_bytes": self.max_scanned_project_bytes,
                  "watchdog_scans": self.watchdog_scans,
                  "watchdog_error": self.watchdog_error,
                  "storage_quota_bytes": self.limits.storage_bytes,
                  "observed_storage_overshoot_bytes": max(0,self.max_scanned_project_bytes-self.limits.storage_bytes),
                  "wasm_memory_limit_bytes": self.limits.wasm_memory_bytes,
                  "host_process_limit_bytes": self.limits.host_process_bytes if os.name == "nt" else None,
                  "fuel_limit": self.limits.fuel,
                  "lifecycle_timing_seconds": {key: round(value-self.timings["launch_requested"],6)
                      for key,value in self.timings.items() if value is not None and key not in {"input_submitted","first_post_input_output"}},
                  "exit_to_cleanup_seconds": (round(self.timings["cleanup_finished"]-self.timings["process_exit_observed"],6)
                      if self.timings["cleanup_finished"] is not None and self.timings["process_exit_observed"] is not None else None),
                  "input_to_output_seconds": (round(self.timings["first_post_input_output"]-self.timings["input_submitted"],6)
                      if self.timings["input_submitted"] is not None and self.timings["first_post_input_output"] is not None else None)}
        if os.name == "nt":
            from .win_usage import usage
            result.update(usage(self.process))
        return result

    def terminate(self, reason: str):
        with self.condition:
            if self.process.poll() is None:
                self.termination = reason
                self.process.kill()
            if self.process.stdin:
                self.process.stdin.close()
        try:
            self.process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.process.kill()

    def drain(self):
        if self.process.poll() is not None:
            for thread in self._threads:
                thread.join(timeout=2)

    def files(self) -> dict[str, bytes]:
        """Import only regular files within the granted project tree and quota."""
        root = self.stage / "work"
        found: dict[str, bytes] = {}
        total = 0
        for directory, dirs, names in os.walk(root, followlinks=False):
            dirs[:] = [name for name in dirs if not (Path(directory) / name).is_symlink()]
            for name in names:
                item = Path(directory) / name
                if item.is_symlink() or not item.is_file():
                    raise ValueError("storage_limit")
                relative = item.relative_to(root).as_posix()
                safe_path(relative)
                body = item.read_bytes()
                total += len(body)
                if len(body) > self.limits.file_bytes or total > self.limits.storage_bytes:
                    raise ValueError("storage_limit")
                found[relative] = body
                if len(found) > self.limits.file_count:
                    raise ValueError("storage_limit")
        return found

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
        self.terminate(self.termination or "service_interruption")
        try:
            self.process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.process.kill()
        for thread in self._threads:
            thread.join(timeout=2)
        self._watchdog.join(timeout=2)
        if self.job:
            self.job.close()
        shutil.rmtree(self.stage, ignore_errors=True)
        self.timings["cleanup_finished"] = time.perf_counter()
        self.on_close()
