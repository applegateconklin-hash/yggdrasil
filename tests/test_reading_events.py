import unittest
import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing

from yggdrasil.reading_events import display
from yggdrasil.store import Store
from tools.test_lab_worker import export_csv


class ReadingEventDisplayTests(unittest.TestCase):
    def test_historical_fields_are_not_invented(self):
        old = display("read", "Opened Old Work to read.", {"page": 1, "new_passage": True})
        self.assertIn('Opened book "Old Work" — Passage 1 — New material', old)
        self.assertNotIn("of ", old)
        self.assertNotIn("%", old)
        self.assertEqual(display("read", "Unrecognized historical summary", {}),
                         "Unrecognized historical summary")

    def test_sequential_revisited_and_verified_completion(self):
        details = {"book_title": "A Book", "page": 2, "total_passages": 3,
                   "reading_percent": 66.7, "new_passage": True}
        self.assertIn("Continued reading", display("next_page", "Opened A Book to read.", details))
        self.assertIn("Opened book", display("read_unread", "Opened A Book to read.",
                      details | {"page": 1, "first_open": True}))
        self.assertIn("66.7% encountered", display("next_page", "Opened A Book to read.", details))
        self.assertIn("Revisited previously read passage", display("open_bookmark", "Opened A Book to read.",
                      details | {"new_passage": False}))
        self.assertIn("Completed book", display("read_unread", "Opened A Book to read.",
                      details | {"page": 3, "reading_percent": 100, "completed_book": True}))
        self.assertIn("Opened and completed book", display("read", "Opened A Book to read.",
                      details | {"page": 1, "total_passages": 1, "first_open": True,
                                 "reading_percent": 100, "completed_book": True}))
        self.assertNotIn("Completed book", display("read_unread", "Opened A Book to read.", details))

    def test_feeds_and_exports_keep_original_event_with_display(self):
        with TemporaryDirectory() as folder:
            with closing(Store(Path(folder) / "world.sqlite3")) as store, store.transaction() as db:
                state = store.state(db)
                event_id = store.event(db, state, "inhabitant", "next_page", "Opened A Book to read.",
                                       page=2, new_passage=True, book_title="A Book", total_passages=3,
                                       reading_percent=66.7)
                item = store.events(db)[0]
                self.assertEqual(item["id"], event_id)
                self.assertEqual(item["summary"], "Opened A Book to read.")
                self.assertIn("Continued reading", item["display"])
            output = io.StringIO()
            store.write_action_log(output)
            row = list(csv.DictReader(io.StringIO(output.getvalue())))[0]
            self.assertEqual(row["summary"], "Opened A Book to read.")
            self.assertIn("Continued reading", row["display"])
            self.assertTrue(row["utc"])
            trace = Path(folder) / "actions.jsonl"
            trace.write_text(json.dumps({"event_id": event_id, "utc": row["utc"], "tick": 0,
                "kind": "next_page", "summary": row["summary"], "details": item["details"]}) + "\n", encoding="utf-8")
            exported = Path(folder) / "actions.csv"
            export_csv(trace, exported)
            with exported.open(encoding="utf-8-sig") as source:
                lab_row = list(csv.DictReader(source))[0]
            self.assertIn("Continued reading", lab_row["display"])
            self.assertEqual(lab_row["utc"], row["utc"])


if __name__ == "__main__":
    unittest.main()
