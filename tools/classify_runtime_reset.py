"""Classify a private YGGDRASIL inventory; never delete anything.

Only exact, recognizable runtime file families become proposed deletion
candidates. Everything else is retained for separate review. This is not an
authorization or an executable reset plan.
"""

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PureWindowsPath


def classify(root, relative):
    parts = [part.casefold() for part in relative.parts]
    name = parts[-1]
    if name.endswith((".key", ".pem", ".p12")) or name in {"clearance.key", "worker.lock"}:
        return "RETAIN_SECURITY", "Owner keys or lease infrastructure"
    if "release-recovery" in parts:
        database = name.split(".sqlite3", 1)[0]
        known_world_copies = {"world", "source", "prompt-inspection", "catalog", "existing",
                              "restart-rehearsal", "seed", "initial", "fresh-world", "fixture",
                              "filter-check", "filter-all", "disposable", "baseline-50-sealed",
                              "revised-50-sealed", "failed-50-sealed"}
        if database in known_world_copies and ".sqlite3" in name and name.endswith(
                (".sqlite3", ".sqlite3-wal", ".sqlite3-shm", ".sqlite3.lock")):
            return "PROPOSE_DELETE", "Obsolete local world or fixture recovery copy"
        return "RETAIN_EVIDENCE", "Recovery report, source, library asset or unverified database"
    if "qualification" in parts:
        return "RETAIN_EVIDENCE", "Qualification environment or evidence"
    if "android-watchtower" in parts:
        return "RETAIN_TOOLCHAIN", "Android build tools and application assets"
    if parts and (parts[0] == "export-qualification"):
        return "RETAIN_EVIDENCE", "Export qualification environment and evidence"
    if parts and parts[0] == "deployments":
        return "RETAIN_APPLICATION", "Installed deployment and recovery data"
    if parts and parts[0] in {"leases", "watchtower-setup"}:
        return "RETAIN_SECURITY", "Shared lease or WATCHTOWER authorization setup"
    if parts and parts[0] == "desktop":
        return "RETAIN_SESSION", "Browser profile, desktop session or diagnostic log"
    if parts and parts[0] == "testlab" and "logs" in parts:
        return "RETAIN_EVIDENCE", "Standalone Test Lab diagnostic log"
    if len(parts) == 1 and name.startswith("ollama-") and name.endswith(".lock"):
        return "RETAIN_SECURITY", "Local endpoint lease file"
    if "releases" in parts and not (len(parts) >= 4 and parts[2] == "data"):
        return "RETAIN_APPLICATION", "Installed release source or assets"
    if "testlab" in parts and ".test-lab" in parts:
        index = parts.index(".test-lab")
        tail = parts[index + 1:]
        if tail == ["lab.sqlite3"] or (tail and tail[0] == "runs"):
            return "PROPOSE_DELETE", "Standalone Test Lab index or run data"
        return "RETAIN_REVIEW", "Test Lab security, lease or unclassified file"
    if ".test-lab" in parts:
        index = parts.index(".test-lab")
        tail = parts[index + 1:]
        if tail == ["lab.sqlite3"] or (tail and tail[0] == "runs"):
            return "PROPOSE_DELETE", "Test Lab index or run data"
        return "RETAIN_REVIEW", "Test Lab security, lease or unclassified file"
    if parts and parts[0] == ".world-manager":
        return "PROPOSE_DELETE", "Managed legacy world registry or database"
    if len(parts) >= 4 and parts[0] == "releases" and parts[2] == "data":
        tail = parts[3:]
        if tail and (tail[0].startswith("world.sqlite3") or tail[0] == ".world-manager"):
            return "PROPOSE_DELETE", "Installed release resident world or registry"
        if tail and tail[0] == "desktop":
            return "RETAIN_SESSION", "Installed release browser profile or diagnostics"
        if tail and tail[0] in {".watchtower", ".shared-sky", "desktop.json", "sky.json"}:
            return "RETAIN_SECURITY", "Private device authorization or installation configuration"
        if tail and tail[0].startswith("ollama-") and tail[0].endswith(".lock"):
            return "RETAIN_SECURITY", "Local endpoint lease file"
        return "RETAIN_REVIEW", "Release runtime data requires separate ownership review"
    if len(parts) == 1 and name.startswith("world.sqlite3"):
        return "PROPOSE_DELETE", "Top-level legacy resident world"
    return "RETAIN_REVIEW", "Not in the exact runtime deletion allowlist"


def build(source):
    entries = []
    roots = [PureWindowsPath(value) for value in source["roots"]]
    for raw in source["files"]:
        path = PureWindowsPath(raw["path"])
        relative = None
        root = None
        for candidate in roots:
            try:
                relative = path.relative_to(candidate)
                root = candidate
                break
            except ValueError:
                continue
        if root is None:
            raise ValueError("Inventory contains a path outside its declared roots.")
        classification, reason = classify(root, relative)
        if raw["kind"] != "file":
            classification, reason = "RETAIN_REDIRECT", "Redirected path cannot be traversed or deleted"
        parts = [part.casefold() for part in relative.parts]
        world_id = next((part for part in parts if len(part) == 32 and all(c in "0123456789abcdef" for c in part)), None)
        entry = {"path": str(path), "kind": raw["kind"], "bytes": raw["bytes"],
                 "classification": classification, "reason": reason,
                 "world_or_experiment_id": world_id,
                 "dependencies": "Registry, WAL and active-process leases must be reconciled as one unit"
                    if classification == "PROPOSE_DELETE" else None,
                 "active_lock": "UNVERIFIED; inspect processes and leases immediately before any reset"
                    if classification == "PROPOSE_DELETE" else None}
        entries.append(entry)
    counts = Counter(item["classification"] for item in entries)
    return {"created_utc": datetime.now(timezone.utc).isoformat(), "mode": "read-only classification",
            "deletion_authorized": False, "roots": [str(root) for root in roots],
            "source_inventory_sha256": hashlib.sha256(json.dumps(source, sort_keys=True).encode()).hexdigest(),
            "counts": counts, "entries": entries}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit("Choose a new output file; evidence is immutable.")
    report = build(json.loads(args.inventory.read_text(encoding="utf-8")))
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"counts": report["counts"], "deletion_authorized": False,
                      "sha256": hashlib.sha256(args.output.read_bytes()).hexdigest()}))


if __name__ == "__main__":
    main()
