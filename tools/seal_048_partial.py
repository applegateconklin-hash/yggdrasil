"""Seal an interrupted private YGG-048 run without changing its source files."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def digest(path):
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def seal(source, package):
    source, package = source.resolve(), package.resolve()
    if not (source / "status.json").is_file() or package.exists():
        raise RuntimeError("A source status is required and the destination package must be new.")
    if source in package.parents:
        raise RuntimeError("The evidence package must be outside the source run.")
    status = json.loads((source / "status.json").read_text(encoding="utf-8"))
    files = sorted(path for path in source.rglob("*") if path.is_file())
    manifest = {path.relative_to(source).as_posix(): {"bytes": path.stat().st_size,
                "sha256": digest(path)} for path in files}
    package.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(package, "x", ZIP_DEFLATED, compresslevel=5) as archive:
        for path in files:
            archive.write(path, path.relative_to(source).as_posix())
        archive.writestr("MANIFEST.json", json.dumps(manifest, sort_keys=True, indent=2) + "\n")
    with ZipFile(package) as archive:
        broken = archive.testzip()
        if broken:
            raise RuntimeError(f"ZIP CRC failed: {broken}")
        for name, entry in manifest.items():
            if hashlib.sha256(archive.read(name)).hexdigest() != entry["sha256"]:
                raise RuntimeError(f"Sealed member changed: {name}")
    return {"sealed_utc": datetime.now(timezone.utc).isoformat(),
            "source_commit": status["source_commit"], "began_utc": status["began_utc"],
            "cutoff_utc": status["cutoff_utc"], "recorded_status": status["status"],
            "completed_arms": sum(bool(row.get("complete")) for row in status["results"]),
            "recorded_arms": len(status["results"]), "member_count": len(manifest),
            "package": package.name, "package_bytes": package.stat().st_size,
            "package_sha256": digest(package),
            "privacy": "Raw prompts, responses, worlds and resident text remain in ignored local evidence."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("package", type=Path)
    args = parser.parse_args()
    result = seal(args.source, args.package)
    args.package.with_suffix(".seal.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
