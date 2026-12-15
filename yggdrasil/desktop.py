"""Windows shortcut setup and detached startup for the existing YGGDRASIL backend."""

import argparse
import ctypes
import http.client
import json
import logging
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path
from uuid import UUID

from .migrations import CURRENT_VERSION, valid_world_id
from .inference import InferenceError, Ollama, has_local_weights
from .server import DEFAULT_OLLAMA_PORT, DEFAULT_PORT, DEFAULT_WORLD, DESKTOP_PROTOCOL, PROJECT, world_key
from .world_manager import selected_world
from .store import FileLease

from .watchtower import safe_origin

LOG = logging.getLogger("yggdrasil.desktop")
DESKTOP_DATA = PROJECT / "data" / "desktop"
CONFIG_FILE = PROJECT / "data" / "desktop.json"
ENTRY_POINT = PROJECT / "Launch-Yggdrasil.pyw"
ICON = PROJECT / "web" / "yggdrasil.ico"
SHORTCUT_DESCRIPTION = "Launch the local YGGDRASIL world."
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
BACKGROUND = CREATE_NO_WINDOW | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)


class StartupError(RuntimeError):
    """An actionable error for the owner."""


@dataclass(frozen=True)
class Settings:
    port: int = DEFAULT_PORT
    ollama_port: int = DEFAULT_OLLAMA_PORT
    world: Path = DEFAULT_WORLD
    start_ollama: bool = True
    world_id: str | None = None
    watchtower_origin: str | None = None
    watchtower_port: int = 8777
    watchtower_control_port: int | None = None

    @property
    def runtime(self):
        if self.world == DEFAULT_WORLD:
            return DESKTOP_DATA
        return DESKTOP_DATA / world_key(self.world)[:16]

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}/"


def load_settings(path, *, optional=False):
    path = Path(path)
    if optional and not path.exists():
        return Settings()
    try:
        with path.open(encoding="utf-8-sig") as handle:
            values = json.load(handle)
    except (OSError, ValueError) as exc:
        raise StartupError(f"Could not read the desktop configuration at {path}.\n{exc}") from exc
    if not isinstance(values, dict) or values.keys() - {"port", "ollama_port", "world", "start_ollama", "world_id",
                                                       "watchtower_origin", "watchtower_port", "watchtower_control_port"}:
        raise StartupError("Desktop configuration includes an unsupported field. See docs/desktop.md.")
    port = values.get("port", DEFAULT_PORT)
    ollama_port = values.get("ollama_port", DEFAULT_OLLAMA_PORT)
    if any(type(value) is not int or not 1 <= value <= 65535 for value in (port, ollama_port)):
        raise StartupError("Desktop port and Ollama port must be integers between 1 and 65535.")
    if port == ollama_port:
        raise StartupError("The desktop port and Ollama port must be different.")
    world = values.get("world", str(DEFAULT_WORLD))
    start = values.get("start_ollama", ollama_port == DEFAULT_OLLAMA_PORT)
    if not isinstance(world, str) or not world.strip() or "\0" in world or type(start) is not bool:
        raise StartupError("Desktop world must be a database path and start_ollama must be true or false.")
    world_id = values.get("world_id")
    if world_id is not None and not valid_world_id(world_id):
        raise StartupError("world_id must contain 32 lowercase hexadecimal characters.")
    watchtower = values.get("watchtower_origin")
    remote_port = values.get("watchtower_port", 8777)
    if watchtower is not None:
        try:
            if not isinstance(watchtower, str):
                raise ValueError("WATCHTOWER origin must be an HTTPS URL.")
            safe_origin(watchtower)
        except ValueError as exc:
            raise StartupError(str(exc)) from exc
        if type(remote_port) is not int or not 1 <= remote_port <= 65535 or remote_port in (port, ollama_port):
            raise StartupError("WATCHTOWER must use a separate loopback proxy port.")
    control = values.get("watchtower_control_port")
    if control is not None and (not watchtower or not world_id or type(control) is not int
                                or not 1 <= control <= 65535 or control in (port, ollama_port, remote_port)):
        raise StartupError("Phone world controls need a verified deployment, WATCHTOWER and a separate loopback port.")
    return Settings(port, ollama_port, (PROJECT / world).resolve(), start, world_id, watchtower, remote_port, control)


def executable(candidates):
    return next((Path(item) for item in candidates if item and Path(item).is_file()), None)


