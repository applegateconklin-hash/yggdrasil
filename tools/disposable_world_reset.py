"""Reset a marked disposable World Laboratory root; cannot target an owner install.

Owner runtime deletion is intentionally unavailable until its separate scope is
classified and expressly approved. This helper qualifies the reset mechanics.
"""

from contextlib import ExitStack
import os
from pathlib import Path
import shutil

from yggdrasil.store import FileLease
from yggdrasil.world_manager import directory


MARKER = ".yggdrasil-disposable-reset-allowed"


def _check_tree(path):
    if not path.exists():
        return
    if path.is_symlink() or os.path.isjunction(path) or path.resolve(strict=True) != path:
        raise RuntimeError("A reset target is redirected.")
    if path.is_dir():
        for parent, folders, files in os.walk(path, followlinks=False):
            for name in folders + files:
                entry = Path(parent) / name
                if entry.is_symlink() or os.path.isjunction(entry):
                    raise RuntimeError("A reset target contains a redirected path.")


def reset(root, *, confirm=False):
    root = Path(root).absolute()
    if not root.is_dir() or root.resolve(strict=True) != root or not (root / MARKER).is_file():
        raise RuntimeError("Only an explicitly marked disposable world root can be reset.")
    base = root / "world.sqlite3"
    manager = directory(base)
    lab = root / ".test-lab"
    targets = [manager, lab / "runs", lab / "lab.sqlite3"]
    targets.extend(path for path in root.iterdir() if path.name.startswith("world.sqlite3"))
    targets = [path for path in targets if path.exists()]
    if any(path.parent != root and not path.is_relative_to(manager) and not path.is_relative_to(lab)
           for path in targets):
        raise RuntimeError("Reset target escaped the marked root.")
    for path in targets:
        _check_tree(path)
    if not confirm:
        return {"targets": [str(path) for path in targets], "deleted": False}
    with ExitStack() as locks:
        lock_paths = {base.with_suffix(base.suffix + ".lock"), manager / "manager.lock",
                      lab / "worker.lock"}
        for tree in [manager, lab / "runs"]:
            if tree.is_dir():
                lock_paths.update(tree.rglob("*.lock"))
        for path in lock_paths:
            if path.exists():
                try:
                    locks.callback(FileLease(path).close)
                except OSError as exc:
                    raise RuntimeError("A disposable world or worker is active; reset refused.") from exc
    for path in targets:
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    return {"targets": [str(path) for path in targets], "deleted": True}
