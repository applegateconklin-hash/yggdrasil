"""Start or reconnect to the standalone local WATCHTOWER Test Lab."""

import ctypes
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen
import webbrowser


PROJECT = Path(__file__).resolve().parents[1]
API_VERSION = 3  # Match yggdrasil.test_lab.TEST_LAB_API_VERSION and the standalone browser.
PORT = 18765
OLLAMA_PORT = 18766
ORIGIN = f"http://127.0.0.1:{PORT}"
WINDOWS_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
WINDOWS_DETACHED = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
WINDOWS_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def notify(text, title="YGGDRASIL WATCHTOWER Test Lab"):
    if os.name == "nt":
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x10)


def ready():
    try:
        with urlopen(ORIGIN + "/api/test-lab/ready", timeout=1.2) as response:
            body = json.loads(response.read(4096))
        if not (body.get("ready") is True and body.get("mode") == "standalone-test-lab"
                and body.get("api_version") == API_VERSION):
            return False
        # An already-running backend may have loaded its route table before a
        # frontend update. The JSON identity alone cannot detect that state.
        with urlopen(ORIGIN + "/test-lab-console.js", timeout=1.2) as response:
            return (response.status == 200 and
                    response.headers.get_content_type() == "text/javascript")
    except (OSError, ValueError, URLError):
        return False


def main():
    open_window = "--no-open" not in sys.argv[1:]
    if ready():
        if open_window:
            webbrowser.open(ORIGIN)
        return 0
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", PORT))
        except OSError:
            # A concurrently started standalone instance may have bound the port
            # before its readiness endpoint became available. Give it a bounded
            # chance to become ready before diagnosing an unrelated port owner.
            for _ in range(20):
                if ready():
                    if open_window:
                        webbrowser.open(ORIGIN)
                    return 0
                time.sleep(.1)
            notify(f"Port {PORT} is occupied by a Test Lab backend that is unavailable or has an older API. "
                   "If no experiment worker is active, stop that backend from its local Test Lab controls, "
                   "then reopen this launcher. Otherwise wait for the worker to finish. "
                   "If the port belongs to another service, inspect its owner before changing PORT.")
            return 1

    local = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "YGGDRASIL" / "TestLab"
    data = local / "data"
    data.mkdir(parents=True, exist_ok=True)
    logs = local / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log_path = logs / "backend.log"
    flags = WINDOWS_DETACHED | WINDOWS_NEW_PROCESS_GROUP | WINDOWS_NO_WINDOW
    with log_path.open("ab", buffering=0) as output:
        subprocess.Popen([sys.executable, "-m", "yggdrasil", "--test-lab-only",
                          "--data", str(data / "lab.sqlite3"), "--port", str(PORT),
                          "--ollama-port", str(OLLAMA_PORT)], cwd=PROJECT,
                         stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                         creationflags=flags, close_fds=True)
    for _ in range(100):
        if ready():
            if open_window:
                webbrowser.open(ORIGIN)
            return 0
        time.sleep(.1)
    try:
        detail = "\n".join(log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-12:])
    except OSError:
        detail = "The backend did not create its diagnostic log."
    notify(f"Standalone Test Lab did not become ready.\n\nLog: {log_path}\n\n{detail}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
