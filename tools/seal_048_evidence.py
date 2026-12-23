"""Seal private YGG-048 qualification evidence and publish a content hash."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path("evidence/runs")
RUNS = ("ygg-048-live-01", "ygg-048-migration-01", "ygg-048-migration-02",
        "ygg-048-migration-03", "ygg-048-retrieval-limit-01")
PACKAGE = ROOT / "YGG-048-qualification-evidence.zip"
PUBLIC = Path("docs/qualification/YGG-048-EVIDENCE.json")


def digest(path):
    checksum = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def main():
    files = sorted(file for run in RUNS for file in (ROOT / run).rglob("*") if file.is_file())
    if not files or not (ROOT / RUNS[0] / "status.json").exists():
        raise RuntimeError("Qualification evidence is incomplete.")
    status = json.loads((ROOT / RUNS[0] / "status.json").read_text(encoding="utf-8"))
    if len(status["results"]) != 140 or status["status"] != "partial":
        raise RuntimeError("Unexpected live run status; inspect before sealing.")
    manifest = {str(file.relative_to(ROOT)).replace("\\", "/"): {
        "bytes": file.stat().st_size, "sha256": digest(file)} for file in files}
    with ZipFile(PACKAGE, "w", ZIP_DEFLATED, compresslevel=5) as output:
        for file in files:
            output.write(file, str(file.relative_to(ROOT)).replace("\\", "/"))
        output.writestr("MANIFEST.json", json.dumps(manifest, indent=2) + "\n")
    with ZipFile(PACKAGE) as archive:
        broken = archive.testzip()
        if broken:
            raise RuntimeError(f"ZIP CRC verification failed: {broken}")
        for name, entry in manifest.items():
            if hashlib.sha256(archive.read(name)).hexdigest() != entry["sha256"]:
                raise RuntimeError(f"ZIP SHA-256 verification failed: {name}")
    seal = {"sealed_utc": datetime.now(timezone.utc).isoformat(),
            "package": PACKAGE.name, "package_bytes": PACKAGE.stat().st_size,
            "package_sha256": digest(PACKAGE), "member_count": len(manifest),
            "runs": list(RUNS), "live_status": status["status"],
            "live_completed_arms": sum(bool(row.get("complete")) for row in status["results"]),
            "live_failed_arms": sum(bool(row.get("failure")) for row in status["results"]),
            "raw_package_privacy": "Local ignored evidence only; do not publish raw prompts or resident text."}
    PUBLIC.write_text(json.dumps(seal, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(seal, indent=2))


if __name__ == "__main__":
    main()
