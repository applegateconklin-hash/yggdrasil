"""Disposable, network-free checks of the persisted Archive receipt contract."""

from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from tests.support import MockProvider, until
from tools.mimir_accelerated import VirtualClock, run_until_actions
from tools.preserve import application_rows
from yggdrasil.internet_archive import ArchiveError
from yggdrasil.knowledge import LocalArchive
from yggdrasil.research import Research, initialize
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


INFO = {"id": "public-fixture", "title": "Glass and starlight", "author": "Public Author",
        "subject": "Astronomy", "published": "1912", "publisher": "", "description": "Studies of light.",
        "rights": "https://creativecommons.org/publicdomain/mark/1.0/",
        "url": "https://archive.org/details/public-fixture", "provenance": "Local test record"}


class NoNetwork:
    def __init__(self, *args, **kwargs):
        pass

    def __getattr__(self, name):
        raise AssertionError(f"Unexpected outbound request: {name}")


class FixtureClient(NoNetwork):
    def search(self, field, term, page, model):
        return {"books": [INFO], "more": False}


class ArchiveReceiptTests(unittest.TestCase):
    @staticmethod
    def persisted(store):
        tables = {"world", "events", "ia_jobs", "ia_runtime", "ia_books", "ia_text",
                  "ia_search_cache", "ia_history", "ia_bookmarks", "ia_notes"}
        with store.lock:
            return application_rows(store.db, tables)

    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name) / "fixture.sqlite3"
        self.clock = VirtualClock()
        store = Store(self.path, terrain_seed=2847)
        with store.transaction() as db:
            state = store.state(db)
            state["config"].update(interval=5, retries=0, paused=False, sky_mode="independent")
            store.save(db, state)
        self.provider = MockProvider()
        self.sim = Simulation(
            store, self.provider, LocalArchive(), clock=self.clock, controlled=True,
            research_factory=lambda owned, settings, **_:
                Research(owned, settings, clock=self.clock, client_factory=NoNetwork, held=True))
        self.addCleanup(self.sim.stop)
        self.decide("awaken", title="Alder", body="I am beginning here.")
        self.sim.admin("archive-access", {"enabled": True})

    def decide(self, choice, **fields):
        self.provider.outputs.append({"choice": choice, **fields})
        self.sim.advance_to_ready()
        self.sim.controlled_decision()

    def request(self):
        self.decide("ia_search", topic="astronomy")
        with self.sim.store.lock:
            row = self.sim.store.db.execute(
                "SELECT * FROM ia_jobs WHERE status='queued'").fetchone()
        self.assertIsNotNone(row)
        self.assertIsNone(self.sim.research.worker)
        return row["event"]

    def claim(self):
        # The exact transactional claim used by Research.run, without a thread
        # or a network client. Receipt timing is deliberately controlled here.
        with self.sim.store.transaction() as db:
            row = db.execute("SELECT * FROM ia_jobs WHERE status='queued' AND next_at<=? LIMIT 1",
                             (self.clock(),)).fetchone()
            self.assertIsNotNone(row)
            task = dict(row)
            db.execute("UPDATE ia_jobs SET status='running',attempts=attempts+1 WHERE event=?",
                       (row["event"],))
        return task

    def events(self, *kinds):
        with self.sim.store.lock:
            return [tuple(row) for row in self.sim.store.db.execute(
                "SELECT id,kind FROM events WHERE kind IN (" +
                ",".join("?" for _ in kinds) + ") ORDER BY id", kinds)]

    def test_success_and_empty_receipts_precede_next_model_observation(self):
        request = self.request()
        task = self.claim()
        self.sim.research.accept(task, {"books": [INFO], "more": False})
        self.sim.research.accept(task, {"books": [INFO], "more": False})
        events = self.events("ia_search", "archive_result")
        self.assertEqual([kind for _, kind in events], ["ia_search", "archive_result"])
        self.assertEqual(events[0][0], request)
        self.decide("idle")
        self.assertEqual(self.provider.calls[-1]["research"]["results"][0]["id"], INFO["id"])
        with self.sim.store.lock:
            self.assertFalse(self.sim.research.pending())
            self.assertEqual(self.sim.store.db.execute(
                "SELECT count(*) FROM ia_books").fetchone()[0], 1)

    def test_empty_result_is_a_committed_receipt_without_fabricated_book(self):
        self.request()
        self.sim.research.accept(self.claim(), {"books": [], "more": False})
        self.decide("idle")
        self.assertEqual(self.provider.calls[-1]["research"]["results"], [])
        self.assertEqual(len(self.events("archive_result")), 1)
        with self.sim.store.lock:
            self.assertEqual(self.sim.store.db.execute(
                "SELECT count(*) FROM ia_books").fetchone()[0], 0)

    def test_temporary_timeout_retry_and_final_error_order(self):
        request = self.request()
        task = self.claim()
        self.sim.research.reject(task, ArchiveError("Timed out", temporary=True))
        with self.sim.store.lock:
            row = self.sim.store.db.execute(
                "SELECT status,attempts,next_at FROM ia_jobs WHERE event=?", (request,)).fetchone()
            self.assertEqual((row["status"], row["attempts"]), ("queued", 1))
            self.assertAlmostEqual(row["next_at"] - self.clock(), 25)
            retry_at = row["next_at"]
        self.sim.research.accept(task, {"books": [INFO], "more": False})
        self.assertEqual(self.events("archive_result"), [])
        self.sim.advance_controlled(retry_at)
        retried = self.claim()
        before_stale = self.persisted(self.sim.store)
        self.sim.research.accept(task, {"books": [INFO], "more": False})
        self.sim.research.reject(task, ArchiveError("Old failure", temporary=True))
        self.assertEqual(self.persisted(self.sim.store), before_stale)
        with self.sim.store.lock:
            self.assertEqual(tuple(self.sim.store.db.execute(
                "SELECT status,attempts FROM ia_jobs WHERE event=?", (request,)).fetchone()),
                             ("running", 2))
        self.sim.research.reject(retried, ArchiveError("No eligible response"))
        self.assertEqual([kind for _, kind in self.events("ia_search", "archive_unavailable")],
                         ["ia_search", "archive_unavailable"])
        self.assertEqual(self.events("archive_result"), [])

    def test_restart_requeues_running_job_and_ignores_stale_receipt(self):
        request = self.request()
        old_task = self.claim()
        self.sim.stop()
        reopened = Store(self.path, create=False)
        research = Research(reopened, clock=self.clock, client_factory=NoNetwork, held=True)
        try:
            with reopened.lock:
                row = reopened.db.execute(
                    "SELECT status,attempts FROM ia_jobs WHERE event=?", (request,)).fetchone()
                self.assertEqual(tuple(row), ("queued", 1))
            research.accept(old_task, {"books": [INFO], "more": False})
            with reopened.lock:
                self.assertEqual(reopened.db.execute(
                    "SELECT count(*) FROM ia_books").fetchone()[0], 0)
                task = dict(reopened.db.execute(
                    "SELECT * FROM ia_jobs WHERE event=?", (request,)).fetchone())
            with reopened.transaction() as db:
                db.execute("UPDATE ia_jobs SET status='running',attempts=attempts+1 WHERE event=?",
                           (request,))
            before_stale = self.persisted(reopened)
            research.accept(old_task, {"books": [INFO], "more": False})
            research.reject(old_task, ArchiveError("Old failure"))
            self.assertEqual(self.persisted(reopened), before_stale)
            with reopened.lock:
                self.assertEqual(tuple(reopened.db.execute(
                    "SELECT status,attempts FROM ia_jobs WHERE event=?", (request,)).fetchone()),
                                 ("running", 2))
            research.accept(task, {"books": [INFO], "more": False})
            with reopened.lock:
                self.assertEqual(reopened.db.execute(
                    "SELECT count(*) FROM ia_books").fetchone()[0], 1)
        finally:
            research.close()
            reopened.close()

    def test_cancelled_late_receipt_is_ignored_and_harness_stays_fail_closed(self):
        self.request()
        task = self.claim()
        self.sim.admin("archive-access", {"enabled": False})
        self.sim.research.accept(task, {"books": [INFO], "more": False})
        self.assertEqual(self.events("archive_result"), [])
        with self.sim.store.lock:
            self.assertEqual(self.sim.store.db.execute(
                "SELECT count(*) FROM ia_books").fetchone()[0], 0)

        # No receipt clock is integrated with run_until_actions yet. Its
        # explicit failure is safer than silently treating a queued request
        # as completed in an accelerated behavioral comparison.
        self.sim.admin("archive-access", {"enabled": True})
        self.provider.outputs.extend([{"choice": "ia_search", "topic": "astronomy"}])
        with self.assertRaisesRegex(RuntimeError, "separate receipt driver"):
            run_until_actions(self.sim, target=50, wall_limit=10)

    def test_worker_and_manual_receipt_use_same_persisted_result_contract(self):
        with TemporaryDirectory() as root:
            base = Path(root)
            seed = base / "seed.sqlite3"
            store = Store(seed, terrain_seed=2847)
            with store.transaction() as db:
                initialize(db)
                state = store.state(db)
                request = store.event(db, state, "inhabitant", "ia_search",
                                      "Requested public Internet Archive results.",
                                      choice="ia_search", public_search="astronomy")
                db.execute("UPDATE ia_runtime SET enabled=1 WHERE id=1")
                db.execute("INSERT INTO ia_jobs(event,action,argument,page,model) VALUES "
                           "(?,'ia_search','astronomy',1,'mock:primary')", (request,))
            store.close()
            ordinary_path, manual_path = base / "ordinary.sqlite3", base / "manual.sqlite3"
            shutil.copy2(seed, ordinary_path)
            shutil.copy2(seed, manual_path)

            ordinary_store = Store(ordinary_path, create=False)
            ordinary = Research(ordinary_store, clock=lambda: 0,
                                client_factory=FixtureClient)
            try:
                until(lambda: not ordinary.pending())
                with ordinary_store.lock:
                    ordinary_record = (
                        [tuple(row) for row in ordinary_store.db.execute(
                            "SELECT kind,details FROM events WHERE kind='archive_result'")],
                        ordinary_store.db.execute(
                            "SELECT last_results FROM ia_runtime WHERE id=1").fetchone()[0],
                        ordinary_store.db.execute("SELECT count(*) FROM ia_books").fetchone()[0],
                        ordinary_store.db.execute(
                            "SELECT status FROM ia_jobs WHERE event=?", (request,)).fetchone()[0])
            finally:
                ordinary.close()
                ordinary_store.close()

            manual_store = Store(manual_path, create=False)
            manual = Research(manual_store, clock=lambda: 0, client_factory=NoNetwork, held=True)
            try:
                with manual_store.transaction() as db:
                    task = dict(db.execute(
                        "SELECT * FROM ia_jobs WHERE event=?", (request,)).fetchone())
                    db.execute("UPDATE ia_jobs SET status='running',attempts=attempts+1 WHERE event=?",
                               (request,))
                manual.accept(task, {"books": [INFO], "more": False})
                with manual_store.lock:
                    manual_record = (
                        [tuple(row) for row in manual_store.db.execute(
                            "SELECT kind,details FROM events WHERE kind='archive_result'")],
                        manual_store.db.execute(
                            "SELECT last_results FROM ia_runtime WHERE id=1").fetchone()[0],
                        manual_store.db.execute("SELECT count(*) FROM ia_books").fetchone()[0],
                        manual_store.db.execute(
                            "SELECT status FROM ia_jobs WHERE event=?", (request,)).fetchone()[0])
                self.assertEqual(manual_record, ordinary_record)
            finally:
                manual.close()
                manual_store.close()


if __name__ == "__main__":
    unittest.main()
