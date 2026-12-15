"""Check native launcher diagnostics on a disposable, non-input Windows desktop."""

import argparse
from contextlib import ExitStack, closing, contextmanager
import ctypes
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import subprocess
from threading import Thread
import time
from urllib.error import URLError
from uuid import uuid4

from tools.local_api import local_request
from tools.release_switch_qualify import PYTHON, archive, port, until
from tools.smoke import command
from tools.windows_shortcut_qualify import picture, u32
from yggdrasil.server import world_key
from yggdrasil.store import Store


ACCESS = 0x01 | 0x02 | 0x04 | 0x40 | 0x80  # Read, create windows and menus, enumerate, write.
WM_GETTEXT, WM_CLOSE = 0x000D, 0x0010
WAIT_FOR_EXIT = 0x00100000 | 0x00001000  # Synchronize and read limited process information.
WINDOW_CALLBACK = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
kernel = ctypes.windll.kernel32
kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel.OpenProcess.restype = wintypes.HANDLE
kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel.WaitForSingleObject.restype = wintypes.DWORD
kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
kernel.CloseHandle.argtypes = [wintypes.HANDLE]
u32.CreateDesktopW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPVOID, wintypes.DWORD,
                              wintypes.DWORD, wintypes.LPVOID]
u32.CreateDesktopW.restype = wintypes.HANDLE
u32.GetThreadDesktop.argtypes = [wintypes.DWORD]
u32.GetThreadDesktop.restype = wintypes.HANDLE
u32.SetThreadDesktop.argtypes = [wintypes.HANDLE]
u32.CloseDesktop.argtypes = [wintypes.HANDLE]
u32.EnumDesktopWindows.argtypes = [wintypes.HANDLE, WINDOW_CALLBACK, wintypes.LPARAM]
u32.EnumChildWindows.argtypes = [wintypes.HWND, WINDOW_CALLBACK, wintypes.LPARAM]
u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
u32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
u32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                                   wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
u32.SendMessageTimeoutW.restype = ctypes.c_ssize_t

CHILD = """
import ctypes
from ctypes import wintypes
from pathlib import Path
import sys

u32 = ctypes.windll.user32
open_desktop = u32.OpenDesktopW
open_desktop.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
open_desktop.restype = wintypes.HANDLE
u32.SetThreadDesktop.argtypes = (wintypes.HANDLE,)
desktop = open_desktop(sys.argv[1], 0, False, int(sys.argv[2]))
if not desktop or not u32.SetThreadDesktop(desktop):
    raise RuntimeError("The test launcher could not attach to the disposable desktop.")

from yggdrasil import desktop as launcher
if sys.argv[4] == "missing_chrome":
    launcher.installed_chrome = lambda: None
if sys.argv[4] in ("ollama_unavailable", "model_unavailable"):
    def verified_chrome_handoff(chrome, settings):
        Path(sys.argv[5]).write_text(settings.url, encoding="utf-8")
    launcher.open_chrome = verified_chrome_handoff
raise SystemExit(launcher.main(["--config", sys.argv[3]]))
"""


@contextmanager
def desktop():
    name = "YggdrasilQualification-" + uuid4().hex
    previous = u32.GetThreadDesktop(kernel.GetCurrentThreadId())
    handle = u32.CreateDesktopW(name, None, None, 0, ACCESS, None)
    if not handle:
        raise ctypes.WinError()
    try:
        if not u32.SetThreadDesktop(handle):
            raise ctypes.WinError()
        yield name, handle
    finally:
        if u32.SetThreadDesktop(previous):
            u32.CloseDesktop(handle)


def dialog(handle, expected_pid):
    windows = []

    @WINDOW_CALLBACK
    def capture_window(hwnd, _):
        owner = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        title = ctypes.create_unicode_buffer(200)
        u32.GetWindowTextW(hwnd, title, len(title))
        if owner.value == expected_pid and title.value.startswith("YGGDRASIL — "):
            windows.append((hwnd, title.value))
        return True

    u32.EnumDesktopWindows(handle, capture_window, 0)
    return windows[0] if windows else None


def readable_text(hwnd):
    details = []

    @WINDOW_CALLBACK
    def capture_child(child, _):
        kind = ctypes.create_unicode_buffer(32)
        u32.GetClassNameW(child, kind, len(kind))
        if kind.value == "Static":
            out = ctypes.create_unicode_buffer(4096)
            count = ctypes.c_size_t()
            u32.SendMessageTimeoutW(child, WM_GETTEXT, len(out), ctypes.addressof(out), 2, 350, ctypes.byref(count))
            if count.value:
                details.append(out.value)
        return True

    u32.EnumChildWindows(hwnd, capture_child, 0)
    return "\n".join(details)


