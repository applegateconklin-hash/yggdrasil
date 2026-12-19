"""One-click Windows entry point for an empty or selected World Laboratory."""

import ctypes
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

from yggdrasil.server import DESKTOP_PROTOCOL, world_key
from yggdrasil.world_manager import selected_world


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "world.sqlite3"
PORT = 8765
OLLAMA_PORT = 11434
ORIGIN = f"http://127.0.0.1:{PORT}"
FLAGS = (getattr(subprocess, "DETACHED_PROCESS", 0x8)
         | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)
         | getattr(subprocess, "CREATE_NO_WINDOW", 0x8000000))


def alert(message):
    ctypes.windll.user32.MessageBoxW(None, message, "YGGDRASIL World Laboratory", 0x10)


def ready():
    try:
        with urlopen(ORIGIN + "/api/ready", timeout=1.2) as response:
            state = json.load(response)
        if state.get("application") != "YGGDRASIL" or state.get("desktop_protocol") != DESKTOP_PROTOCOL:
            return False
        if state.get("ollama_port") != OLLAMA_PORT or state.get("ready") is not True:
            return False
        selected, identifier = selected_world(DATA)
        if identifier is None:
            return state.get("world") is None and state.get("world_id") is None
        return state.get("world") == world_key(selected) and state.get("world_id") == identifier
    except (OSError, ValueError, KeyError, RuntimeError):
        return False


def chrome():
    options = [Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe",
               Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe"]
    return next((path for path in options if path.is_file()), None)


def open_window():
    binary = chrome()
    if binary is None:
        raise RuntimeError("Google Chrome is unavailable. Open http://127.0.0.1:8765 in a local browser.")
    subprocess.Popen([str(binary), "--app=" + ORIGIN], cwd=ROOT,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, close_fds=True)


def main():
    try:
        if ready():
            open_window()
            return 0
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", PORT))
            except OSError as exc:
                raise RuntimeError("Port 8765 is occupied by another service or YGGDRASIL world. "
                                   "Stop it from its own controls, then reopen World Laboratory.") from exc
        DATA.parent.mkdir(parents=True, exist_ok=True)
        log = DATA.parent / "world-lab-launch.log"
        with log.open("ab", buffering=0) as output:
            process = subprocess.Popen([sys.executable, "-m", "yggdrasil", "--empty-world-lab",
                                        "--data", str(DATA), "--port", str(PORT),
                                        "--ollama-port", str(OLLAMA_PORT)], cwd=ROOT,
                                       stdin=subprocess.DEVNULL, stdout=output,
                                       stderr=subprocess.STDOUT, close_fds=True,
                                       creationflags=FLAGS)
        for _ in range(100):
            if ready():
                open_window()
                return 0
            if process.poll() is not None:
                break
            time.sleep(.1)
        raise RuntimeError(f"World Laboratory did not become ready. Check {log} for details.")
    except Exception as exc:
        alert(str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
