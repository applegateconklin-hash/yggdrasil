from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from tests.support import MockProvider, until
from tools.foundry_stock import STARTER, deliver_stock
from yggdrasil.server import LocalServer
from yggdrasil.actions import Rejected, finish
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


class FoundryTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "foundry.sqlite3"
        self.provider = MockProvider()
        self.reopen()
        self.step({"choice": "awaken", "title": "Alder", "body": "I visit the Foundry sometimes."})

    def reopen(self):
        store = Store(self.path)
        with store.transaction() as db:
            state = store.state(db)
            state["config"].update(paused=True, retries=0)
            store.save(db, state)
        self.sim = Simulation(store, self.provider, LocalArchive())
        self.addCleanup(self.sim.stop)

    def step(self, action):
        before = len(self.provider.calls)
        self.provider.outputs.append(action)
        self.sim.admin("step", {})
        until(lambda: len(self.provider.calls) > before and not self.sim.snapshot()["status"]["busy"])

    def payload(self, **fields):
        return {"world": self.sim.store.world_id, "material": "fasteners", "quantity": 250,
                "request_id": "receipt-fixture-one"} | fields

    def test_stock_is_additive_receipted_discovered_and_retained(self):
        self.step({"choice": "reflect", "title": "Original journal", "body": "An earlier entry."})
        with self.sim.store.lock:
            before = [tuple(row) for row in self.sim.store.db.execute("SELECT * FROM memories")]
            journal = self.sim.store.artifacts(self.sim.store.db)
        request = self.payload(note="For anything you decide to make.")
        receipt = self.sim.foundry_delivery(request)["receipt"]
        self.assertFalse(receipt["duplicate"])
        repeated = self.sim.foundry_delivery(request)["receipt"]
        self.assertTrue(repeated["duplicate"])
        self.assertEqual(receipt["id"], repeated["id"])
        with self.sim.store.lock:
            self.assertEqual([tuple(row) for row in self.sim.store.db.execute("SELECT * FROM memories")], before)
            self.assertEqual(self.sim.store.artifacts(self.sim.store.db), journal)
            self.assertEqual(self.sim.store.db.execute("SELECT count(*) FROM mail").fetchone()[0], 1)
        self.step({"choice": "idle"})
        self.assertNotIn("fasteners", self.provider.calls[-1]["inventory"])
        with self.sim.store.transaction() as db:
            state = self.sim.store.state(db)
            state["place"] = "workshop"
            finish(state, "idle", "At the Foundry")
            self.sim.store.save(db, state)
        self.step({"choice": "inspect:foundry_storage"})
        self.assertEqual(self.provider.calls[-1]["inventory"]["fasteners"], 250)
        self.assertTrue(any(event["kind"] == "foundry_stock_seen" for event in self.sim.snapshot()["events"]))
        self.sim.stop()
        self.reopen()
        stock = self.sim.foundry_stock()
        self.assertEqual(next(item["quantity"] for item in stock["stock"] if item["material"] == "fasteners"), 250)
        self.assertEqual(stock["deliveries"][0]["event_id"], receipt["id"])
        self.assertTrue(self.sim.foundry_delivery(request)["receipt"]["duplicate"])

    def test_grant_rejects_invalid_amounts_world_and_replayed_altered_input(self):
        for fields in ({"material": "shell"}, {"material": []}, {"quantity": 0}, {"quantity": -1},
                       {"quantity": True}, {"quantity": 251}, {"quantity": 1.5}, {"world": "wrong"},
                       {"request_id": "bad"}, {"note": "x" * 241}, {"request_mail": 23563}, {"owner": "someone"}):
            with self.subTest(fields=fields), self.assertRaises(Rejected):
                self.sim.foundry_delivery(self.payload(**fields))
        self.assertEqual(self.sim.foundry_stock()["deliveries"], [])
        self.sim.foundry_delivery(self.payload(quantity=15))
        with self.assertRaisesRegex(Rejected, "different receipt"):
            self.sim.foundry_delivery(self.payload(quantity=18))

    def test_starter_stock_reuses_normal_api_and_is_idempotent(self):
        server = LocalServer(0, self.sim)
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            world = self.sim.store.world_id
            first = deliver_stock(server.origin, world)
            second = deliver_stock(server.origin, world)
            self.assertTrue(all(not row["duplicate"] for row in first))
            self.assertTrue(all(row["duplicate"] for row in second))
            self.assertEqual([row["id"] for row in first], [row["id"] for row in second])
            stock = self.sim.foundry_stock()
            self.assertEqual({row["material"]: row["quantity"] for row in stock["stock"] if row["quantity"]}, STARTER)
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=2)

    def test_existing_material_request_links_to_receipt_and_optional_letter(self):
        self.step({"choice": "mail_send", "body": "May I have copper for the Foundry?", "mail_kind": "request"})
        pending = self.sim.foundry_stock()["requests"][0]
        self.assertFalse(pending["fulfilled"])
        result = self.sim.foundry_delivery(self.payload(material="copper", quantity=30, request_mail=pending["id"],
                                                        note="Copper was delivered to the Foundry."))
        self.assertTrue(result["requests"][0]["fulfilled"])
        delivery = result["deliveries"][0]
        with self.sim.store.lock:
            reply = self.sim.store.db.execute("SELECT reply_to,body FROM mail WHERE id=?",
                                               (delivery["note_mail"],)).fetchone()
        self.assertEqual(tuple(reply), (pending["id"], delivery["note"]))

    def test_visitor_can_check_stock_only_at_the_foundry(self):
        self.sim.foundry_delivery(self.payload(note="Private delivery note"))
        self.sim.visitor("enter", {})
        with self.assertRaisesRegex(Rejected, "Go to"):
            self.sim.visitor("object", {"id": "foundry_storage", "verb": "stock"})
        with self.sim.store.transaction() as db:
            state = self.sim.store.state(db)
            state["visitor"].update(x=902, y=580)
            self.sim.store.save(db, state)
        result = self.sim.visitor("object", {"id": "foundry_storage", "verb": "stock"})
        self.assertEqual(next(row["quantity"] for row in result["stock"] if row["material"] == "fasteners"), 250)
        self.assertNotIn("deliveries", result)
        self.assertNotIn("requests", result)
        self.assertNotIn("Private delivery note", str(result))
        with self.assertRaisesRegex(Rejected, "does not support"):
            self.sim.visitor("object", {"id": "workbench", "verb": "stock"})
