"""Exercise an empty disposable World Laboratory through installed Chrome."""

from contextlib import closing
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from tools.local_api import local_request


def port():
    with closing(socket.socket()) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main():
    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=False)
    chrome = next((item for item in [
        Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
    ] if item.is_file()), None)
    if chrome is None:
        raise RuntimeError("Installed Chrome is unavailable.")
    with TemporaryDirectory() as folder:
        data = Path(folder) / "world.sqlite3"
        web_port, ollama_port = port(), port()
        origin = f"http://127.0.0.1:{web_port}"
        with (output / "server.log").open("w", encoding="utf-8") as log:
            process = subprocess.Popen([sys.executable, "-m", "yggdrasil", "--empty-world-lab",
                "--data", str(data), "--port", str(web_port), "--ollama-port", str(ollama_port),
                "--no-open"], stdout=log, stderr=subprocess.STDOUT)
            try:
                ready = None
                for _ in range(100):
                    if process.poll() is not None:
                        raise RuntimeError("Disposable backend exited before readiness.")
                    try:
                        ready = local_request(origin, "/api/ready")
                        if ready.get("ready"):
                            break
                    except Exception:
                        pass
                    time.sleep(.1)
                if not ready or not ready.get("ready"):
                    raise RuntimeError("Disposable backend readiness timed out.")
                subprocess.run(["node", "tools/empty_world_browser_qualify.mjs", origin,
                                str(output.resolve()), str(chrome)], check=True)
                state = local_request(origin, "/api/world-manager")
                assert len(state["worlds"]) == 1 and state["worlds"][0]["classification"] == "test"
                assert state["worlds"][0]["resident"] is None
                local_request(origin, "/api/admin/shutdown", {})
                process.wait(timeout=10)
                assert process.returncode == 0
                (output / "backend-report.json").write_text(json.dumps({
                    "browser": "installed Chrome headless", "resident": None,
                    "worlds": 1, "classification": "test", "graceful_exit": True,
                    "production_world_touched": False}, indent=2), encoding="utf-8")
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=5)


if __name__ == "__main__":
    main()
