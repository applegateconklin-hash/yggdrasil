"""Read-only inventory for a separately confirmed YGGDRASIL runtime reset.

This tool makes no deletion decision. The resulting private manifest must be
reviewed and classified before any reset command can be authorized.
"""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import stat


def walk(root):
    stack = [root]
    while stack:
        parent = stack.pop()
        with os.scandir(parent) as entries:
            for entry in entries:
                path = Path(entry.path)
                info = entry.stat(follow_symlinks=False)
                redirected = entry.is_symlink() or bool(info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
                if redirected:
                    yield {"path": str(path), "kind": "redirected", "bytes": None,
                           "review": "Never follow or delete before manual ownership review."}
                elif entry.is_dir(follow_symlinks=False):
                    stack.append(path)
                else:
                    yield {"path": str(path), "kind": "file", "bytes": info.st_size,
                           "review": "Ownership and deletion scope not yet approved."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", action="append", required=True, type=Path,
                        help="Explicit YGGDRASIL runtime root; repeat for each location")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    roots = []
    files = []
    for candidate in args.root:
        root = candidate.absolute()
        if not root.is_dir() or root.is_symlink() or root.resolve() != root:
            raise SystemExit(f"Root is missing or redirected: {root}")
        roots.append(str(root))
        files.extend(walk(root))
    report = {"created_utc": datetime.now(timezone.utc).isoformat(), "mode": "read-only dry run",
              "roots": roots, "files": sorted(files, key=lambda item: item["path"].casefold()),
              "total_bytes": sum(item["bytes"] or 0 for item in files),
              "deletion_authorized": False}
    output = args.output.absolute()
    if output.exists() or any(output.is_relative_to(Path(root)) for root in roots):
        raise SystemExit("Choose a new output path outside the inventoried roots.")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(output), "files": len(files), "bytes": report["total_bytes"],
                      "deletion_authorized": False}))


if __name__ == "__main__":
    main()
