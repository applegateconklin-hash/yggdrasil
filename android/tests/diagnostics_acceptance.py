"""Verify Android sharing of a real diagnostics export from a disposable MIMIR backend."""
import argparse
import json
from pathlib import Path

from emulator import Emulator
from qualify import enter_text
from tests.support import until
from tools.local_api import local_request


def run(opts):
    emulator = Emulator(opts.adb, 5041, "emulator-5568")
    operator_port = json.loads((opts.fixture / "ready.json").read_text())["operator_port"]
    uri = f"http://127.0.0.1:{operator_port}"
    if opts.phase == "pair":
        emulator.tap("Server")
        emulator.tap(class_name="android.widget.EditText")
        # Change the fixture-only port, leaving the test's host name unchanged.
        emulator.shell("input", "keyevent", "123", "67")
        emulator.text("4")
        emulator.tap("CONNECT")
        emulator.tap("World")
        emulator.find("Pair WATCHTOWER")
        challenge = local_request(uri, "/api/admin/watchtower/challenge", {"modes": ["observer"]})
        enter_text(emulator, "Android diagnostics fixture")
        enter_text(emulator, challenge["code"], 1)
        emulator.tap("Request access")
        pending = until(lambda: local_request(uri, "/api/watchtower-admin")["pending"] or None)
        emulator.screenshot(opts.output / "private-diagnostics-confirmation.png")
        print(pending[0]["confirmation"], flush=True)
        return
    record, = local_request(uri, "/api/watchtower-admin")["pending"]
    if record["confirmation"] != opts.confirmation:
        raise RuntimeError("The fixture pairing confirmation did not match.")
    local_request(uri, "/api/admin/watchtower/approve", {"id": record["id"]})
    emulator.find("Private connection online", timeout=25)
    emulator.tap("History")
    emulator.tap("Export decision diagnostics (JSONL)")
    emulator.find("yggdrasil-decision-diagnostics.jsonl", exact=False)
    assert "com.android.intentresolver" in emulator.shell("dumpsys", "activity", "activities")
    exported = emulator.shell("find", "/data/user/0/com.brokkr.watchtower/cache/exports",
                              "-name", "yggdrasil-decision-diagnostics.jsonl").splitlines()
    assert exported
    records = emulator.call("exec-out", "cat", exported[-1]).splitlines()
    assert records and json.loads(records[0])["event_id"] > 0
    assert b"chain_of_thought" not in b"\n".join(records)
    emulator.screenshot(opts.output / "android-diagnostics-share.png")
    emulator.back()
    result_path = opts.output / "results.json"
    results = json.loads(result_path.read_text(encoding="utf8"))
    results["android_actual_mimir_diagnostics_share"] = True
    result_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf8")
    print("android_actual_mimir_diagnostics_share")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adb", required=True)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--confirmation")
    parser.add_argument("phase", choices=("pair", "export"))
    run(parser.parse_args())
