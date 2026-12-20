"""Service-owned, opt-in runtime assets and shared admission ledger."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

from .admission import HostAdmission
from .runtime import SandboxUnavailable, WasiRuntime


class ServiceComputeResources:
    """Own immutable runtime copies and one durable host admission ledger.

    Construction is inert unless laboratory execution is explicitly enabled.
    Runtime assets are copied atomically from a digest-validated project bundle
    into a service-owned root. This class never downloads assets or falls back
    to host Python.
    """
    contract = "ServiceComputeResourcesV1"
    contract_version = 1

    def __init__(self, root: Path, *, bundled_runtime: Path, laboratory_enabled: bool = False,
                 host_programs: int = 4, per_world: int = 2, per_resident: int = 1):
        requested_root = Path(root).absolute()
        if requested_root.exists() and requested_root.is_symlink():
            raise SandboxUnavailable("Service computing root is redirected")
        self.root = requested_root.parent.resolve() / requested_root.name
        self.bundled_runtime = Path(bundled_runtime).resolve()
        self.laboratory_enabled = laboratory_enabled
        self.runtime = None
        self.admission = None
        self._closed = False
        if type(laboratory_enabled) is not bool:
            raise ValueError("Laboratory execution must be explicitly enabled or disabled")
        if not laboratory_enabled:
            return
        self.root.mkdir(parents=True, exist_ok=True)
        if self.root.is_symlink():
            raise SandboxUnavailable("Service computing root is redirected")
        self._install_runtime()
        self.admission = HostAdmission(self.root / "admission" / "host.sqlite3",
            host_programs=host_programs, per_world=per_world, per_resident=per_resident)
        # Purge stale process reservations at service start. Active workers from
        # an earlier service incarnation cannot refresh old runtime IDs.
        self.admission.snapshot()

    @staticmethod
    def _sha(path: Path) -> str:
        with path.open("rb") as source:
            return hashlib.file_digest(source, "sha256").hexdigest()

    @classmethod
    def _inventory(cls, root: Path) -> dict:
        entries = {}
        count = 0
        total = 0
        for parent, folders, files in os.walk(root, followlinks=False):
            base = Path(parent)
            if any((base / item).is_symlink() for item in folders):
                raise SandboxUnavailable("Runtime bundle contains a redirected directory")
            folders.sort()
            for name in sorted(files):
                path = base / name
                if path.is_symlink() or not path.is_file():
                    raise SandboxUnavailable("Runtime bundle contains an unsafe entry")
                relative = path.relative_to(root).as_posix()
                size = path.stat().st_size
                total += size
                count += 1
                if count > 4096 or total > 768 * 1024 * 1024:
                    raise SandboxUnavailable("Runtime bundle exceeds service installation bounds")
                entries[relative] = {"size": size, "sha256": cls._sha(path)}
        return entries

    def _install_runtime(self) -> None:
        source = self.bundled_runtime
        if source.is_symlink() or (source / "python-wasi").is_symlink() or (source / "python-wasi.zip").is_symlink():
            raise SandboxUnavailable("Bundled runtime path is redirected")
        source_runtime = WasiRuntime(None, source / "python-wasi/python.wasm", source / "python-wasi/lib")
        if not source_runtime.available():
            raise SandboxUnavailable("Digest-verified bundled CPython-WASI assets are unavailable")
        destination = self.root / "runtime-v1"
        manifest_path = destination / "service-manifest-v1.json"
        if destination.exists():
            if destination.is_symlink() or not manifest_path.is_file():
                raise SandboxUnavailable("Existing service runtime has no valid ownership manifest")
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                raise SandboxUnavailable("Service runtime manifest is unreadable") from exc
            actual = self._inventory(destination)
            actual.pop("service-manifest-v1.json", None)
            if (not isinstance(manifest, dict) or manifest.get("contract") != self.contract
                    or manifest.get("contract_version") != 1
                    or manifest.get("files") != actual):
                raise SandboxUnavailable("Service-owned runtime files failed manifest verification")
        else:
            stage = Path(tempfile.mkdtemp(prefix="runtime-v1-", dir=self.root))
            try:
                shutil.copytree(source / "python-wasi", stage / "python-wasi", symlinks=False)
                shutil.copy2(source / "python-wasi.zip", stage / "python-wasi.zip")
                runtime = WasiRuntime(None, stage / "python-wasi/python.wasm", stage / "python-wasi/lib")
                if not runtime.available():
                    raise SandboxUnavailable("Copied CPython-WASI assets failed runtime validation")
                manifest = {"contract": self.contract, "contract_version": 1,
                            "files": self._inventory(stage)}
                temporary_manifest = stage / "service-manifest-v1.partial"
                temporary_manifest.write_text(json.dumps(manifest, sort_keys=True, separators=(",", ":")),
                                              encoding="utf-8")
                temporary_manifest.replace(stage / "service-manifest-v1.json")
                stage.replace(destination)
            finally:
                if stage.exists():
                    shutil.rmtree(stage)
        self.runtime = WasiRuntime(None, destination / "python-wasi/python.wasm",
                                   destination / "python-wasi/lib")
        if not self.runtime.available():
            raise SandboxUnavailable("Installed service runtime failed final digest validation")

    def status(self) -> dict:
        return {"contract": self.contract, "contract_version": 1,
                "laboratory_enabled": self.laboratory_enabled,
                "runtime_available": bool(self.runtime and self.runtime.available()),
                "runtime_root": str(self.root / "runtime-v1") if self.runtime else None,
                "admission_ledger": str(self.admission.path) if self.admission else None,
                "admission": self.admission.snapshot() if self.admission else None,
                "execution_default": "disabled"}

    def worker_options(self) -> dict:
        if not self.laboratory_enabled or self.runtime is None or self.admission is None:
            return {}
        return {"compute_runtime": {"python_wasm": str(self.runtime.python_wasm),
                                    "python_lib": str(self.runtime.python_lib)},
                "compute_admission": {"path": str(self.admission.path),
                    "host_programs": self.admission.host_programs,
                    "per_world": self.admission.per_world,
                    "per_resident": self.admission.per_resident}}

    def close(self) -> None:
        self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