def installed_chrome():
    import winreg

    key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe"
    registered = []
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, key, access=winreg.KEY_READ | view) as app:
                    value, _ = winreg.QueryValueEx(app, "")
                    registered.append(os.path.expandvars(value).strip('"'))
            except OSError:
                continue
    guesses = [Path(os.environ[name]) / "Google" / "Chrome" / "Application" / "chrome.exe"
               for name in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA") if os.environ.get(name)]
    return executable([*registered, *guesses, shutil.which("chrome.exe")])


def installed_ollama():
    local = os.environ.get("LOCALAPPDATA")
    return executable([shutil.which("ollama.exe"),
                       Path(local) / "Programs" / "Ollama" / "ollama.exe" if local else None])


def installed_python(name):
    return executable([Path(sys._base_executable).with_name(name), Path(sys.executable).with_name(name)])


def windows_desktop():
    """Use FOLDERID_Desktop so folder redirection is honored."""
    guid = (ctypes.c_ubyte * 16).from_buffer_copy(UUID("B4BFCC3A-DB2C-424C-B029-7FE99A87C641").bytes_le)
    pointer = ctypes.c_void_p()
    shell = ctypes.windll.shell32.SHGetKnownFolderPath
    shell.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    shell.restype = ctypes.c_long
    result = shell(ctypes.byref(guid), 0, None, ctypes.byref(pointer))
    if result or not pointer.value:
        raise StartupError(f"Windows could not resolve the Desktop known folder (0x{result & 0xffffffff:08x}).")
    try:
        return Path(ctypes.wstring_at(pointer.value))
    finally:
        ctypes.windll.ole32.CoTaskMemFree(pointer)


def install_shortcut():
    desktop = windows_desktop()
    target = installed_python("pythonw.exe")
    if not desktop.is_dir() or not target or not ENTRY_POINT.is_file() or not ICON.is_file():
        raise StartupError("Shortcut installation needs the Windows Desktop, Pythonw, and the YGGDRASIL project files.")
    link = desktop / "YGGDRASIL.lnk"
    powershell = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    script = """
$ErrorActionPreference = 'Stop'
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($env:YGG_LINK)
if ((Test-Path -LiteralPath $env:YGG_LINK) -and $link.Description -ne $env:YGG_DESCRIPTION) {
    throw 'An unrelated YGGDRASIL.lnk already exists. Move it to a different name and retry.'
}
$link.TargetPath = $env:YGG_TARGET
$link.Arguments = $env:YGG_ARGUMENTS
$link.WorkingDirectory = $env:YGG_ROOT
$link.IconLocation = $env:YGG_ICON
$link.Description = $env:YGG_DESCRIPTION
$link.Save()
"""
    env = dict(os.environ, YGG_LINK=str(link), YGG_TARGET=str(target), YGG_ROOT=str(PROJECT),
               YGG_ARGUMENTS=subprocess.list2cmdline([str(ENTRY_POINT)]),
               YGG_ICON=f"{ICON},0", YGG_DESCRIPTION=SHORTCUT_DESCRIPTION)
    result = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", script],
                            env=env, capture_output=True, text=True, errors="replace",
                            creationflags=CREATE_NO_WINDOW, timeout=15)
    if result.returncode or not link.is_file():
        raise StartupError(f"Could not install the desktop shortcut.\n{result.stderr.strip()}")
    return link


def background_process(args, log_path, env=None):
    with log_path.open("ab") as handle:
        handle.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n".encode())
        handle.flush()
        offset = handle.tell()
        process = subprocess.Popen([str(arg) for arg in args], cwd=PROJECT, env=env,
                                   stdin=subprocess.DEVNULL, stdout=handle, stderr=subprocess.STDOUT,
                                   creationflags=BACKGROUND)
    return process, offset


def ollama_running(provider):
    try:
        version = provider.request("/api/version", timeout=1)
        return isinstance(version, dict) and isinstance(version.get("version"), str)
    except InferenceError:
        return False


def port_accepts_connections(port):
    with socket.socket() as client:
        client.settimeout(.5)
        return client.connect_ex(("127.0.0.1", port)) == 0


