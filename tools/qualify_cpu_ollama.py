"""Run real V1 qualification with a separately owned CPU-only Ollama on Windows."""

import argparse
from contextlib import contextmanager
import ctypes as ct
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.error import URLError

from tools.release_switch_qualify import port
from tools.smoke import command, request
from yggdrasil.desktop import installed_ollama
from yggdrasil.inference import InferenceError, Ollama, has_local_weights
from yggdrasil.server import world_key

MODEL = "qwen3.8:27b"
CPU_LIMIT_PERCENT = 15
CPU_THREADS = 4
DECISION_TIMEOUT = 240
MEMORY_LIMIT_GIB = 32
GIB = 1024 ** 3


class JobLimits(ct.Structure):
    _fields_ = [
        ("process_time", ct.c_int64), ("job_time", ct.c_int64), ("flags", wintypes.DWORD),
        ("minimum_working_set", ct.c_size_t), ("maximum_working_set", ct.c_size_t),
        ("active_process_limit", wintypes.DWORD), ("affinity", ct.c_size_t),
        ("priority_class", wintypes.DWORD), ("scheduling_class", wintypes.DWORD),
    ]


class ExtendedLimits(ct.Structure):
    _fields_ = [
        ("basic", JobLimits), ("io_counters", ct.c_uint64 * 6),
        ("process_memory", ct.c_size_t), ("job_memory", ct.c_size_t),
        ("peak_process_memory", ct.c_size_t), ("peak_job_memory", ct.c_size_t),
    ]


class CpuRate(ct.Structure):
    _fields_ = [("flags", wintypes.DWORD), ("rate", wintypes.DWORD)]


class MemoryStatus(ct.Structure):
    _fields_ = [
        ("length", wintypes.DWORD), ("load", wintypes.DWORD), ("total", ct.c_uint64),
        ("available", ct.c_uint64), ("other_totals", ct.c_uint64 * 5),
    ]


def checked(result):
    if not result:
        raise ct.WinError(ct.get_last_error())


