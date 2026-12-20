from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from yggdrasil.actions import Rejected
from yggdrasil.management_projection import Catalog, ReviewCursors, instant, activity_progress
from yggdrasil.store import Store
from yggdrasil.world_manager import WorldManager


class ProjectionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.base = self.root / 'world.sqlite3'
        self.now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
        with closing(Store(self.base)) as store, store.transaction() as db:
            self.world, self.resident = store.world_id, store.resident_id
            state = store.state(db)
            state['identity'] = {'id': self.resident, 'name': 'Synthetic Rowan'}
            state['config']['correspondence'] = 'portable'
            store.save(db, state)
            for kind, details in [('read', {'first_open': True, 'new_passage': True, 'page': 1,
                                            'total_passages': 2, 'reading_percent': 50, 'book_title': 'Fixture'}),
                                  ('next_page', {'new_passage': True, 'page': 2, 'total_passages': 2,
                                                 'reading_percent': 100, 'completed_book': True,
                                                 'book_title': 'Fixture'}),
                                  ('previous_page', {'new_passage': False, 'book_title': 'Fixture', 'page': 1}),
                                  ('idle', {}), ('idle', {}), ('inference_error', {})]:
                key = store.event(db, state, 'system' if kind == 'inference_error' else 'inhabitant',
                                  kind, kind, **details)
                db.execute('UPDATE events SET utc=? WHERE id=?', ('2026-12-20T11:30:00+00:00', key))
                if kind != 'inference_error':
                    db.execute('INSERT INTO decisions VALUES(?,?,?)', (str(key), key, 'mock'))
            db.execute('INSERT INTO discovered_places VALUES(?,?,?)', (self.resident, 'home', 1))
        with closing(WorldManager(self.base)):
            pass
        self.catalog = Catalog(self.base, self.world)

    def test_registration_snapshot_and_no_world_mutation(self):
        before = hashlib.sha256(self.base.read_bytes()).hexdigest()
        items, selected = self.catalog.registered()
        self.assertEqual(selected, self.world)
        view = self.catalog.observe(self.world, now=self.now)
        self.assertEqual(view['resident_id'], self.resident)
        self.assertEqual(view['last_successful_decision']['kind'], 'idle')
        self.assertEqual(view['seconds_since_decision'], 1800)
        self.assertIn('Previously encountered', view['last_reading']['display'])
        self.assertEqual(view['correspondence'], 'portable')
        self.assertEqual(hashlib.sha256(self.base.read_bytes()).hexdigest(), before)
        with self.assertRaises(Rejected):
            self.catalog.observe('f'*32)
        with self.assertRaises(Rejected):
            self.catalog.observe('../world.sqlite3')

    def test_digest_factual_reading_waits_and_failures(self):
        digest = self.catalog.digest(self.world, 'hour', now=self.now)['groups']
        self.assertEqual(digest['books_started']['count'], 1)
        self.assertEqual(digest['books_completed']['event_ids'], [2])
        self.assertEqual(digest['reading_progress']['count'], 2)
        self.assertEqual(digest['waiting']['count'], 2)
        self.assertEqual(digest['operational_failures']['count'], 1)
        self.assertEqual(digest['new_locations']['event_ids'], [1])
        self.assertEqual(self.catalog.digest(self.world, 'hour', now=self.now)
                         ['longest_consecutive_waiting_actions'], 2)
        self.assertEqual(self.catalog.digest(self.world, 'since_visit', 5, now=self.now)
                         ['groups']['waiting']['count'], 0)

    def test_owner_review_is_explicit_persistent_monotonic_and_isolated(self):
        path = self.root / 'reviews.sqlite3'
        cursors = ReviewCursors(path)
        self.catalog.digest(self.world, 'since_visit', cursors.get('Matthew', self.world), now=self.now)
        self.assertEqual(cursors.get('Matthew', self.world), 0)
        self.assertEqual(cursors.acknowledge('Matthew', self.world, 4, 6), 4)
        self.assertEqual(ReviewCursors(path).get('Matthew', self.world), 4)
        self.assertEqual(cursors.acknowledge('Matthew', self.world, 2, 6), 4)
        self.assertEqual(cursors.get('other-owner', self.world), 0)
        self.assertEqual(cursors.get('Matthew', 'f'*32), 0)
        with self.assertRaises(Rejected):
            cursors.acknowledge('Matthew', self.world, 7, 6)

    def test_custom_digest_requires_timezone_and_respects_both_bounds(self):
        result = self.catalog.digest(self.world, 'custom', from_utc='2026-12-20T11:00:00+00:00',
                                     to_utc='2026-12-20T12:00:00+00:00', now=self.now)
        self.assertEqual(result['groups']['waiting']['count'], 2)
        with self.assertRaises(Rejected):
            self.catalog.digest(self.world, 'custom', from_utc='2026-12-20T11:00:00',
                                to_utc='2026-12-20T12:00:00+00:00', now=self.now)

    def test_unknown_timestamp_not_assumed_and_history_not_rewritten(self):
        self.assertIsNone(instant('2026-12-20T11:30:00'))
        with closing(__import__('sqlite3').connect(self.base)) as db, db:
            db.execute("UPDATE events SET utc='2026-12-20T11:30:00' WHERE id=1")
        digest = self.catalog.digest(self.world, 'hour', now=self.now)
        self.assertEqual(digest['unknown_timestamps'], 1)
        self.assertEqual(digest['groups']['books_started']['count'], 0)
        self.assertEqual(self.catalog.digest(self.world, 'since_visit', now=self.now)
                         ['groups']['books_started']['count'], 1)

    def test_empty_registry_available_without_a_resident(self):
        base = self.root / 'empty.sqlite3'
        with closing(WorldManager(base, empty=True)):
            self.assertEqual(Catalog(base).registered(), ([], None))
        self.assertFalse(base.exists())

    def test_activity_duration_uses_world_clock_and_unknown_is_not_zero(self):
        self.assertEqual(activity_progress({'start':10,'until':20}, 16),
                         {'elapsed_world_seconds':6,'duration_elapsed':False})
        self.assertTrue(activity_progress({'start':10,'until':20}, 22)['duration_elapsed'])
        self.assertIsNone(activity_progress({}, 22)['elapsed_world_seconds'])

    def test_archive_reader_uses_committed_progress_and_never_invents_completion(self):
        from yggdrasil.research import PAPER_ID, SUMMARY_FIELDS
        key = 'disposable-archive-book'
        info = dict.fromkeys(SUMMARY_FIELDS, '')
        info.update(id=key, title='Synthetic Archive Work', url='https://archive.org/details/'+key)
        with closing(Store(self.base)) as store, store.transaction() as db:
            state = store.state(db)
            db.execute('INSERT INTO ia_books(id,info,rights_verified,page,updated) VALUES(?,?,1,1,0)',
                       (key, json.dumps(info)))
            db.executemany('INSERT INTO ia_text VALUES(?,?,?)', [(key,0,'First'),(key,1,'Second')])
            for page in (0, 1, 1):
                eid = store.event(db,state,'inhabitant','ia_next','Synthetic Archive passage',
                                  book=key,page=page+1,new_passage=page==0)
                db.execute('INSERT INTO ia_history VALUES(?,?,?,?)',(eid,key,page,'synthetic'))
            db.execute('UPDATE ia_runtime SET active=? WHERE id=1',(key,))
            state['activity'] = {'kind':'reading','resource':PAPER_ID,'start':0,'until':4}
            store.save(db,state)
        before = hashlib.sha256(self.base.read_bytes()).hexdigest()
        view = self.catalog.observe(self.world)
        self.assertEqual(view['current_reading']['title'],'Synthetic Archive Work')
        self.assertEqual(view['current_reading']['passage'],2)
        self.assertEqual(view['current_reading']['percent_encountered'],100)
        self.assertFalse(view['current_reading']['new_material'])
        self.assertEqual(view['discoveries'][0]['id'],key)
        groups = self.catalog.digest(self.world,'since_visit',6)['groups']
        self.assertEqual(groups['books_started']['count'],1)
        self.assertEqual(groups['books_completed']['count'],0)
        self.assertEqual(hashlib.sha256(self.base.read_bytes()).hexdigest(),before)


if __name__ == '__main__':
    unittest.main()
