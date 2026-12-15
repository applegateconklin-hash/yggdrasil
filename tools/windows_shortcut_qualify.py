"""Disposable actual Windows shortcut and dedicated window qualification."""
import argparse
from contextlib import ExitStack, closing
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

from PIL import Image, ImageGrab
from tools.local_api import local_request
from yggdrasil.desktop import BACKGROUND, ENTRY_POINT, ICON, PROJECT, Settings, StartupError, check_model, ensure_ollama, installed_python, probe
from yggdrasil.store import Store

u32 = ctypes.windll.user32
gdi = ctypes.windll.gdi32
gdi.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi.CreateCompatibleDC.restype = wintypes.HDC
gdi.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi.SelectObject.argtypes = [wintypes.HDC, wintypes.HANDLE]
gdi.SelectObject.restype = wintypes.HANDLE
gdi.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                        ctypes.c_void_p, wintypes.UINT]
gdi.GetDIBits.restype = ctypes.c_int
gdi.DeleteObject.argtypes = [wintypes.HANDLE]
gdi.DeleteDC.argtypes = [wintypes.HDC]
u32.GetWindowDC.argtypes = [wintypes.HWND]
u32.GetWindowDC.restype = wintypes.HDC
u32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
u32.GetForegroundWindow.restype = wintypes.HWND
u32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
u32.PrintWindow.restype = wintypes.BOOL
u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
u32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
u32.IsZoomed.argtypes = [wintypes.HWND]
u32.IsIconic.argtypes = [wintypes.HWND]
u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]



class BitmapHeader(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
                ("planes", wintypes.WORD), ("bits", wintypes.WORD), ("compression", wintypes.DWORD),
                ("size_image", wintypes.DWORD), ("x", wintypes.LONG), ("y", wintypes.LONG),
                ("used", wintypes.DWORD), ("important", wintypes.DWORD)]


class LocalModelFixture(BaseHTTPRequestHandler):
    count = 0
    awakenings = 0

    def log_message(self, *_):
        pass

    def reply(self, payload, status=200):
        encoded = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self):
        if self.path == "/api/tags":
            self.reply({"models": [{"name": "qwen3.8:27b"}]})
        elif self.path == "/api/version":
            self.reply({"version": "0.19.0"})
        else:
            self.reply({}, 404)

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/show":
            self.reply({"model_info": {"fixture": True}, "modelfile": "FROM C:/fixture/blobs/sha256-" + ("a" * 64)})
        elif self.path == "/api/chat":
            observation = json.loads(data["messages"][-1]["content"])
            type(self).count += 1
            if "awaken" in observation["choices"]:
                type(self).awakenings += 1
                action = {"choice": "awaken", "title": "Windows Fixture " + str(type(self).awakenings), "body": "A deterministic disposable test resident."}
            else:
                action = {"choice": "inspect:terminal"}
            self.reply({"done": True, "message": {"content": json.dumps(action)}, "eval_count": 1})
        else:
            self.reply({}, 404)


def until(test, description, seconds=14):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            result = test()
            if result:
                return result
        except (URLError, TimeoutError):
            pass
        time.sleep(.18)
    raise RuntimeError("Timed out waiting for " + description)


def window_for(url):
    cmd = """Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" |
Where-Object { $_.CommandLine -like ("*--app=" + $env:YGG_TEST_URL + "*") -and $_.CommandLine -notlike "*--type=*" } |
Select-Object -ExpandProperty ProcessId"""
    answer = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd], text=True,
                            capture_output=True, timeout=5, creationflags=BACKGROUND, check=True,
                            env=os.environ | {"YGG_TEST_URL": url})
    pids = {int(value.strip()) for value in answer.stdout.splitlines() if value.strip().isdigit()}
    windows = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    @callback_type
    def enumerate_window(hwnd, _):
        pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and u32.IsWindowVisible(hwnd):
            title = ctypes.create_unicode_buffer(200)
            u32.GetWindowTextW(hwnd, title, len(title))
            if "YGGDRASIL" in title.value.upper():
                windows.append((hwnd, pid.value, title.value))
        return True
    u32.EnumWindows(enumerate_window, 0)
    return windows[0] if windows else None


