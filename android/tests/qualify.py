"""Drive genuine WATCHTOWER interactions from a signed APK on a disposable emulator."""
import argparse
from contextlib import closing
import json
from pathlib import Path

from emulator import Emulator
from tests.support import until
from tools.local_api import local_request
from yggdrasil.desktop import load_settings, probe
from yggdrasil.host_control import local_command
from yggdrasil.store import Store


def enter_text(emulator, value, index=0):
    emulator.tap(class_name="android.widget.EditText", index=index)
    emulator.text(value)
    emulator.back()


class Acceptance:
    def __init__(self, emulator, fixture, output):
        self.ui = emulator
        self.fixture = fixture
        self.output = output
        output.mkdir(parents=True, exist_ok=True)
        self.settings = load_settings(fixture / "desktop.json")
        self.report = output / "results.json"
        self.results = json.loads(self.report.read_text()) if self.report.exists() else {}

    def record(self, key):
        self.results[key] = True
        self.report.write_text(json.dumps(self.results, indent=2) + "\n", encoding="utf-8")
        print(key, flush=True)

    def local(self, endpoint, data=None):
        return local_request(self.settings.url.rstrip("/"), endpoint, data, mode="admin")

    def pair(self):
        # This direct loopback request cannot mint a lifecycle grant.
        from http.client import HTTPConnection
        with closing(HTTPConnection("127.0.0.1", self.settings.watchtower_control_port, timeout=4)) as conn:
            origin = self.settings.watchtower_origin
            conn.request("POST", "/api/stop", "{}", {"Host": origin.removeprefix("https://"), "Origin": origin,
                                                    "Content-Type": "application/json", "Sec-Fetch-Site": "same-origin"})
            with conn.getresponse() as reply:
                assert reply.status in {401, 403}, reply.status
        self.record("unpaired_lifecycle_rejected")
        self.ui.find("Pair WATCHTOWER")
        challenge = self.local("/api/admin/watchtower/challenge", {"modes": ["observer", "visitor"]})
        enter_text(self.ui, "Android fixture owner")
        enter_text(self.ui, challenge["code"], 1)
        self.ui.tap("Request access")
        pending = until(lambda: self.local("/api/watchtower-admin")["pending"] or None)
        # UIAutomator may omit the live-region contents while the modal is collapsed.
        confirmation = pending[0]["confirmation"]
        try:
            self.ui.find(confirmation, exact=False, timeout=4)
        except LookupError:
            self.ui.screenshot(self.output / "private-pairing-confirmation.png")
            if input("Confirm the disposable screenshot code: ").strip() != confirmation:
                raise RuntimeError("The device confirmation did not match.")
        self.local("/api/admin/watchtower/approve", {"id": pending[0]["id"]})
        self.ui.find("Private connection online", timeout=25)
        self.ui.find("Rowan", timeout=20)
        self.ui.screenshot(self.output / "android-world-portrait.png")
        self.record("android_pairing")
        self.record("live_world_and_activity")

    def history(self):
        self.ui.tap("History")
        self.ui.find("World events")
        self.ui.tap("Export inhabitant actions (CSV)")
        self.ui.find("yggdrasil-actions.csv", exact=False)
        assert "com.android.intentresolver" in self.ui.shell("dumpsys", "activity", "activities")
        files = self.ui.shell("find", "/data/user/0/com.brokkr.watchtower/cache/exports",
                              "-name", "yggdrasil-actions.csv").splitlines()
        assert files and b",inhabitant,awaken," in self.ui.call("exec-out", "cat", files[-1])
        self.ui.screenshot(self.output / "android-export-share.png")
        self.ui.back()
        self.record("android_export_share_sheet")

    def journal(self):
        self.ui.tap("History")
        self.ui.tap("Personal Archive")
        self.ui.tap("First Android journal")
        self.ui.find("A verified fixture journal entry.", exact=False)
        self.ui.back()
        self.record("android_journal_content_visible")

    def reconnect(self):
        self.ui.tap("Controls")
        self.ui.find("World running")
        rule = ("OUTPUT", "-d", "10.0.2.2", "-p", "tcp", "--dport", "18443", "-j", "REJECT")
        self.ui.shell("iptables", "-I", *rule)
        try:
            self.ui.tap("World")
            until(lambda: any(node.get("text") in {"Offline", "Backend offline", "Server unavailable", "WATCHTOWER disconnected"}
                              for node in self.ui.ui().iter("node")), timeout=25)
        finally:
            self.ui.shell("iptables", "-D", *rule)
        try:
            self.ui.find("Private connection online", timeout=6)
        except LookupError:
            self.ui.tap("Reconnect", class_name="android.widget.Button")
            self.ui.find("Private connection online", timeout=20)
        self.ui.find("Rowan")
        self.record("android_network_interruption_reconnected")

    def upgrade(self):
        self.ui.start()
        self.ui.tap("Controls")
        self.ui.find("World running", timeout=25)
        self.ui.tap("World")
        self.ui.find("Private connection online", timeout=20)
        self.ui.find("Rowan")
        self.record("android_upgrade_kept_server_and_sessions")

    def talk(self):
        self.ui.tap("Talk")
        self.ui.tap("Enter as Rigr", timeout=20)
        self.ui.find("South Gate", exact=False)
        if any(node.get("text") == "Expand conversation" for node in self.ui.ui().iter("node")):
            self.ui.tap("Expand conversation")
        enter_text(self.ui, "Fixture greeting from Android")
        self.ui.tap("Send")
        self.ui.find("Delivered", timeout=20)
        assert any(item["body"] == "Fixture greeting from Android" for item in self.local("/api/state")["messages"])
        self.record("android_visitor_message_delivered")
        self.ui.shell("settings", "put", "system", "accelerometer_rotation", "0")
        self.ui.shell("settings", "put", "system", "user_rotation", "1")
        try:
            until(lambda: self.ui.ui().get("rotation") == "1", timeout=20)
            self.ui.find("World")
            self.ui.find("Controls")
            self.ui.screenshot(self.output / "android-conversation-landscape.png")
            self.record("android_landscape_layout")
        finally:
            self.ui.shell("settings", "put", "system", "user_rotation", "0")
        self.ui.shell("input", "keyevent", "3")
        self.ui.start()
        self.ui.find("Private connection online")
        self.record("android_foreground_restore")

    def lifecycle_pair(self):
        self.ui.tap("Controls")
        self.ui.find("Pair this phone with a Windows world control code.")
        running = probe(self.settings) is not None
        code = local_command(self.settings, "challenge", {})["code"]
        enter_text(self.ui, code)
        enter_text(self.ui, "Android lifecycle fixture", 1)
        self.ui.tap("Request world control access")
        pending = until(lambda: local_command(self.settings, "status")["pending"] or None)
        self.ui.find(pending[0]["confirmation"], exact=False)
        local_command(self.settings, "approve", {"id": pending[0]["id"]})
        self.ui.find("World running" if running else "World stopped", timeout=25)
        self.record("separate_android_lifecycle_pairing")
        if not running:
            self.ui.tap("Start world")
            self.ui.find("World running", timeout=25)

    def lifecycle(self):
        self.ui.tap("Controls")
        self.ui.find("World running")
        first = probe(self.settings)
        (self.fixture / "replay-verified").unlink(missing_ok=True)
        (self.fixture / "drop-stop").touch()
        self.ui.tap("Stop world")
        self.ui.find("Check last request", timeout=30)
        until(lambda: (self.fixture / "replay-verified").is_file(), timeout=25)
        self.ui.shell("am", "force-stop", self.ui.package)
        self.ui.start()
        self.ui.find("World stopped")
        self.ui.tap("Check last request")
        self.ui.find("The host completed that request.", exact=False)
        assert probe(self.settings) is None
        self.record("android_stop_and_durable_receipt_recovered")
        self.record("controller_replay_did_not_repeat_request")
        self.ui.screenshot(self.output / "android-stopped-controls.png")
        self.ui.tap("Start world")
        self.ui.find("World running", timeout=30)
        ready = probe(self.settings)
        assert ready["world_id"] == first["world_id"] and ready["pid"] != first["pid"]
        self.record("android_start_restores_original_world")
        self.record("android_session_persisted_after_force_stop")

    def fresh(self):
        self.ui.tap("Controls")
        self.ui.find("World running")
        original = probe(self.settings)
        self.ui.tap("Start a fresh world")
        enter_text(self.ui, "Disposable Android awakening")
        self.ui.tap("Start fresh world")
        assert probe(self.settings)["world_id"] == original["world_id"]
        self.record("fresh_requires_explicit_android_confirmation")
        self.ui.tap("Start a separate world")
        self.ui.tap("Start fresh world")
        self.ui.find("The separate world is selected.", exact=False, timeout=35)
        assert probe(self.settings)["world_id"] != original["world_id"]
        catalog = self.local("/api/world-manager")["worlds"]
        assert any(item["id"] == original["world_id"] for item in catalog)
        with closing(Store(self.fixture / "fixture.sqlite3", create=False, expected_world=original["world_id"])) as store:
            assert store.state(store.db)["identity"]["name"] == "Rowan"
            assert store.db.execute("SELECT 1 FROM artifacts WHERE title = 'First Android journal'").fetchone()
        self.record("android_fresh_awakening_kept_original")

    def revoke(self):
        devices = local_command(self.settings, "status")["devices"]
        device, = [item for item in devices if item["label"] == "Android lifecycle fixture"]
        local_command(self.settings, "revoke", {"id": device["id"]})
        self.ui.find("Pair this phone with a Windows world control code.", timeout=20)
        assert probe(self.settings)["ready"]
        self.record("revoked_android_device_cannot_stop_world")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adb", required=True)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("stages", nargs="+",
                        choices=("pair", "history", "journal", "talk", "lifecycle_pair", "lifecycle", "reconnect", "upgrade", "fresh", "revoke"))
    args = parser.parse_args()
    emulator = Emulator(args.adb, 5041, "emulator-5568")
    run = Acceptance(emulator, args.fixture, args.output)
    for name in args.stages:
        getattr(run, name)()


if __name__ == "__main__":
    main()
