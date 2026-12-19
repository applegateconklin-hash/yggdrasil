from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from uuid import uuid4
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from yggdrasil.management import Management, RuntimeBridge
from yggdrasil.server import RequestDenied
from yggdrasil.store import Store
from yggdrasil.world_manager import WorldManager


class SyntheticBridge:
    def __init__(self):
        self.current = {"state": "stopped", "world": None, "instance": None}
        self.calls = []
        self.fail = None

    def status(self):
        if self.fail:
            raise self.fail
        return self.current.copy()

    def perform(self, action, world, instance, data):
        self.calls.append((action, world, instance, data))
        if action in {'start', 'restart'}:
            self.current = {'state': 'paused', 'world': world, 'instance': uuid4().hex}
        elif action == 'stop':
            self.current = {'state': 'stopped', 'world': None, 'instance': None}
        elif action in {'pause', 'resume'}:
            self.current['state'] = 'paused' if action == 'pause' else 'running'
        return self.current.copy()


class ManagementTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.base = self.root / 'world.sqlite3'
        with closing(Store(self.base)) as store:
            self.world = store.world_id
        with closing(WorldManager(self.base)):
            pass
        self.bridge = SyntheticBridge()
        self.service = Management(self.base, self.root / 'management', self.bridge, self.world)

    def request(self, **kwargs):
        return {'world': self.world, 'instance': self.bridge.current['instance'],
                'request_id': str(uuid4()), 'data': {}, **kwargs}

    def test_receipt_survives_disconnect_restart_and_conflicting_replay(self):
        request = self.request()
        result = self.service.perform('phone', 'start', request)
        reopened = Management(self.base, self.service.root, self.bridge, self.world)
        self.assertEqual(reopened.request_status('phone', request['request_id'])['result'], result)
        self.assertTrue(reopened.perform('phone', 'start', request)['replayed'])
        self.assertEqual(len(self.bridge.calls), 1)
        self.assertEqual(reopened.request_status('other', request['request_id']), {'receipt': 'unknown'})
        with self.assertRaisesRegex(RequestDenied, 'another command'):
            reopened.perform('phone', 'stop', request)

    def test_exclusive_runtime_stale_commands_and_all_lifecycle_actions(self):
        self.service.perform('phone', 'start', self.request())
        old = self.request()
        with self.assertRaisesRegex(RequestDenied, 'Concurrent'):
            self.service.perform('phone', 'start', self.request(instance=None))
        for action in ('resume', 'pause', 'restart'):
            self.service.perform('phone', action, self.request())
        with self.assertRaisesRegex(RequestDenied, 'runtime changed'):
            self.service.perform('phone', 'stop', old)
        self.service.perform('phone', 'stop', self.request())
        self.assertEqual(self.service.overview()['worlds'][0]['runtime']['state'], 'stopped')
        self.assertEqual(len(self.service.catalog.registered()[0]), 1)

    def test_failed_effect_remains_unconfirmed_and_cannot_repeat(self):
        request = self.request()
        def fail(*args):
            raise ConnectionResetError('lost transport')
        self.bridge.perform = fail
        with self.assertRaises(ConnectionResetError):
            self.service.perform('phone', 'start', request)
        self.assertEqual(self.service.request_status('phone', request['request_id']), {'receipt': 'unconfirmed'})
        with self.assertRaisesRegex(RequestDenied, 'unconfirmed'):
            self.service.perform('phone', 'start', request)

    def test_health_failure_is_not_stopped_or_waiting(self):
        self.bridge.fail = RuntimeError('wrong runtime identity')
        self.assertEqual(self.service.health()['state'], 'disconnected')
        self.assertEqual(self.service.overview()['worlds'][0]['runtime']['state'], 'unknown')
        with self.assertRaisesRegex(RequestDenied, 'not authoritative'):
            self.service.perform('phone', 'start', self.request())

    def test_concurrent_operation_rejected_without_receipt(self):
        request = self.request()
        self.service.operation.acquire()
        try:
            with self.assertRaisesRegex(RequestDenied, 'in progress'):
                self.service.perform('phone', 'start', request)
        finally:
            self.service.operation.release()
        self.assertEqual(self.service.request_status('phone', request['request_id']), {'receipt': 'unknown'})

    def test_runtime_health_distinguishes_waiting_busy_paused_failure_and_identity_race(self):
        state = {'world_id': self.world, 'world_runtime': 'instance', 'tick': 5, 'place': 'home',
                 'activity': {'kind':'reading','start':0,'until':10},
                 'status': {'stopping':False,'busy':False,'error':None,'worker_alive':True,'paused':False}}
        bridge = RuntimeBridge.__new__(RuntimeBridge)
        bridge.settings = object()
        bridge.lifecycle = SimpleNamespace(owner_api=lambda path:state)
        ready = {'ready':True,'world_id':self.world,'world_runtime':'instance','pid':123}
        with patch('yggdrasil.management.desktop.probe',return_value=ready):
            self.assertEqual(bridge.status()['state'],'running')
            state['tick']=12
            self.assertEqual(bridge.status()['state'],'waiting')
            state['status']['paused']=True
            self.assertEqual(bridge.status()['state'],'paused')
            state['status']['busy']=True
            self.assertEqual(bridge.status()['state'],'inference_in_progress')
            state['status'].update(busy=False,error='Synthetic failure')
            self.assertEqual(bridge.status()['state'],'failure')
            state['world_runtime']='changed'
            with self.assertRaisesRegex(RuntimeError,'changed during health sampling'):
                bridge.status()
        self.service.clock=lambda:100.0
        health=self.service.health()
        self.assertEqual((health['sampled_at'],health['expires_at']),(100.0,110.0))


if __name__ == '__main__':
    unittest.main()
