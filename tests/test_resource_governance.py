import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import psutil

from yggdrasil.resource_governance import AdmissionRefused, ResourceGovernance, GIB


class Memory:
    total = 128 * GIB
    available = 96 * GIB


class Telemetry:
    NoSuchProcess = psutil.NoSuchProcess
    AccessDenied = psutil.AccessDenied

    def virtual_memory(self):
        return Memory()

    def Process(self, pid):
        if pid == 99999999:
            raise psutil.NoSuchProcess(pid)
        return psutil.Process(pid)


class ResourceGovernanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.gov = ResourceGovernance(Path(self.temp.name) / "resources.sqlite3", telemetry=Telemetry())

    def tearDown(self):
        self.temp.cleanup()

    def test_defaults_and_class_priority_are_visible(self):
        status = self.gov.status()
        self.assertEqual(status["requested_policy"]["max_running_worlds"], 3)
        self.assertEqual(status["requested_policy"]["minimum_available_bytes"], 16 * GIB)
        self.assertEqual(self.gov.effective_priority("resident", "permanent"), 60)
        self.assertEqual(self.gov.effective_priority("lab", "test_lab"), 0)

    def test_admission_counts_primary_and_releases_after_process_exit(self):
        me = psutil.Process()
        first = self.gov.reserve("world-one", "permanent", "primary-runtime")
        self.gov.activate(first["id"], me.pid, me.create_time(), "runtime-one")
        second = self.gov.reserve("world-two", "test")
        self.gov.activate(second["id"], me.pid, me.create_time(), "runtime-two")
        third = self.gov.reserve("world-three", "test_lab")
        self.gov.activate(third["id"], me.pid, me.create_time(), "runtime-three")
        with self.assertRaises(AdmissionRefused) as refused:
            self.gov.reserve("world-four", "test")
        self.assertEqual(refused.exception.code, "world_limit")
        self.assertEqual(len(self.gov.status()["world_workers"]["items"]), 3)
        self.gov.release(second["id"])
        self.assertEqual(self.gov.status()["world_workers"]["running_or_reserved"], 2)

    def test_duplicate_world_and_budget_are_rejected_without_reservation(self):
        first = self.gov.reserve("world-one", "test", reservation_bytes=8 * GIB)
        with self.assertRaises(AdmissionRefused) as duplicate:
            self.gov.reserve("world-one", "test")
        self.assertEqual(duplicate.exception.code, "already_reserved")
        with self.assertRaises(AdmissionRefused) as budget:
            self.gov.reserve("world-two", "test", reservation_bytes=9 * GIB)
        self.assertEqual(budget.exception.code, "aggregate_memory")
        self.assertEqual(self.gov.reservation("world-two"), None)

    def test_policy_validation_and_override(self):
        policy = self.gov.policy()
        policy["class_priorities"]["permanent"] = 75
        self.gov.configure(policy)
        self.assertEqual(self.gov.effective_priority("resident", "permanent"), 75)
        self.gov.set_priority("resident", -10)
        self.assertEqual(self.gov.effective_priority("resident", "permanent", 90), -10)
        self.gov.set_priority("resident", None)
        self.assertEqual(self.gov.effective_priority("resident", "permanent"), 75)
        with self.assertRaises(ValueError):
            self.gov.configure({**policy, "max_running_worlds": 0})

    def test_management_reopen_reconciles_dead_worker_identity(self):
        dead_pid = 99999999
        first = self.gov.reserve("world-one", "test")
        with closing(self.gov.connect()) as db, db:
            db.execute("UPDATE reservations SET process_pid=?,process_created=? WHERE id=?",
                       (dead_pid, 1.0, first["id"]))
        reopened = ResourceGovernance(self.gov.path, telemetry=Telemetry())
        self.assertEqual(reopened.status()["world_workers"]["running_or_reserved"], 0)
        self.assertIsNone(reopened.reservation("world-one"))


if __name__ == "__main__":
    unittest.main()
