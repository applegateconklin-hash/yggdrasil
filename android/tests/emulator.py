"""Drive the installed WATCHTOWER APK on a dedicated disposable Android emulator."""
import argparse
from pathlib import Path
import re
import subprocess
import sys
import time
from xml.etree import ElementTree as ET


class Emulator:
    package = "com.brokkr.watchtower"

    def __init__(self, adb, server_port, serial):
        if not re.fullmatch("emulator-[0-9]+", serial):
            raise ValueError("Use a disposable Android emulator.")
        self.device = [str(adb), "-P", str(server_port), "-s", serial]

    def call(self, *args):
        return subprocess.check_output([*self.device, *args], timeout=25).strip()

    def shell(self, *args):
        return self.call("shell", *args).decode()

    def ui(self):
        self.shell("uiautomator", "dump", "/data/local/tmp/watchtower-ui.xml")
        return ET.fromstring(self.call("exec-out", "cat", "/data/local/tmp/watchtower-ui.xml"))

    def find(self, label=None, *, index=0, class_name=None, timeout=20, exact=True):
        stop = time.monotonic() + timeout
        while time.monotonic() < stop:
            try:
                nodes = [node for node in self.ui().iter("node") if
                         (class_name is None or node.get("class") == class_name)
                         and (label is None or any(label == value if exact else label in value
                                                   for value in [node.get("text", ""), node.get("content-desc", "")]))]
                if len(nodes) > index:
                    return nodes[index]
            except (subprocess.SubprocessError, ET.ParseError):
                pass
            time.sleep(.25)
        raise LookupError(f"Android UI node not found: {label or class_name}")

    def tap(self, label=None, **kwargs):
        node = self.find(label, **kwargs)
        x1, y1, x2, y2 = map(int, re.findall(r"\d+", node.get("bounds", "")))
        self.shell("input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))

    def text(self, text):
        if not re.fullmatch(r"[A-Za-z0-9:/._ \-]+", text):
            raise ValueError("Use plain fixture text for Android key input.")
        self.shell("input", "text", text.replace(" ", "%s"))

    def back(self):
        self.shell("input", "keyevent", "4")

    def screenshot(self, target):
        # Preserve PNG bytes exactly. subprocess.strip() would remove trailing binary bytes.
        target.write_bytes(subprocess.check_output([*self.device, "exec-out", "screencap", "-p"], timeout=20))

    def start(self):
        self.shell("am", "start", "-W", "-n", self.package + "/.MainActivity")

    def configure(self, address):
        self.tap("Set server")
        self.tap(class_name="android.widget.EditText")
        self.text(address)
        self.tap("CONNECT")

    def dump_text(self):
        for node in self.ui().iter("node"):
            if node.get("text") or node.get("content-desc"):
                print(node.get("text"), node.get("content-desc"), node.get("class"), node.get("bounds"))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adb", type=Path, required=True)
    parser.add_argument("--adb-port", type=int, default=5041)
    parser.add_argument("--serial", default="emulator-5568")
    parser.add_argument("--configure")
    parser.add_argument("--expect")
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    emulator = Emulator(args.adb, args.adb_port, args.serial)
    if args.configure:
        emulator.configure(args.configure)
    if args.expect:
        emulator.find(args.expect)
    if args.screenshot:
        emulator.screenshot(args.screenshot)
    emulator.dump_text()


if __name__ == "__main__":
    main()
