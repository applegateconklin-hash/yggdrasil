"""Create a deterministic, source-bound Windows release ZIP without runtime data."""

import argparse
import hashlib
import io
import json
import re
import subprocess
import tarfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
VERSION_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
RELEASE_PATHS = (
    "README.md",
    "Launch-Yggdrasil.pyw",
    "Launch-Yggdrasil.cmd",
    "Launch-World-Lab.pyw",
    "Launch-Test-Lab.cmd",
    "Install-Yggdrasil-Shortcut.cmd",
    "Install-Test-Lab-Shortcut.cmd",
    "android/AndroidManifest.xml",
    "android/README.md",
    "android/build.ps1",
    "android/assets",
    "android/res",
    "android/src",
    "yggdrasil",
    "resident_compute",
    "web",
    "tools",
    "docs/desktop.md",
    "docs/world-manager.md",
    "docs/resident-history-export.md",
    "docs/prospective-memory.md",
    "docs/associative-memory.md",
    "docs/watchtower.md",
    "docs/resident-compute/README.md",
    "docs/operations",
    "docs/release-packaging.md",
)


def git_output(*args):
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True).stdout


def archive_files(revision):
    """Read regular, tracked files from one immutable Git revision."""
    raw = git_output("archive", "--format=tar", revision, *RELEASE_PATHS)
    files = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as release:
        for member in release.getmembers():
            if member.isdir():
                continue
            if not member.isfile():
                raise ValueError(f"Release contains unsupported non-file entry: {member.name}")
            stream = release.extractfile(member)
            if stream is None:
                raise ValueError(f"Cannot read release entry: {member.name}")
            files[member.name] = (stream.read(), member.mode & 0o777)
    if not files:
        raise ValueError("Selected revision contains no release files.")
    required = {"README.md", "Launch-Yggdrasil.pyw", "Launch-Yggdrasil.cmd",
                "yggdrasil/__main__.py", "web/index.html", "web/style.css"}
    missing = sorted(required - files.keys())
    if missing:
        raise ValueError("Release is missing required files: " + ", ".join(missing))
    forbidden = [name for name in files if name.startswith(("data/", "tests/", "evidence/"))
                 or name.endswith((".sqlite", ".sqlite3", ".db", ".db-wal", ".db-shm"))]
    if forbidden:
        raise ValueError("Release includes test or runtime state: " + ", ".join(forbidden[:8]))
    return files


def release_manifest(version, revision, files):
    return {
        "format": 1,
        "application": "YGGDRASIL",
        "version": version,
        "source_commit": revision,
        "files": {name: {"bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
                  for name, (payload, _mode) in sorted(files.items())},
    }


def build(output, version, revision="HEAD"):
    if not VERSION_RE.fullmatch(version):
        raise ValueError("Version may contain only letters, digits, dots, underscores and hyphens.")
    output = Path(output).resolve()
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite an existing release package: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    full_revision = git_output("rev-parse", "--verify", f"{revision}^{{commit}}").decode().strip()
    files = archive_files(full_revision)
    manifest = (json.dumps(release_manifest(version, full_revision, files), sort_keys=True,
                           indent=2) + "\n").encode("utf-8")
    prefix = f"YGGDRASIL-{version}-{full_revision[:12]}/"
    with ZipFile(output, "x", compression=ZIP_DEFLATED, compresslevel=9) as bundle:
        for name, (payload, mode) in sorted(files.items()):
            info = ZipInfo(prefix + name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = (mode & 0xFFFF) << 16
            bundle.writestr(info, payload, compress_type=ZIP_DEFLATED, compresslevel=9)
        info = ZipInfo(prefix + "release.json", date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = ZIP_DEFLATED
        info.create_system = 3
        info.external_attr = 0o100644 << 16
        bundle.writestr(info, manifest, compress_type=ZIP_DEFLATED, compresslevel=9)
    return {
        "version": version,
        "source_commit": full_revision,
        "package": str(output),
        "package_bytes": output.stat().st_size,
        "package_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
        "file_count": len(files) + 1,
        "release_manifest": json.loads(manifest),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--revision", default="HEAD")
    parser.add_argument("--output", type=Path, required=True,
                        help="New ZIP path; existing packages are never overwritten.")
    args = parser.parse_args()
    try:
        result = build(args.output, args.version, args.revision)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    print(json.dumps({key: value for key, value in result.items() if key != "release_manifest"}, indent=2))


if __name__ == "__main__":
    main()
