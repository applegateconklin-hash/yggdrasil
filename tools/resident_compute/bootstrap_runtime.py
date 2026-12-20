"""Acquire pinned project-local Wasmtime and CPython-WASI release assets."""

import hashlib
import shutil
import urllib.request
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2] / "resident_compute" / ".runtime"
ASSETS = (
    ("python-wasi.zip", "https://github.com/brettcannon/cpython-wasi-build/releases/download/v3.13.15/"
     "python-3.13.15-wasi_sdk-24.zip",
     "67e1c32a85d5e0600c0939f5fd4023ca0127f1a9e81f5499697467bda67af78d", "python-wasi"),
)


def bootstrap(root=ROOT):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    for filename, url, digest, directory in ASSETS:
        archive = root / filename
        if not archive.is_file() or hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
            temp = root / (filename + ".partial")
            try:
                with urllib.request.urlopen(url, timeout=30) as response, temp.open("wb") as output:
                    shutil.copyfileobj(response, output)
                if hashlib.sha256(temp.read_bytes()).hexdigest() != digest:
                    raise RuntimeError(f"Release digest mismatch: {filename}")
                temp.replace(archive)
            finally:
                temp.unlink(missing_ok=True)
        destination = root / directory
        if destination.exists():
            continue
        staging = root / (directory + ".partial")
        try:
            staging.mkdir()
            with zipfile.ZipFile(archive) as bundle:
                for item in bundle.infolist():
                    name = item.filename.replace("\\", "/")
                    parts = name.split("/")
                    if name.startswith("/") or any(part == ".." for part in parts):
                        raise RuntimeError("Release archive has an unsafe path")
                    target = staging.joinpath(*parts)
                    if item.is_dir():
                        target.mkdir(parents=True, exist_ok=True)
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with bundle.open(item) as source, target.open("wb") as output:
                            shutil.copyfileobj(source, output)
            staging.replace(destination)
        finally:
            if staging.exists():
                shutil.rmtree(staging)
    print("Pinned runtime available at", root)


if __name__ == "__main__":
    bootstrap()
    import sys
    sys.path.insert(0, str(ROOT.parents[1]))
    from tools.resident_compute.build_quota_wasi_host import build
    build()
