from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest

from tests.support import MockProvider
from tools.mimir_cpu_opportunity import arm, fixture


class CPUOpportunityHarnessTests(unittest.TestCase):
    def test_same_sealed_checkpoint_and_runtime_for_both_variants(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, source_hash = fixture(root, "journals")
            off = arm(MockProvider(), source, source_hash, root / "off", False, time.time() + 1200)
            on = arm(MockProvider(), source, source_hash, root / "on", True, time.time() + 1200)
            self.assertEqual((off["accepted"], on["accepted"]), (50, 50))
            self.assertEqual((off["source_sha256"], on["source_sha256"]), (source_hash, source_hash))
            self.assertEqual((off["measure"]["actions"], on["measure"]["actions"]), (50, 50))
            self.assertEqual(off["measure"]["kinds"], on["measure"]["kinds"])
            self.assertEqual((off["opportunities_enabled"], on["opportunities_enabled"]), (False, True))


if __name__ == "__main__":
    unittest.main()
