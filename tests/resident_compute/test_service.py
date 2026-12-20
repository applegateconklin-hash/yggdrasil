"""Service-owned resource lifecycle tests use only disposable local roots."""
from pathlib import Path
import tempfile
import unittest

from resident_compute.runtime import WasiRuntime, SandboxUnavailable
from resident_compute.service import ServiceComputeResources


ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "resident_compute" / ".runtime"


class ServiceComputeResourcesTests(unittest.TestCase):
    def test_execution_is_disabled_without_creating_service_state_by_default(self):
        with tempfile.TemporaryDirectory(prefix="ygg-compute-service-off-") as temporary:
            root = Path(temporary) / "service"
            service = ServiceComputeResources(root, bundled_runtime=ASSETS)
            self.assertFalse(service.laboratory_enabled)
            self.assertIsNone(service.runtime)
            self.assertIsNone(service.admission)
            self.assertEqual(service.worker_options(), {})
            self.assertFalse(root.exists())

    def test_enabled_service_owns_verified_runtime_and_persistent_shared_ledger(self):
        source = WasiRuntime(None, ASSETS / "python-wasi/python.wasm", ASSETS / "python-wasi/lib")
        if not source.available():
            self.skipTest("Pinned CPython-WASI bundle is not bootstrapped in this checkout")
        with tempfile.TemporaryDirectory(prefix="ygg-compute-service-on-") as temporary:
            root = Path(temporary) / "service"
            first = ServiceComputeResources(root, bundled_runtime=ASSETS, laboratory_enabled=True,
                                            host_programs=2, per_world=1, per_resident=1)
            self.assertTrue(first.runtime.available())
            self.assertNotEqual(first.runtime.python_wasm, source.python_wasm)
            options = first.worker_options()
            self.assertEqual(options["compute_admission"]["path"], str(first.admission.path))
            self.assertEqual(first.status()["admission"]["host_active"], 0)
            runtime_path = first.runtime.python_wasm
            ledger_path = first.admission.path
            first.close()
            restarted = ServiceComputeResources(root, bundled_runtime=ASSETS, laboratory_enabled=True,
                host_programs=2, per_world=1, per_resident=1)
            self.assertEqual(restarted.runtime.python_wasm, runtime_path)
            self.assertEqual(restarted.admission.path, ledger_path)
            self.assertEqual(restarted.status()["admission"]["host_active"], 0)

    def test_service_refuses_modified_owned_runtime(self):
        source = WasiRuntime(None, ASSETS / "python-wasi/python.wasm", ASSETS / "python-wasi/lib")
        if not source.available():
            self.skipTest("Pinned CPython-WASI bundle is not bootstrapped in this checkout")
        with tempfile.TemporaryDirectory(prefix="ygg-compute-service-corrupt-") as temporary:
            root = Path(temporary) / "service"
            service = ServiceComputeResources(root, bundled_runtime=ASSETS, laboratory_enabled=True)
            service.close()
            target = root / "runtime-v1/python-wasi/python.wasm"
            target.write_bytes(target.read_bytes() + b"corrupt")
            with self.assertRaises(SandboxUnavailable):
                ServiceComputeResources(root, bundled_runtime=ASSETS, laboratory_enabled=True)


if __name__ == "__main__":
    unittest.main()
