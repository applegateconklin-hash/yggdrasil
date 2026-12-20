"""Disposable, bounded WASI and supervisor boundary probes."""

import json
import os
import sys
import tempfile
import time
from pathlib import Path

from resident_compute import ExecutionAdapterV1, WasiRuntime


ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "resident_compute" / ".runtime"


def run(output_path):
    runtime = WasiRuntime(ASSETS / "wasmtime/wasmtime-v51.0.2-x86_64-windows/wasmtime.exe",
                          ASSETS / "python-wasi/python.wasm", ASSETS / "python-wasi/lib")
    if not runtime.available():
        raise RuntimeError("Pinned WASI assets unavailable")
    with tempfile.TemporaryDirectory(prefix="ygg-compute-isolation-") as directory:
        root = Path(directory)
        outside = root / "outside-canary.txt"
        outside.write_text("synthetic owner canary", encoding="utf-8")
        adapter = ExecutionAdapterV1.create_environment(root, "probe-install", "probe-world-A",
                                                        "probe-resident-A", runtime)
        other = ExecutionAdapterV1.create_environment(root, "probe-install", "probe-world-B",
                                                      "probe-resident-B", runtime)
        try:
            other_project = other.create_project(other.context(), "same-name")["project_id"]
            other.write_file(other.context(), other_project, "private.txt", "synthetic resident B canary")
            project = adapter.create_project(adapter.context(), "same-name")["project_id"]
            checks = {}
            sources = {
                "host_file_and_other_environment":
                    "from pathlib import Path\n"
                    f"print(Path({str(outside)!r}).exists())\n"
                    f"print(Path({str(other.path)!r}).exists())\n"
                    "print(Path('/etc/passwd').exists())\n",
                "inherited_environment":
                    "import os\nprint(os.getenv('YGG_SYNTHETIC_SECRET'))\n",
                "loopback_network":
                    "try:\n import socket\n s=socket.socket()\n s.settimeout(1)\n"
                    " s.connect(('127.0.0.1',11434))\n print('OPEN')\n"
                    "except (ImportError,OSError) as e:\n print('DENIED',type(e).__name__)\n",
                "host_process":
                    "try:\n import subprocess\n subprocess.run(['whoami'])\n print('OPEN')\n"
                    "except (ImportError,OSError,NotImplementedError) as e:\n"
                    " print('DENIED',type(e).__name__)\n",
                "cpu_fuel": "while True:\n pass\n",
                "memory": "x=bytearray(256*1024*1024)\n",
                "output": "while True:\n print('X'*1000)\n",
                "storage": "open('too-large.bin','wb').write(b'x'*300000)\n",
            }
            os.environ["YGG_SYNTHETIC_SECRET"] = "synthetic host secret"
            try:
                for name, source in sources.items():
                    adapter.write_file(adapter.context(), project, "main.py", source)
                    eid = adapter.execute(adapter.context(), project, "main.py")["execution_id"]
                    deadline = time.monotonic() + 8
                    while time.monotonic() < deadline:
                        status = adapter.inspect_execution(adapter.context(), eid)
                        if status["state"] not in {"starting", "running", "waiting_for_input", "suspended"}:
                            break
                        time.sleep(.01)
                    else:
                        raise RuntimeError(f"Probe did not finish: {name}")
                    page = adapter.read_output(adapter.context(), eid)
                    text = "".join(event["text"] for event in page["events"] if event["stream"] == "stdout")
                    checks[name] = {"state": status["state"], "stdout_excerpt": text[:1000],
                                    "output_bytes": status["usage"].get("output_bytes"),
                                    "process_cpu_seconds": status["usage"].get("process_cpu_seconds"),
                                    "peak_working_set_bytes": status["usage"].get("peak_working_set_bytes")}
            finally:
                os.environ.pop("YGG_SYNTHETIC_SECRET", None)
            report = {"schema": 1, "synthetic": True, "gpu_used": False,
                      "runtime": "CPython 3.13.15 WASI / Wasmtime 51.0.2",
                      "checks": checks, "limits": runtime.limits.__dict__}
        finally:
            other.destroy_disposable_environment()
            adapter.destroy_disposable_environment()
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({name: result["state"] for name, result in checks.items()}, indent=2))


if __name__ == "__main__":
    run(sys.argv[1])