def ensure_ollama(settings):
    provider = Ollama(settings.ollama_port)
    if ollama_running(provider):
        LOG.info("Using the running Ollama endpoint on port %d.", settings.ollama_port)
        return provider, None
    if port_accepts_connections(settings.ollama_port):
        return provider, f"Port {settings.ollama_port} is accepting connections but did not identify as Ollama."
    if not settings.start_ollama:
        return provider, f"Start Ollama on port {settings.ollama_port}, then reopen YGGDRASIL."
    binary = installed_ollama()
    if not binary:
        return provider, "Ollama could not be found. Install or start the Windows Ollama application."
    log = settings.runtime / "ollama.log"
    env = dict(os.environ, OLLAMA_HOST=f"127.0.0.1:{settings.ollama_port}", OLLAMA_NO_CLOUD="1")
    try:
        process, _ = background_process([binary, "serve"], log, env)
    except OSError as exc:
        return provider, f"Could not start the installed Ollama application. {exc}"
    LOG.info("Started local Ollama PID %d on port %d.", process.pid, settings.ollama_port)
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if ollama_running(provider):
            return provider, None
        if process.poll() is not None:
            break
        time.sleep(.3)
    return provider, f"Ollama did not become ready. Review {log} or start Ollama and reopen YGGDRASIL."