class QualificationJob:
    def __init__(self, cpu_limit_percent=CPU_LIMIT_PERCENT):
        self.cpu_limit_percent = cpu_limit_percent

    def __enter__(self):
        api = self.api = ct.WinDLL("kernel32", use_last_error=True)
        api.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
        api.CreateJobObjectW.restype = wintypes.HANDLE
        api.SetInformationJobObject.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD)
        api.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        api.CloseHandle.argtypes = (wintypes.HANDLE,)
        api.GlobalMemoryStatusEx.argtypes = (ct.POINTER(MemoryStatus),)
        self.handle = api.CreateJobObjectW(None, None)
        checked(self.handle)
        limits = ExtendedLimits()
        limits.basic.flags = 0x2000 | 0x200  # Terminate on job close and enforce job memory.
        limits.job_memory = MEMORY_LIMIT_GIB * GIB
        try:
            checked(api.SetInformationJobObject(self.handle, 9, ct.byref(limits), ct.sizeof(limits)))
            if self.cpu_limit_percent is not None:
                cpu = CpuRate(0x1 | 0x4, self.cpu_limit_percent * 100)
                checked(api.SetInformationJobObject(self.handle, 15, ct.byref(cpu), ct.sizeof(cpu)))
        except BaseException:
            api.CloseHandle(self.handle)
            raise
        return self

    def __exit__(self, *_):
        self.api.CloseHandle(self.handle)

    def launch(self, argv, output, *, env=None, cwd=None):
        process = subprocess.Popen([str(arg) for arg in argv], stdout=output, stderr=subprocess.STDOUT,
                                   env=env, cwd=cwd,
                                   creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        try:
            checked(self.api.AssignProcessToJobObject(self.handle, int(process._handle)))
        except BaseException:
            process.terminate()
            process.wait(timeout=5)
            raise
        return process

    def available_memory_gib(self):
        memory = MemoryStatus()
        memory.length = ct.sizeof(memory)
        checked(self.api.GlobalMemoryStatusEx(ct.byref(memory)))
        return round(memory.available / GIB, 2)


def own_listener(process, listen_port):
    output = subprocess.run(["netstat.exe", "-ano", "-p", "tcp"], capture_output=True, text=True,
                            timeout=8, creationflags=subprocess.CREATE_NO_WINDOW, check=True).stdout
    address = f"127.0.0.1:{listen_port}"
    return any(len(parts) == 5 and parts[1] == address and parts[3:] == ["LISTENING", str(process.pid)]
               for line in output.splitlines() if (parts := line.split()))


def cpu_ollama(job, root, listen_port):
    return isolated_ollama(job, root, listen_port, cpu_only=True)


def reported_compute_devices(log_path, process, *, timeout=18):
    """Wait for Ollama's device report, which follows HTTP listener readiness."""
    deadline = time.monotonic() + timeout
    while True:
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        devices = [line for line in lines if 'msg="inference compute"' in line]
        if devices or time.monotonic() >= deadline:
            return devices
        if process.poll() is not None:
            raise RuntimeError("Isolated Ollama exited before reporting compute devices.")
        time.sleep(.25)


def reports_library(devices, library):
    return any(re.search(rf"\blibrary={re.escape(library)}\b", line, re.IGNORECASE)
               for line in devices)


@contextmanager
def isolated_ollama(job, root, listen_port, *, cpu_only, model=MODEL, env_overrides=None):
    binary = installed_ollama()
    if not binary:
        raise RuntimeError("The installed Ollama executable was not found.")
    temporary = root / "ollama-tmp"
    temporary.mkdir()
    env = os.environ | {
        "OLLAMA_HOST": f"127.0.0.1:{listen_port}", "OLLAMA_NO_CLOUD": "1", "OLLAMA_NOPRUNE": "1",
        "OLLAMA_NOHISTORY": "1", "OLLAMA_NUM_PARALLEL": "1", "OLLAMA_MAX_LOADED_MODELS": "1",
        "OLLAMA_KEEP_ALIVE": "2m", "OLLAMA_TMPDIR": str(temporary),
        "HTTP_PROXY": "", "HTTPS_PROXY": "", "ALL_PROXY": "",
    }
    if cpu_only:
        env.update({"CUDA_VISIBLE_DEVICES": "-1", "GGML_VK_VISIBLE_DEVICES": "-1", "OLLAMA_VULKAN": "0",
                    "HIP_VISIBLE_DEVICES": "-1", "ROCR_VISIBLE_DEVICES": "-1", "OLLAMA_IGPU_ENABLE": "0"})
    if env_overrides:
        allowed = {"OLLAMA_FLASH_ATTENTION", "OLLAMA_KV_CACHE_TYPE", "OLLAMA_NUM_PARALLEL"}
        if set(env_overrides) - allowed:
            raise ValueError("Unsupported isolated Ollama environment override.")
        env.update(env_overrides)
    log_path = root / "ollama.log"
    with log_path.open("wb") as log:
        process = job.launch([binary, "serve"], log, env=env, cwd=root)
        client = Ollama(listen_port)
        deadline = time.monotonic() + 22
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"Isolated Ollama exited during startup with status {process.returncode}.")
            try:
                version = client.request("/api/version", timeout=1)["version"]
                break
            except InferenceError:
                time.sleep(.25)
        else:
            raise RuntimeError("The isolated Ollama endpoint did not become ready.")
        if not own_listener(process, listen_port):
            raise RuntimeError("The responding loopback endpoint is not the owned Ollama process.")
        devices = reported_compute_devices(log_path, process)
        if cpu_only and (not devices or any(not reports_library([line], "cpu") for line in devices)):
            raise RuntimeError("Isolated Ollama did not confirm CPU-only devices.")
        if not cpu_only and not reports_library(devices, "cuda"):
            raise RuntimeError("Isolated Ollama did not report the approved NVIDIA CUDA device.")
        if model not in client.status(refresh=True)["models"] or not has_local_weights(
                client.request("/api/show", {"model": model})):
            raise RuntimeError("The configured Qwen model is unavailable as an installed local model.")
        yield client, process, version


def observational_sample(job, provider, owner_pid):
    memory = job.available_memory_gib()
    models = provider.request("/api/ps", timeout=3)["models"]
    if memory < 24:
        raise RuntimeError("Available host memory fell below the qualification floor.")
    if len(models) > 1 or any(item.get("size_vram") != 0 for item in models):
        raise RuntimeError("The qualification provider exceeded its single-model CPU-only boundary.")
    try:
        original = request(8765, "/api/ready")
    except (URLError, TimeoutError, ConnectionError):
        original = {}
    return {"available_memory_gib": memory,
            "model_residency": [{"model": item["model"], "size_vram_bytes": item["size_vram"]} for item in models],
            "genesis_ready_on_original_process": original.get("pid") == owner_pid and bool(original.get("ready"))}


