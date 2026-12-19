"""Supervised CPython-WASI process. No resident source reaches host CPython."""

from __future__ import annotations

import os
import hashlib
import codecs
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path


class SandboxUnavailable(RuntimeError):
    pass


class RuntimeBusy(RuntimeError):
    pass


WASMTIME_SHA256 = "7442de3425eea8e3ddb037ab20a48cfe3934fa4e440bb77bb109228bf6353115"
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
    wall_seconds: float = 15.0
    idle_seconds: float = 10.0
    file_bytes: int = 256 * 1024
    storage_bytes: int = 2 * 1024 * 1024
    history_bytes: int = 8 * 1024 * 1024
    file_count: int = 64
    output_bytes: int = 16 * 1024
    console_bytes: int = 64 * 1024
    concurrent_programs: int = 2
    pending_inputs: int = 1


def _validate_limits(limits: Limits) -> None:
    if not (32 * 1024 * 1024 <= limits.wasm_memory_bytes <= 512 * 1024 * 1024
            and limits.wasm_memory_bytes <= limits.host_process_bytes <= 1024 * 1024 * 1024
            and 10_000_000 <= limits.fuel <= 20_000_000_000
            and 1 <= limits.wall_seconds <= 120 and 1 <= limits.idle_seconds <= 300
            and 1024 <= limits.file_bytes <= limits.storage_bytes <= 32 * 1024 * 1024
            and limits.storage_bytes <= limits.history_bytes <= 128 * 1024 * 1024
            and 1 <= limits.file_count <= 1024 and 256 <= limits.output_bytes <= 256 * 1024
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
runpy.run_path(sys.argv[0], run_name='__main__')
'''


class WasiRuntime:
    """CPython-WASI assets are immutable inputs; each run sees only private copies."""

    def __init__(self, wasmtime: Path, python_wasm: Path, python_lib: Path, limits: Limits = Limits()):
        _validate_limits(limits)
        self.wasmtime = Path(wasmtime).resolve()
        self.python_wasm = Path(python_wasm).resolve()
        self.python_lib = Path(python_lib).resolve()
        self.python_archive = self.python_lib.parent.parent / "python-wasi.zip"
        self.limits = limits
        self._lock = threading.RLock()
        self._active = 0

    def available(self) -> bool:
        return (self.wasmtime.is_file() and self.python_wasm.is_file() and self.python_archive.is_file()
                and _sha(self.wasmtime) == WASMTIME_SHA256
                and _sha(self.python_wasm) == PYTHON_WASM_SHA256
                and _sha(self.python_archive) == PYTHON_ARCHIVE_SHA256)

    def start(self, files: dict[str, bytes], entry: str, execution_id: str) -> "RunningProgram":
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
            command = [str(self.wasmtime), "run",
                       "-W", f"max-memory-size={self.limits.wasm_memory_bytes}",
                       "-W", f"fuel={self.limits.fuel}",
                       "-W", f"timeout={int(self.limits.wall_seconds * 1000)}ms",
                       "-W", "max-instances=1", "-W", "max-memories=1",
                       "-S", "inherit-env=n", "-S", "inherit-network=n",
                       "-S", "tcp=n", "-S", "udp=n", "-S", "http=n",
                       "-S", "nn=n", "-S", "max-io-size=262144",
                       "-S", "cwd=/sandbox/work", "--dir", f"{stage}::/sandbox",
                       "--env", "PYTHONHOME=/sandbox", str(self.python_wasm),
                       "-u", "-c", _BOOT, f"/sandbox/work/{entry}", token]
            # The trusted native runtime receives only a small, explicit environment.
            env = {"SystemRoot": os.environ.get("SystemRoot", r"C:\Windows"),
                   "WINDIR": os.environ.get("WINDIR", r"C:\Windows")}
            if os.name != "nt":
                env = {"PATH": "/usr/bin:/bin"}
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            if os.name == "nt":
                from .win_job import WindowsJob
                job = WindowsJob(self.limits.host_process_bytes)
            process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, cwd=stage, env=env,
                                       creationflags=flags)
            if job:
                job.assign(process)
            return RunningProgram(process, stage, token, self.limits, execution_id, self._release, job)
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
                 execution_id: str, on_close, job):
        self.process, self.stage, self.token, self.limits = process, stage, token, limits
        self.execution_id = execution_id
        self.on_close = on_close
        self.job = job
        self.closed = False
        self.started = time.monotonic()
        self.last_input = self.started
        self.lock = threading.RLock()
        self.condition = threading.Condition(self.lock)
        self.events: list[dict] = []
        self.output_size = 0
        self.cursor = 0
        self.waiting = False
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
        while not self.closed and self.process.poll() is None:
            if self._stage_storage_exceeded():
                self.terminate("storage_limit")
                return
            self.poll()
            time.sleep(.05)

    def _stage_storage_exceeded(self) -> bool:
        """Stop a live worker once its disposable project exceeds its grant."""
        pending = [self.stage / "work"]
        nodes = files = total = 0
        try:
            while pending:
                with os.scandir(pending.pop()) as entries:
                    for item in entries:
                        nodes += 1
                        if nodes > self.limits.file_count * 4 or item.is_symlink():
                            return True
                        if item.is_dir(follow_symlinks=False):
                            pending.append(item.path)
                        elif item.is_file(follow_symlinks=False):
                            files += 1
                            size = item.stat(follow_symlinks=False).st_size
                            total += size
                            if (files > self.limits.file_count or size > self.limits.file_bytes
                                    or total > self.limits.storage_bytes):
                                return True
                        else:
                            return True
        except FileNotFoundError:
            # The guest may replace a file or directory during this scan.
            return False
        except OSError:
            return True
        return False

    def _emit(self, stream: str, chunk: bytes):
        if not chunk:
            return
        with self.condition:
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
            if line == ("\x1eYGG_WAIT:" + self.token).encode():
                with self.condition:
                    self.waiting = True
                    self.last_input = time.monotonic()
                    self.condition.notify_all()
            elif line == ("\x1eYGG_RESUME:" + self.token).encode():
                with self.condition:
                    self.waiting = False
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
            if self.process.poll() is not None or self.termination:
                raise ValueError("Execution is no longer accepting input")
            self.process.stdin.write((value.rstrip("\r\n") + "\n").encode("utf-8"))
            self.process.stdin.flush()
            self.last_input = time.monotonic()
            self.waiting = False

    def poll(self) -> str:
        with self.condition:
            code = self.process.poll()
            if code is not None:
                if self.termination:
                    return self.termination
                if code == 0:
                    return "completed"
                stderr = "".join(event["text"] for event in self.events if event["stream"] == "stderr")
                if "all fuel consumed" in stderr or "epoch deadline" in stderr:
                    return "execution_timeout"
                if ("MemoryError" in stderr or "out of memory" in stderr.lower()
                        or ("memory" in stderr.lower() and ("limit" in stderr.lower() or "grow" in stderr.lower()))):
                    return "memory_limit"
                return "runtime_error"
            now = time.monotonic()
            if now - self.started > self.limits.wall_seconds + 2:
                self.termination = "execution_timeout"
                self.process.kill()
                self.process.wait(timeout=3)
                return self.termination
            if self.waiting and now - self.last_input > self.limits.idle_seconds:
                self.termination = "execution_timeout"
                self.process.kill()
                self.process.wait(timeout=3)
                return self.termination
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
        result = {"elapsed_seconds": round(time.monotonic() - self.started, 3),
                  "output_bytes": self.output_size,
                  "wasm_memory_limit_bytes": self.limits.wasm_memory_bytes,
                  "host_process_limit_bytes": self.limits.host_process_bytes if os.name == "nt" else None,
                  "fuel_limit": self.limits.fuel}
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
        self.on_close()
