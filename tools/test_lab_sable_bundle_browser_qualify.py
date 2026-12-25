"""Qualify sealed Sable bundle import/save in an isolated standalone browser."""

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from tools.local_api import local_request


SUMMARY_SHA256 = "eb81fabbdf693263ed29246d21db2de4f6a3d33cc3166e045d2bb5440507f54d"
REQUESTS_SHA256 = "f6a601771e452e2a20d95bb8f17d5e9c1893e689f49108548edf192b03cdfa09"


def free_port():
    with closing(socket.socket()) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Usage: python tools/test_lab_sable_bundle_browser_qualify.py BUNDLE_DIR OUTPUT_DIR")
    bundle = Path(sys.argv[1]).resolve(strict=True)
    output = Path(sys.argv[2]).resolve()
    if output.exists():
        raise RuntimeError("Refusing to overwrite existing browser evidence.")
    output.mkdir(parents=True)
    summary = bundle / "public-summary.json"
    requests = bundle / "private-matched-requests.jsonl"
    if (hashlib.sha256(summary.read_bytes()).hexdigest() != SUMMARY_SHA256 or
            hashlib.sha256(requests.read_bytes()).hexdigest() != REQUESTS_SHA256):
        raise RuntimeError("Input bundle hashes do not match the reviewed offline preparation.")
    chrome = next((item for item in [
        Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
    ] if item.is_file()), None)
    if chrome is None:
        raise RuntimeError("Installed Chrome is unavailable.")
    port, ollama_port = free_port(), free_port()
    origin = f"http://127.0.0.1:{port}"
    with TemporaryDirectory(prefix="ygg-sable-lab-browser-") as folder:
        data = Path(folder) / "lab.sqlite3"
        log_path = output / "server.log"
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen([
                sys.executable, "-m", "yggdrasil", "--test-lab-only", "--no-open",
                "--data", str(data), "--port", str(port), "--ollama-port", str(ollama_port)],
                stdout=log, stderr=subprocess.STDOUT,
                env=os.environ | {"YGG_TEST_LAB_MOCK": "1"})
            try:
                ready = False
                for _ in range(100):
                    if process.poll() is not None:
                        raise RuntimeError("Disposable standalone Test Lab exited before readiness.")
                    try:
                        ready = local_request(origin, "/api/test-lab/ready").get("mode") == "standalone-test-lab"
                        if ready:
                            break
                    except Exception:
                        pass
                    time.sleep(.1)
                if not ready:
                    raise RuntimeError("Disposable standalone Test Lab readiness timed out.")
                subprocess.run(["node", "tools/test_lab_sable_bundle_browser.mjs", origin,
                                str(output.resolve()), str(chrome), str(summary), str(requests)], check=True)
                configs = local_request(origin, "/api/test-lab/configs")["configs"]
                if len(configs) != 1 or configs[0].get("sable_bundle_id") is None:
                    raise RuntimeError("Browser save did not persist the sealed Sable configuration.")
                local_request(origin, "/api/test-lab/shutdown", {})
                process.wait(timeout=10)
                if process.returncode != 0:
                    raise RuntimeError(f"Disposable standalone Test Lab shutdown returned {process.returncode}.")
                (output / "backend-report.json").write_text(json.dumps({
                    "api_version": 4, "saved_configs": 1, "worlds_loaded": 0,
                    "gpu_inference": False, "readiness_or_gpu_preflight_called": False,
                    "graceful_exit": True,
                    "bundle_id": configs[0]["sable_bundle_id"]}, indent=2), encoding="utf-8")
            finally:
                if process.poll() is None:
                    local_request(origin, "/api/test-lab/shutdown", {})
                    process.wait(timeout=10)


if __name__ == "__main__":
    main()