class LoopbackFixture(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        result = {"/api/version": {"version": "0.19.0"}, "/api/tags": {"models": []}}
        body = json.dumps(result.get(self.path, {"application": "unrelated fixture"})).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def ready(origin):
    try:
        return local_request(origin, "/api/ready")
    except (URLError, TimeoutError):
        return None


def stop_fixture(origin, world, inference):
    response = ready(origin)
    if (not response or response.get("application") != "YGGDRASIL"
            or response.get("world") != world_key(world) or response.get("ollama_port") != inference):
        return False
    process = kernel.OpenProcess(WAIT_FOR_EXIT, False, response["pid"])
    if not process:
        raise ctypes.WinError()
    try:
        local_request(origin, "/api/admin/shutdown", {})
        code = wintypes.DWORD()
        if kernel.WaitForSingleObject(process, 12_000) or not kernel.GetExitCodeProcess(process, ctypes.byref(code)):
            raise RuntimeError("The verified disposable backend did not exit after Administrator shutdown.")
        if code.value != 0:
            raise RuntimeError(f"The disposable backend exited with code {code.value}.")
        return True
    finally:
        kernel.CloseHandle(process)


def run_case(root, runtime, screen, fake_port, kind, prefix, expected, *, screenshot=False):
    root.mkdir()
    name, handle = screen
    application = fake_port if kind == "port_conflict" else port()
    world = root / "world.sqlite3"
    marker = root / "chrome-handoff.txt"
    log = runtime / "data" / "desktop" / "launcher.log"
    log_offset = log.stat().st_size if log.is_file() else 0
    broken = b"Disposable bytes that are not a SQLite database."
    warning = kind in {"ollama_unavailable", "model_unavailable"}
    if warning:
        with closing(Store(world)) as store, store.transaction() as db:
            state = store.state(db)
            state["config"]["paused"] = True
            store.save(db, state)
    elif kind == "corrupt_database":
        world.write_bytes(broken)
    origin = f"http://127.0.0.1:{application}"
    with socket.socket() as unserved, ExitStack() as cleanup:
        unserved.bind(("127.0.0.1", 0))
        inference = fake_port if kind == "model_unavailable" else unserved.getsockname()[1]
        if warning:
            cleanup.callback(stop_fixture, origin, world, inference)
        config = root / "desktop.json"
        values = {"port": application, "ollama_port": inference, "world": str(world), "start_ollama": False}
        config.write_text("{broken" if kind == "malformed_configuration" else json.dumps(values), encoding="utf-8")
        env = os.environ | {"LOCALAPPDATA": str(root / "local-app-data")}
        started = time.monotonic()
        with (root / "launcher-child.log").open("wb") as output:
            process = subprocess.Popen([str(PYTHON), "-E", "-c", CHILD, name, str(ACCESS), str(config), kind, str(marker)],
                                       cwd=runtime, env=env, stdout=output, stderr=subprocess.STDOUT,
                                       creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                def find_owned_dialog():
                    if process.poll() is not None:
                        raise RuntimeError(f"{kind} exited before displaying its dialog.")
                    return dialog(handle, process.pid)

                hwnd, title = until(find_owned_dialog, f"the {kind} native launcher dialog")
                detail = until(lambda: readable_text(hwnd), f"the {kind} dialog text")
                if title != f"YGGDRASIL — {prefix}" or expected not in detail:
                    raise RuntimeError(f"{kind} displayed unexpected diagnostic text. {title}: {detail}")
                report = {"native_dialog": title, "verified_diagnostic": expected,
                          "dialog_after_seconds": round(time.monotonic() - started, 2)}
                if screenshot:
                    try:
                        report["native_dialog_pixels"] = picture(hwnd, root / "diagnostic.png")
                    except RuntimeError:
                        report["native_dialog_pixels"] = None
                closed = ctypes.c_size_t()
                if not u32.SendMessageTimeoutW(hwnd, WM_CLOSE, 0, 0, 2, 1000, ctypes.byref(closed)):
                    raise RuntimeError(f"Could not dismiss the {kind} native dialog.")
                result = process.wait(timeout=8)
                if result != (0 if warning else 1):
                    raise RuntimeError(f"{kind} returned unexpected exit status {result}.")
                report["launcher_exit_status"] = result
                with log.open("rb") as messages:
                    messages.seek(log_offset)
                    if expected not in messages.read().decode("utf-8"):
                        raise RuntimeError(f"{kind} did not record its native diagnostic in the launcher log.")
                report["diagnostic_recorded_in_launcher_log"] = True
                if warning:
                    current = ready(origin)
                    if (not current or not current["ready"] or current["world"] != world_key(world)
                            or current["ollama_port"] != inference or marker.read_text(encoding="utf-8") != origin + "/"):
                        raise RuntimeError(f"{kind} did not continue to the verified world after acknowledgement.")
                    report["verified_backend_ready_after_acknowledgement"] = True
                    if not stop_fixture(origin, world, inference):
                        raise RuntimeError(f"{kind} lost the verified backend before shutdown.")
                    cleanup.pop_all()
                    report["verified_backend_exited_cleanly"] = True
                else:
                    report["fixture_world_preserved"] = world.read_bytes() == broken if kind == "corrupt_database" else not world.exists()
                    if not report["fixture_world_preserved"]:
                        raise RuntimeError(f"{kind} changed the fixture database.")
                return report
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New private qualification directory.")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True)
    revision = command(["git", "rev-parse", "HEAD"])
    runtime = output / "runtime"
    archive(revision, runtime)
    cases = (
        ("malformed_configuration", "Startup failed", "Could not read the desktop configuration"),
        ("corrupt_database", "Startup failed", "file is not a database"),
        ("missing_world", "Startup failed", "The selected world database is missing"),
        ("port_conflict", "Startup failed", "occupied by another program"),
        ("missing_chrome", "Startup failed", "Google Chrome was not found"),
        ("ollama_unavailable", "Ollama unavailable", "Start Ollama on port"),
        ("model_unavailable", "Configured model unavailable", "unavailable as a local model"),
    )
    report = {"source_commit": revision, "desktop": "Windows native dialogs on a temporary non-input desktop",
              "fixture_controls": "Only Chrome absence detection and post-warning Chrome handoff were injected",
              "cases": {}}
    with desktop() as screen, ExitStack() as cleanup:
        server = cleanup.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), LoopbackFixture))
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": .05})
        worker.start()
        cleanup.callback(worker.join, 3)
        cleanup.callback(server.shutdown)
        for kind, title, detail in cases:
            report["cases"][kind] = run_case(output / kind, runtime, screen, server.server_port, kind, title, detail,
                                             screenshot=kind == "model_unavailable")
            (output / "qualification.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
