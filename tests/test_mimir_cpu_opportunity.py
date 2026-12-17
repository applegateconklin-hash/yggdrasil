from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest

from tests.support import MockProvider
from tools.mimir_cpu_opportunity import arm, fixture


class CPUOpportunityHarnessTests(unittest.TestCase):
    def test_same_sealed_checkpoint_and_runtime_for_both_variants(self):
        class CancelAwareProvider(MockProvider):
            def __init__(self):
                super().__init__()
                self.stopped = False

            def complete(self, *args, **kwargs):
                if self.stopped:
                    raise RuntimeError("A stopped simulation cannot reuse its provider.")
                return super().complete(*args, **kwargs)

            def cancel(self):
                self.stopped = True

        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, source_hash = fixture(root, "journals")
            off_provider = CancelAwareProvider()
            off = arm(off_provider, source, source_hash, root / "off", False, time.time() + 1200)
            self.assertTrue(off_provider.stopped)
            on_provider = CancelAwareProvider()
            on = arm(on_provider, source, source_hash, root / "on", True, time.time() + 1200)
            self.assertTrue(on_provider.stopped)
            self.assertEqual((off["accepted"], on["accepted"]), (50, 50))
            self.assertEqual((off["source_sha256"], on["source_sha256"]), (source_hash, source_hash))
            self.assertEqual((off["measure"]["actions"], on["measure"]["actions"]), (50, 50))
            self.assertEqual(off["measure"]["kinds"], on["measure"]["kinds"])
            self.assertEqual((off["opportunities_enabled"], on["opportunities_enabled"]), (False, True))


if __name__ == "__main__":
    unittest.main()