def picture(hwnd, destination):
    rect = wintypes.RECT()
    if not u32.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise RuntimeError("Cannot resolve the application's window bounds.")
    width, height = rect.right - rect.left, rect.bottom - rect.top
    source = u32.GetWindowDC(hwnd)
    target = gdi.CreateCompatibleDC(source)
    bitmap = gdi.CreateCompatibleBitmap(source, width, height)
    previous = gdi.SelectObject(target, bitmap)
    try:
        ok = bool(u32.PrintWindow(hwnd, target, 2))
        gdi.SelectObject(target, previous)
        pixels = ctypes.create_string_buffer(width * height * 4)
        header = BitmapHeader(ctypes.sizeof(BitmapHeader), width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
        lines = gdi.GetDIBits(target, bitmap, 0, height, pixels, ctypes.byref(header), 0)
        image = Image.frombuffer("RGB", (width, height), pixels.raw, "raw", "BGRX", 0, 1)
        if not ok or lines != height or len(image.resize((110, 80)).getcolors(8800)) < 20:
            if u32.GetForegroundWindow() != hwnd:
                raise RuntimeError("The disposable window is not foreground. No desktop pixels were captured.")
            image = ImageGrab.grab(bbox=(rect.left, rect.top, rect.right, rect.bottom), all_screens=True)
        image.save(destination)
    finally:
        gdi.DeleteObject(bitmap)
        gdi.DeleteDC(target)
        u32.ReleaseDC(hwnd, source)
    return width, height


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New local disposable qualification directory.")
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    with ExitStack() as cleanup:
        inference = cleanup.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), LocalModelFixture))
        worker = Thread(target=inference.serve_forever, daemon=True)
        worker.start()
        cleanup.callback(inference.shutdown)
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        base = out / "disposable.sqlite3"
        with closing(Store(base)) as store, store.transaction() as db:
            state = store.state(db)
            state["config"].update(interval=2, retries=0)
            store.save(db, state)
            base_id = store.world_id
        settings = Settings(port, inference.server_port, base, False, base_id)
        config = out / "desktop-fixture.json"
        config.write_text(json.dumps({"port": port, "ollama_port": inference.server_port, "world": str(base),
                                     "world_id": base_id, "start_ollama": False}), encoding="utf-8")
        link = out / "YGGDRASIL Disposable.lnk"
        shell = """$ErrorActionPreference='Stop'
    $shortcut=(New-Object -ComObject WScript.Shell).CreateShortcut($env:YGG_TEST_LINK)
    $shortcut.TargetPath=$env:YGG_TEST_PYTHON
    $shortcut.Arguments=$env:YGG_TEST_ARGUMENTS
    $shortcut.WorkingDirectory=$env:YGG_TEST_ROOT
    $shortcut.IconLocation=$env:YGG_TEST_ICON
    $shortcut.Save()
    if($shortcut.IconLocation -notlike '*yggdrasil.ico*') { throw 'Wrong icon' }
    """
        env = os.environ | {"YGG_TEST_LINK": str(link), "YGG_TEST_PYTHON": str(installed_python("pythonw.exe")),
                            "YGG_TEST_ARGUMENTS": f'"{ENTRY_POINT}" --config "{config}"',
                            "YGG_TEST_ROOT": str(PROJECT), "YGG_TEST_ICON": str(ICON)}
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", shell], check=True,
                       env=env, timeout=8, creationflags=BACKGROUND)
        def cleanup_launcher():
            command = """Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" |
    Where-Object { $_.CommandLine -like ("*" + $env:YGG_TEST_CONFIG + "*") } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -ErrorAction SilentlyContinue }"""
            subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                           timeout=6, creationflags=BACKGROUND, env=os.environ | {"YGG_TEST_CONFIG": str(config)})
        cleanup.callback(cleanup_launcher)
        def get(path):
            return local_request(settings.url.rstrip("/"), "/api/" + path)
        def post(path, data=None):
            return local_request(settings.url.rstrip("/"), "/api/" + path, data or {})
        def stop():
            try:
                ready = get("ready")
                if ready["ollama_port"] == inference.server_port:
                    post("admin/shutdown")
            except (URLError, TimeoutError):
                pass
        cleanup.callback(stop)
        def close_window():
            win = window_for(settings.url)
            if win:
                u32.PostMessageW(win[0], 0x0010, 0, 0)
        cleanup.callback(close_window)

        configured, warning = ensure_ollama(settings)
        assert warning is None and check_model(configured, "qwen3.8:27b") is None
        os.startfile(link)
        first = until(lambda: (result if (result := probe(settings)) and result["ready"] else None), "verified shortcut startup")
        until(lambda: get("state")["identity"], "visible fixture awakening")
        window = until(lambda: window_for(settings.url), "dedicated Chrome app window")
        time.sleep(.7)
        hwnd = window[0]
        u32.ShowWindow(hwnd, 9)
        assert u32.SetWindowPos(hwnd, 0, 0, 0, 1220, 940, 0x0002 | 0x0004 | 0x0010)
        def resized():
            box = wintypes.RECT()
            return (u32.GetWindowRect(hwnd, ctypes.byref(box)) and
                    1000 <= box.right - box.left <= 1400 and 800 <= box.bottom - box.top <= 1050)
        until(resized, "native Windows app resize")
        dimensions = picture(hwnd, out / "shortcut-app-window.png")
        u32.ShowWindow(hwnd, 3)
        until(lambda: u32.IsZoomed(hwnd), "native Windows maximize")
        u32.ShowWindow(hwnd, 6)
        until(lambda: u32.IsIconic(hwnd), "native Windows minimize")
        u32.ShowWindow(hwnd, 9)
        until(lambda: not u32.IsIconic(hwnd), "native Windows restore")
        close_window()
        before = LocalModelFixture.count
        until(lambda: LocalModelFixture.count > before, "simulation continuing after Chrome close")
        os.startfile(link)
        until(lambda: window_for(settings.url), "app window reconnect")
        same = get("ready")["pid"] == first["pid"]
        assert same
        manager = get("world-manager")
        available = post("admin/world-manager/create", {"world": manager["current"], "revision": manager["revision"],
                                                        "name": "Desktop qualification world", "terrain": "custom", "seed": 139})
        selection = available["created"]
        switched = post("admin/world-manager/switch", {"world": manager["current"], "revision": manager["revision"],
                                                        "target": selection})
        assert switched["current"] == selection
        until(lambda: get("state")["identity"], "selected world awakening")
        selected_name = get("state")["identity"]["name"]
        stop()
        until(lambda: probe(settings) is None, "graceful backend stop")
        close_window()
        os.startfile(link)
        reopened = until(lambda: (candidate if (candidate := probe(settings)) and candidate["ready"] else None),
                         "new backend serving the persisted selection")
        assert reopened["world_id"] == selection and reopened["pid"] != first["pid"]
        assert get("state")["identity"]["name"] == selected_name
        coincident_window = until(lambda: window_for(settings.url), "selected world app window")
        time.sleep(.4)
        picture(coincident_window[0], out / "shortcut-selected-world.png")
        try:
            probe(Settings(inference.server_port, inference.server_port, base))
        except StartupError as issue:
            assert "occupied" in str(issue)
        else:
            raise RuntimeError("A different live HTTP service was accepted as YGGDRASIL.")
        report = {"source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                  "platform": "Windows 11", "inference": "deterministic loopback Ollama fixture; separate port",
                  "shortcut_icon_verified": True, "app_launch_verified": True, "window_pixels": dimensions,
                  "resize_maximize_minimize_and_restore": True,
                  "same_pid_after_closing_and_reopening": same, "continued_decisions_with_window_closed": True,
                  "selection_survived_process_restart": True, "selected_identity_survived_process_restart": True,
                  "port_conflict_diagnosed": True, "production_shortcut_changed": False,
                  "process_observations": {"first_backend": first["pid"], "reopened_backend": reopened["pid"],
                                           "initial_app_window_process": window[1]}}
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report))


if __name__ == "__main__":
    main()
