"""Per-arm journal policy uses the ordinary action engine in disposable runs."""

import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest

from yggdrasil.test_lab import TestLab, validate_config
from yggdrasil.store import Store


def config():
    flags = dict.fromkeys(("memory", "working", "procedural", "curiosity", "interests",
                           "intentions", "learning"), True)
    return {"name": "Journal policy comparison", "model": "mock:fixture", "device": "mock",
            "cpu_threads": 8, "context": 4096, "tokens": 640, "temperature": .65,
            "thinking": False, "decisions": 3, "fixture": "fresh", "speed": "fast",
            "arms": [{"name": name, "opportunities": True, "habituation": False,
                      "cognitive": flags.copy(), "journal_limit": limit}
                     for name, limit in (("Unlimited", None), ("Ten per hour", 10))]}


class JournalLabTests(unittest.TestCase):
    def test_validation_bounds_and_legacy_unlimited(self):
        sample = config()
        for value in (0, 1000, None):
            sample["arms"][1]["journal_limit"] = value
            self.assertEqual(validate_config(sample, mock_enabled=True)["arms"][1]["journal_limit"], value)
        for value in (-1, 1001, True, "10"):
            sample["arms"][1]["journal_limit"] = value
            with self.assertRaises(ValueError):
                validate_config(sample, mock_enabled=True)
        del sample["arms"][1]["journal_limit"]
        self.assertIsNone(validate_config(sample, mock_enabled=True)["arms"][1]["journal_limit"])

    def test_matched_fresh_run_persists_independent_policies(self):
        with TemporaryDirectory() as folder:
            lab = TestLab(Path(folder) / "lab", mock_enabled=True)
            saved = lab.save({"config": config()})
            run_id = lab.start({"config_id": saved["id"], "request_id": "a" * 32})["id"]
            lab.process.wait(timeout=30)
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                status = lab.status(run_id)
                if status["state"] in {"COMPLETE", "BLOCKED", "FAILED", "CANCELLED"}:
                    break
                time.sleep(.1)
            self.assertEqual(status["state"], "COMPLETE", status.get("error"))
            self.assertEqual(len(status["arms"]), 2)
            for index, limit in ((1, None), (2, 10)):
                arm = status["arms"][index - 1]
                self.assertEqual(arm["journal_policy"]["limit"], limit)
                self.assertEqual(arm["config"]["journal_limit"], limit)
                self.assertEqual(arm["fixture_sha256"], status["fixture_sha256"])
                self.assertIsInstance(arm["blocked_journal_opportunities"], list)
                with closing(Store(lab.root / "runs" / run_id / f"arm-{index}" / "world.sqlite3", create=False)) as store:
                    state = store.state(store.db)
                    self.assertEqual(state["config"]["behavior"], {"version": 1, "journal_limit": limit})
                    self.assertTrue(state["config"]["welcome_letter"])
            report = (lab.root / "runs" / run_id / "report.md").read_text(encoding="utf-8")
            self.assertIn("Journal limit/hour", report)
            self.assertIn("Unlimited", report)

    def test_exhausted_policy_records_subsequent_selected_action(self):
        with TemporaryDirectory() as folder:
            lab = TestLab(Path(folder) / "lab", mock_enabled=True)
            sample = config()
            sample["arms"] = [dict(sample["arms"][0], journal_limit=0)]
            saved = lab.save({"config": sample})
            run_id = lab.start({"config_id": saved["id"], "request_id": "b" * 32})["id"]
            lab.process.wait(timeout=30)
            state = lab.status(run_id)
            self.assertEqual(state["state"], "COMPLETE", state.get("error"))
            blocked = state["arms"][0]["blocked_journal_opportunities"]
            self.assertTrue(blocked)
            self.assertTrue(all(row["selected_action"] != "reflect" for row in blocked))
            self.assertTrue(all(row["next_tick"] is None for row in blocked))
            actions = lab.actions(run_id, 1)["actions"]
            self.assertEqual({row["event_id"] for row in blocked},
                             {row["event_id"] for row in actions if row["journal_policy"]["remaining"] == 0})


if __name__ == "__main__":
    unittest.main()