def probe(settings):
    connection = http.client.HTTPConnection("127.0.0.1", settings.port, timeout=.7)
    try:
        try:
            # Windows can time out a loopback connect to an unused port before
            # reporting refusal. Only a timeout after connecting means a listener.
            connection.connect()
        except (ConnectionRefusedError, TimeoutError):
            return None
        connection.request("GET", "/api/ready")
        with connection.getresponse() as response:
            status = response.status
            raw = response.read(4096)
            if not raw and status in {200, 503}:
                return {"ready": False, "starting": True}
            result = json.loads(raw)
    except ConnectionRefusedError:
        return None
    except (TimeoutError, ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
        return {"ready": False, "starting": True}
    except (OSError, ValueError, http.client.HTTPException):
        result, status = None, None
    finally:
        connection.close()
    if (status in {200, 503} and isinstance(result, dict) and result.get("application") == "YGGDRASIL"
            and result.get("desktop_protocol") == DESKTOP_PROTOCOL):
        selected_path, selected_id = resolve_world(settings)
        if (result.get("world") != world_key(selected_path) or result.get("ollama_port") != settings.ollama_port):
            raise StartupError(f"Port {settings.port} is serving another YGGDRASIL world or Ollama endpoint. "
                               "Use that world's Administrator → Stop simulation or choose a different desktop port.")
        if (result.get("schema_version") != CURRENT_VERSION or not valid_world_id(result.get("world_id"))
                or (selected_id is not None and result["world_id"] != selected_id)):
            raise StartupError("The running backend reports an unexpected schema or world identity.")
        if (type(result.get("pid")) is int and result["pid"] > 0 and type(result.get("ready")) is bool
                and (not result["ready"] or status == 200 and isinstance(result.get("model"), str))):
            return result
    raise StartupError(f"Port {settings.port} is occupied by another program or an older YGGDRASIL backend. "
                       "Close the program using that port or set a different port in data\\desktop.json.")


def resolve_world(settings):
    try:
        return selected_world(settings.world, settings.world_id)
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        raise StartupError("The verified world selection is unavailable. Check the configured world registry.") from exc


def existing_backend(settings):
    deadline = time.monotonic() + 6
    while True:
        state = probe(settings)
        if state is None or state["ready"]:
            return state
        if time.monotonic() >= deadline:
            raise StartupError(f"Port {settings.port} is occupied but YGGDRASIL did not become ready. "
                               "If it was shutting down, wait for it to exit, then reopen the shortcut.")
        time.sleep(.25)


def start_backend(settings):
    python = installed_python("python.exe")
    if not python:
        raise StartupError("Python could not be found. Repair Python and run Install-Yggdrasil-Shortcut.cmd again.")
    log = settings.runtime / "backend.log"
    args = [python, "-m", "yggdrasil", "--port", settings.port, "--ollama-port",
            settings.ollama_port, "--data", settings.world, "--require-existing"]
    if settings.world_id is not None:
        args.extend(["--world-id", settings.world_id])
    if settings.watchtower_origin is not None:
        args.extend(["--watchtower-origin", settings.watchtower_origin, "--watchtower-port", settings.watchtower_port])
    if settings.watchtower_control_port is not None:
        args.append("--watchtower-world-controls")
    process, offset = background_process(args, log)
    deadline = time.monotonic() + 18
    while time.monotonic() < deadline:
        state = probe(settings)
        if state and state["ready"]:
            LOG.info("Verified world ready on port %d (PID %d).", settings.port, state["pid"])
            return state
        if process.poll() is not None:
            with log.open("rb") as handle:
                handle.seek(offset)
                messages = handle.read(8192).decode(errors="replace").splitlines()
            detail = next((line.split("Launch failed: ", 1)[1] for line in reversed(messages)
                           if "Launch failed: " in line), f"Backend exited with code {process.returncode}.")
            raise StartupError(f"YGGDRASIL could not start. {detail}\nSee {log}")
        time.sleep(.2)
    raise StartupError(f"YGGDRASIL did not become ready within 18 seconds. See {log} and retry.")


def check_model(provider, model):
    status = provider.status(refresh=True)
    if not status["reachable"]:
        return "Ollama unavailable", status.get("error") or "Ollama did not respond. Start it and reopen YGGDRASIL."
    if model in status["models"]:
        try:
            if has_local_weights(provider.request("/api/show", {"model": model})):
                return None
        except InferenceError as exc:
            LOG.warning("Local model check failed: %s", exc)
    return ("Configured model unavailable", f"The configured model {model!r} is unavailable as a local model. "
            "Open Administrator to choose an installed model. Models must be installed separately.")


def message(title, detail, fatal=False):
    flags = (0x10 if fatal else 0x30) | 0x10000 | 0x40000
    ctypes.windll.user32.MessageBoxW(None, detail, f"YGGDRASIL — {title}", flags)


def open_chrome(chrome, settings):
    profile = settings.runtime / "chrome-profile"
    args = [str(chrome), f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
            "--disable-background-mode", "--disable-background-networking", f"--app={settings.url}"]
    process, _ = background_process(args, settings.runtime / "chrome.log")
    try:
        code = process.wait(timeout=.65)
    except subprocess.TimeoutExpired:
        return
    if code:
        raise StartupError(f"Chrome could not open the app window (exit {code}). See {settings.runtime / 'chrome.log'}.")


def launch(settings, *, config_path=CONFIG_FILE):
    chrome = installed_chrome()
    if not chrome:
        raise StartupError("Google Chrome was not found. Install Chrome or use Launch-Yggdrasil.cmd "
                           "to open the world in your default browser.")
    settings.runtime.mkdir(parents=True, exist_ok=True)
    try:
        lease = FileLease(DESKTOP_DATA / "launch.lock")
    except OSError as exc:
        LOG.info("A desktop launch is already in progress: %s", exc)
        return
    try:
        backend = existing_backend(settings)
        selected_path, _ = resolve_world(settings)
        if not selected_path.is_file():
            raise StartupError("The selected world database is missing. Restore its verified deployment or "
                               "initialize a new world explicitly using the documented setup.")
        provider, ollama_issue = ensure_ollama(settings)
        if backend:
            LOG.info("Reconnecting to the existing simulation (PID %d).", backend["pid"])
        else:
            backend = start_backend(settings)
        warning = ("Ollama unavailable", ollama_issue) if ollama_issue else check_model(provider, backend["model"])
        if warning:
            LOG.warning("%s: %s", *warning)
            message(warning[0], warning[1] + "\n\nSelect OK to open the world.")
        else:
            LOG.info("Confirmed installed local model %s.", backend["model"])
        if settings.watchtower_control_port is not None:
            from .host_control import ensure_running
            try:
                ensure_running(settings, config_path)
            except StartupError as exc:
                LOG.warning("Phone world controls are unavailable: %s", exc)
        backend = existing_backend(settings)
        if not backend:
            raise StartupError("The verified simulation stopped before Chrome opened. Reopen the shortcut to start it again.")
        open_chrome(chrome, settings)
        LOG.info("Opened the Chrome application window for backend PID %d.", backend["pid"])
    finally:
        lease.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true", help="Install or repair the Windows Desktop shortcut.")
    parser.add_argument("--config", type=Path, help="Use a specific desktop settings file.")
    args = parser.parse_args(argv)
    if os.name != "nt":
        parser.error("The desktop installer and launcher require Windows.")
    if args.install:
        try:
            print(f"Installed {install_shortcut()}")
        except (StartupError, OSError, subprocess.SubprocessError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        return 0
    log_path = DESKTOP_DATA / "launcher.log"
    try:
        DESKTOP_DATA.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(
            level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
            handlers=[RotatingFileHandler(log_path, maxBytes=512 * 1024, backupCount=2, encoding="utf-8")],
        )
        config = args.config or CONFIG_FILE
        launch(load_settings(config, optional=args.config is None), config_path=config)
    except Exception as exc:
        if isinstance(exc, StartupError):
            LOG.error("%s", exc)
        else:
            LOG.exception("Desktop startup failed")
        message("Startup failed", f"{exc}\n\nLauncher log: {log_path}", fatal=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
