import hashlib
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from tests.support import MockProvider
from tools.mimir_accelerated import VirtualClock, run_until_actions
from yggdrasil.actions import offer
from yggdrasil.inference import MalformedOutput
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


class AcceleratedMimirTests(unittest.TestCase):
    def test_controlled_clock_crosses_fractional_activity_boundary(self):
        with TemporaryDirectory() as root:
            simulation, provider = self.make_simulation(root, [{"choice": "awaken", "title": "Alder",
                                                                 "body": "I am beginning here."}])
            with simulation.store.transaction() as db:
                state = simulation.store.state(db)
                state["activity"]["until"] = 1.0004
                simulation.store.save(db, state)
            simulation.advance_to_ready()
            self.assertGreaterEqual(simulation.tick(), 1.0004)
            simulation.controlled_decision()
            self.assertEqual(len(provider.calls), 1)
            simulation.stop()

    def make_simulation(self, root, outputs, *, latency=0):
        store = Store(Path(root) / "fixture.sqlite3", terrain_seed=2847)
        with store.transaction() as db:
            state = store.state(db)
            state["config"].update(interval=5, retries=0, paused=False, sky_mode="independent")
            store.save(db, state)
        provider = MockProvider(outputs)
        clock = VirtualClock()
        simulation = Simulation(store, provider, LocalArchive(), clock=clock,
                                controlled=True, inference_latency=lambda *_: latency)
        return simulation, provider

    def test_fifty_actions_have_deterministic_order_and_no_sleep(self):
        with TemporaryDirectory() as root:
            actions = [{"choice": "awaken", "title": "Alder", "body": "I am beginning here."},
                       {"choice": "inspect:bed"}, {"choice": "move:library"},
                       {"choice": "browse"}]
            actions += [{"choice": "idle"} for _ in range(46)]
            simulation, provider = self.make_simulation(root, actions, latency=1.25)
            report = run_until_actions(simulation, wall_limit=30)
            self.assertEqual((report["accepted"], report["cycles"], len(provider.calls)), (50, 50, 50))
            self.assertEqual(report["inference_seconds"], 62.5)
            self.assertLess(report["wall_seconds"], 30)
            self.assertGreater(report["activity_wait_seconds"], 0)
            self.assertEqual([row["kind"] for row in report["actions"][:4]],
                             ["awaken", "inspect", "move", "browse"])
            with simulation.store.lock:
                events = [dict(row) for row in simulation.store.db.execute(
                    "SELECT id,tick,kind FROM events WHERE kind IN ('move','resident_arrived','browse') ORDER BY id")]
            self.assertEqual([row["kind"] for row in events], ["move", "resident_arrived", "browse"])
            self.assertLessEqual(events[0]["tick"], events[1]["tick"])
            self.assertLessEqual(events[1]["tick"], events[2]["tick"])
            self.assertEqual(simulation.snapshot()["place"], "library")
            simulation.stop()

    def test_same_fixture_and_clock_produce_same_simulated_trace(self):
        with TemporaryDirectory() as parent:
            source = Path(parent) / "sealed.sqlite3"
            seed = Store(source, terrain_seed=2847)
            with seed.transaction() as db:
                state = seed.state(db)
                state["config"].update(interval=5, retries=0, paused=False, sky_mode="independent")
                seed.save(db, state)
            seed.close()

            def trial(index):
                root = Path(parent) / str(index)
                root.mkdir()
                target = root / "fixture.sqlite3"
                shutil.copy2(source, target)
                sealed_hash = hashlib.sha256(target.read_bytes()).hexdigest()
                outputs = [{"choice": "awaken", "title": "Alder", "body": "I am beginning here."}]
                outputs += [{"choice": "reflect", "title": "A note", "body": "A quiet observation."}
                            for _ in range(23)]
                outputs += [{"choice": "idle"} for _ in range(26)]
                simulation, provider = self.make_simulation(root, outputs, latency=2)
                report = run_until_actions(simulation, wall_limit=30)
                result = (sealed_hash, [(row["tick"], row["kind"]) for row in report["actions"]],
                          provider.calls[24]["activity_summary"], report["simulated_seconds"])
                simulation.stop()
                return result
            first = trial(1)
            second = trial(2)
        self.assertEqual(first, second)
        self.assertEqual(first[2]["consecutive_reflections"], 23)
        self.assertEqual(first[2]["last_different_action"]["action"], "awaken")

    def test_cutoff_and_restart_preserve_actions(self):
        with TemporaryDirectory() as root:
            simulation, _ = self.make_simulation(root, [{"choice": "awaken", "title": "Alder", "body": "Here."}])
            with self.assertRaises(TimeoutError):
                run_until_actions(simulation, simulated_limit=1, max_cycles=2)
            self.assertEqual(simulation.snapshot()["identity"]["name"], "Alder")
            simulation.stop()
            reopened = Store(Path(root) / "fixture.sqlite3", create=False)
            with reopened.lock:
                state = reopened.state(reopened.db)
                count = reopened.db.execute("SELECT count(*) FROM events WHERE origin='inhabitant'").fetchone()[0]
            self.assertEqual(state["identity"]["name"], "Alder")
            self.assertEqual(count, 1)
            reopened.close()

    def test_activity_completion_reading_and_intention_progress(self):
        with TemporaryDirectory() as root:
            simulation, provider = self.make_simulation(root, [], latency=.5)

            def drive(choice, **fields):
                simulation.advance_to_ready()
                provider.outputs.append({"choice": choice, **fields})
                simulation.controlled_decision()
                with simulation.store.lock:
                    return simulation.store.db.execute(
                        "SELECT id,tick,kind FROM events WHERE origin='inhabitant' ORDER BY id DESC LIMIT 1").fetchone()

            drive("awaken", title="Alder", body="I am beginning here.")
            draft = drive("draft", title="A bench", body="A first sketch.")
            artifact = f"draft-{draft['id']}"
            drive("intent_start", title="Bench sketch", body="I may revise this.", link="artifact:" + artifact)
            revision = drive("revise:" + artifact, title="A bench", body="A measured sketch.")
            drive("rest")
            departure = drive("move:library")
            simulation.advance_to_ready()
            with simulation.store.lock:
                arrived = simulation.store.db.execute(
                    "SELECT tick FROM events WHERE kind='resident_arrived' ORDER BY id DESC LIMIT 1").fetchone()[0]
            self.assertGreater(arrived, departure["tick"])
            provider.outputs.append({"choice": "browse"})
            simulation.controlled_decision()
            book = simulation.archive.browse()[0]["id"]
            read = drive("read:" + book)
            with simulation.store.lock:
                row = simulation.store.db.execute(
                    "SELECT details FROM events WHERE id=?", (read["id"],)).fetchone()
                progress = simulation.store.db.execute(
                    "SELECT page FROM reading_progress WHERE actor=? AND resource=?",
                    (simulation.store.resident_id, book)).fetchone()
            self.assertTrue(json.loads(row[0])["new_passage"])
            self.assertIsNotNone(progress)
            self.assertEqual(revision["kind"], "revise")
            with simulation.store.transaction() as db:
                state = simulation.world(db)
                offered = offer(
                    state, db, simulation.store, simulation.archive, simulation.habitat,
                    simulation.presence, simulation.research, simulation.ecology.animals)
                observed = json.loads(simulation.observation(db, state, offered))
            self.assertEqual(observed["intentions"][0]["progress"]["event_id"], revision["id"])
            simulation.stop()

    def test_retry_uses_virtual_delay_and_commits_once(self):
        with TemporaryDirectory() as root:
            outputs = [MalformedOutput("broken response"),
                       {"choice": "awaken", "title": "Alder", "body": "Here."}]
            outputs += [{"choice": "idle"} for _ in range(49)]
            simulation, provider = self.make_simulation(root, outputs, latency=.5)
            with simulation.store.transaction() as db:
                state = simulation.store.state(db)
                state["config"]["retries"] = 1
                simulation.store.save(db, state)
            result = run_until_actions(simulation, wall_limit=30)
            self.assertEqual((result["accepted"], result["cycles"], len(provider.calls)), (50, 50, 51))
            with simulation.store.lock:
                errors = simulation.store.db.execute(
                    "SELECT count(*) FROM events WHERE kind='malformed'").fetchone()[0]
            self.assertEqual(errors, 1)
            self.assertEqual(simulation.snapshot()["identity"]["name"], "Alder")
            simulation.stop()


if __name__ == "__main__":
    unittest.main()
