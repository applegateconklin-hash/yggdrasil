"""Create a code-only, hash-manifested replica of the installed 044 release."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path


REQUIRED = ("yggdrasil", "web", "tools", "Launch-World-Lab.pyw")
DATA_NAMES = {"data", ".git", "__pycache__"}
OVERRIDE = '''# Rehearsal-only overrides; defaults preserve the installed launcher behavior.
ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("YGGDRASIL_REHEARSAL_DATA", ROOT / "data" / "world.sqlite3"))
PORT = int(os.environ.get("YGGDRASIL_REHEARSAL_PORT", "8765"))
OLLAMA_PORT = int(os.environ.get("YGGDRASIL_REHEARSAL_OLLAMA_PORT", "11434"))
ORIGIN = f"http://127.0.0.1:{PORT}"
'''


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def create_replica(source: Path, destination: Path):
    source = source.resolve(strict=True)
    if destination.exists():
        raise FileExistsError(destination)
    for name in REQUIRED:
        if not (source / name).exists():
            raise RuntimeError(f"Installed release is missing {name}")
    destination.mkdir(parents=True)
    records = []
    for name in REQUIRED:
        src = source / name
        dst = destination / name
        if src.is_symlink():
            raise RuntimeError(f"Refusing reparse/symlink source: {name}")
        if src.is_dir():
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns(*DATA_NAMES), symlinks=False)
            files = [p for p in dst.rglob("*") if p.is_file()]
            for p in files:
                relative = p.relative_to(dst).as_posix()
                original = src / relative
                records.append({"path": f"{name}/{relative}", "sha256": sha(original)})
        else:
            shutil.copy2(src, dst)
            records.append({"path": name, "sha256": sha(src)})
    launcher = destination / "Launch-World-Lab.pyw"
    text = launcher.read_text(encoding="utf-8")
    old = ('ROOT = Path(__file__).resolve().parent\nDATA = ROOT / "data" / "world.sqlite3"\n'
           'PORT = 8765\nOLLAMA_PORT = 11434\nORIGIN = f"http://127.0.0.1:{PORT}"\n')
    if text.count(old) != 1:
        raise RuntimeError("Installed launcher constants differ; refusing unverified replica patch")
    launcher.write_text(text.replace(old, OVERRIDE, 1), encoding="utf-8")
    records.append({"path": "Launch-World-Lab.pyw", "source_sha256": sha(source / "Launch-World-Lab.pyw"),
                    "replica_sha256": sha(launcher), "override": "YGGDRASIL_REHEARSAL_*"})
    manifest = {"kind": "disposable-code-replica", "source_file_count": len(records), "files": records}
    (destination / "replica-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    result = create_replica(args.source, args.destination)
    print(json.dumps({"destination": str(args.destination.resolve()), "files": result["source_file_count"]}))


if __name__ == "__main__":
    main()