def run_qualification(job, provider, service, provider_port, app_port, args, root, owner_pid):
    stage = root / args.phase
    module = "tools.smoke" if args.phase == "endurance" else "tools.live_qualify"
    flags = ["--seconds", str(args.seconds)] if args.phase == "endurance" else ["--browser"]
    if args.endurance_directory:
        flags.extend(["--endurance-directory", args.endurance_directory.resolve()])
    argv = [sys.executable, "-m", module, "--output", stage, "--port", app_port, "--ollama-port", provider_port,
            "--cpu-threads", CPU_THREADS, "--decision-timeout", DECISION_TIMEOUT, *flags]
    ceiling = args.seconds + 180 if args.phase == "endurance" else 1800
    with (root / "runner.log").open("wb") as log, (root / "isolation-samples.jsonl").open("w", encoding="utf-8") as samples:
        driver = job.launch(argv, log)
        began = time.monotonic()
        try:
            while driver.poll() is None:
                elapsed = time.monotonic() - began
                if elapsed > ceiling or service.poll() is not None:
                    raise RuntimeError("The qualification exceeded its deadline or lost its isolated provider.")
                sample = observational_sample(job, provider, owner_pid)
                sample["elapsed_seconds"] = round(elapsed, 3)
                print(json.dumps(sample), file=samples, flush=True)
                try:
                    driver.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    pass
            sample = observational_sample(job, provider, owner_pid)
            sample["elapsed_seconds"] = round(time.monotonic() - began, 3)
            print(json.dumps(sample), file=samples, flush=True)
            return driver.returncode
        finally:
            if driver.poll() is None:
                profile = stage / "profile" if args.endurance_directory else stage
                world = profile / "world.sqlite3"
                try:
                    ready = request(app_port, "/api/ready")
                    if (ready.get("application") == "YGGDRASIL" and ready["world"] == world_key(world)
                            and ready["ollama_port"] == provider_port):
                        request(app_port, "/api/admin/shutdown", {})
                        driver.wait(timeout=15)
                except (URLError, TimeoutError, ConnectionError, subprocess.TimeoutExpired):
                    pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New private qualification directory.")
    parser.add_argument("phase", choices=("endurance", "directed"))
    parser.add_argument("--seconds", type=int, default=1800, help="Requested endurance measurement in seconds.")
    parser.add_argument("--endurance-directory", type=Path, help="Clone this completed run for the directed phase.")
    args = parser.parse_args()
    if os.name != "nt" or not 30 <= args.seconds <= 7200:
        parser.error("This qualifier requires Windows and a 30–7200 second endurance measurement.")
    if args.endurance_directory and args.phase != "directed":
        parser.error("Use an endurance directory only for directed qualification.")
    root = args.output.resolve()
    root.mkdir(parents=True)
    if command(["git", "status", "--porcelain"]):
        raise RuntimeError("Freeze a clean source revision before running real inference qualification.")
    owner = request(8765, "/api/ready")
    if owner.get("application") != "YGGDRASIL" or not owner.get("ready"):
        raise RuntimeError("The installed world must be reachable before this concurrent CPU qualification.")
    host_port, app_port = port(), port()
    if host_port == app_port or {host_port, app_port} & {8765, 11434}:
        raise RuntimeError("Could not obtain two private fixture ports.")
    report = {"source_commit": command(["git", "rev-parse", "HEAD"]), "phase": args.phase,
              "qualification_hardware": "CPU only, separate Ollama loopback process",
              "cpu_limit_percent": CPU_LIMIT_PERCENT, "commit_limit_gib": MEMORY_LIMIT_GIB,
              "cpu_inference_threads": CPU_THREADS, "decision_timeout_seconds": DECISION_TIMEOUT}
    try:
        with QualificationJob() as job:
            report["available_gib_at_start"] = job.available_memory_gib()
            if report["available_gib_at_start"] < 52:
                raise RuntimeError("Insufficient host memory for a separate local model.")
            with cpu_ollama(job, root, host_port) as (provider, service, version):
                report["ollama_version"] = version
                report["owned_cpu_only_endpoint_verified"] = True
                print(f"Starting the {args.phase} trial on the verified CPU-only endpoint.", flush=True)
                report["runner_exit_code"] = run_qualification(job, provider, service, host_port, app_port,
                                                               args, root, owner["pid"])
        service.wait(timeout=10)
        report["qualification_endpoint_exited"] = service.poll() is not None
        if report.get("runner_exit_code"):
            raise RuntimeError("The qualification runner reported an incomplete or failed trial.")
    except (RuntimeError, OSError, subprocess.SubprocessError, InferenceError) as exc:
        report["error"] = str(exc)
        raise
    finally:
        (root / "supervisor.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
