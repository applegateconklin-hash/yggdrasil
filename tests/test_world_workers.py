from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from uuid import uuid4

from tests.support import MockProvider, until
from yggdrasil.knowledge import LocalArchive
from yggdrasil.inference_broker import InferenceBroker
from yggdrasil.desktop import Settings
from yggdrasil.management import Management, RuntimeBridge
from yggdrasil.server import LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.world_manager import WorldManager, checked_path
from yggdrasil.world_workers import WorldWorkers


class ConcurrentWorldWorkerTests(unittest.TestCase):
    def test_owner_api_starts_and_controls_secondary_world_without_switching_primary(self):
        with TemporaryDirectory() as folder:
            base=Path(folder)/'root.sqlite3'
            broker=InferenceBroker()
            with closing(Store(base)) as store:
                source=store.world_id
                with store.transaction() as db:
                    state=store.state(db);state['config'].update(paused=True,retries=0)
                    store.save(db,state)
            manager=WorldManager(base,source)
            primary=manager.start(lambda store:Simulation(store,MockProvider(),LocalArchive(),held=True,
                inference_broker=broker,installation_id='synthetic-installation'))
            second=manager.spawn({'confirm':True,'name':'Synthetic Secondary','terrain':'custom','seed':92,
                                  'welcome_letter':False},manager.selection())
            with manager.update() as db: manager.insert(db,second)
            with closing(Store(checked_path(base,second),create=False,expected_world=second.id)) as store, store.transaction() as db:
                state=store.state(db);state['config'].update(paused=True,retries=0)
                state['identity']={'id':store.resident_id,'name':'Synthetic Resident',
                    'description':'A disposable resident used for lifecycle routing tests.',
                    **{key:[] for key in ('interest','preference','goal','project','relationship')}}
                store.save(db,state)
            def factory(path,world,shared_broker,installation):
                return Simulation(Store(path,create=False,expected_world=world),MockProvider(),LocalArchive(),
                    held=True,inference_broker=shared_broker,installation_id=installation)
            workers=WorldWorkers(base,'synthetic-installation',factory,broker=broker)
            server=LocalServer(0,primary)
            server.manager=manager
            server.world_workers=workers
            server.inference_broker=broker
            worker=Thread(target=server.serve_forever,kwargs={'poll_interval':.05})
            worker.start()
            try:
                primary_id=primary.runtime_id
                bridge=RuntimeBridge(Settings(port=server.server_port,world=base,world_id=source))
                self.assertTrue(bridge.supports_concurrency)
                service=Management(base,Path(folder)/'watchtower',bridge,source)
                status=service.runtime_for(second.id)
                self.assertEqual(status['state'],'stopped')
                def operate(action):
                    latest=service.runtime_for(second.id)
                    result=service.perform('synthetic-device',action,{'world':second.id,
                        'instance':latest.get('instance'),'request_id':str(uuid4()),'data':{}})
                    return service.runtime_for(second.id)
                started=operate('start')
                self.assertEqual(started['state'],'paused')
                self.assertEqual(primary.runtime_id,primary_id)
                self.assertTrue(primary.worker.is_alive())
                for action,expected in [('resume',{'running','inference_in_progress'}),('pause',{'paused'}),
                                        ('restart',{'paused'}),('stop',{'stopped'})]:
                    result=operate(action)
                    self.assertIn(result['state'],expected,(action,result))
                    started=result
                self.assertEqual(primary.runtime_id,primary_id)
                self.assertTrue(primary.worker.is_alive())
                started=operate('start')
                failed_sim=workers.simulation(second.id)
                failed_sim.error='Synthetic disposable runtime failure.'
                self.assertEqual(service.runtime_for(second.id)['state'],'failure')
                recovered=operate('restart')
                self.assertIn(recovered['state'],{'paused','running','inference_in_progress'})
                self.assertNotEqual(recovered['instance'],started['instance'])
                self.assertEqual(primary.runtime_id,primary_id)
                self.assertTrue(primary.worker.is_alive())
            finally:
                server.shutdown();server.server_close();worker.join(timeout=2)
                workers.close();primary.stop();manager.close();broker.close()

    def test_two_registered_worlds_run_and_pause_independently(self):
        with TemporaryDirectory() as folder:
            base=Path(folder)/'root.sqlite3'
            with closing(Store(base)) as store:
                source=store.world_id
                with store.transaction() as db:
                    state=store.state(db);state['config'].update(paused=True,interval=2,retries=0)
                    store.save(db,state)
            manager=WorldManager(base,source)
            source_sim=manager.start(lambda store:Simulation(store,MockProvider(),LocalArchive(),held=True))
            created=[]
            try:
                for name,seed in [('Synthetic Ash',42),('Synthetic Birch',43)]:
                    item=manager.spawn({'confirm':True,'name':name,'terrain':'custom','seed':seed,
                                        'welcome_letter':False},manager.selection())
                    with manager.update() as db: manager.insert(db,item)
                    created.append(item.id)
                    with closing(Store(checked_path(base,item),create=False,expected_world=item.id)) as store, store.transaction() as db:
                        state=store.state(db);state['config'].update(paused=False,interval=2,retries=0)
                        store.save(db,state)
                providers={}
                def factory(path,world,broker,installation):
                    store=Store(path,create=False,expected_world=world)
                    provider=MockProvider([{'choice':'awaken','title':'Synthetic resident '+world[:4],
                                            'body':'A disposable, isolated test resident.'}]);providers[world]=provider
                    return Simulation(store,provider,LocalArchive(),held=True,inference_broker=broker,
                                      installation_id=installation)
                workers=WorldWorkers(base,'synthetic-installation',factory)
                try:
                    a=workers.start(created[0]);b=workers.start(created[1])
                    self.assertNotEqual(a['runtime'],b['runtime'])
                    self.assertIsNotNone(a['resident']);self.assertIsNotNone(b['resident'])
                    self.assertNotEqual(a['resident']['id'],b['resident']['id'])
                    self.assertNotEqual(a['world'],b['world'])
                    until(lambda:len(providers[created[0]].calls)>0 and len(providers[created[1]].calls)>0,timeout=10)
                    def committed(world):
                        entry=workers.workers[world][0]
                        with entry.store.lock:
                            return entry.store.db.execute('SELECT count(*) FROM decisions').fetchone()[0]
                    try: until(lambda:committed(created[0])>0 and committed(created[1])>0,timeout=5)
                    except AssertionError as exc:
                        raise AssertionError({"world_a":workers._record(created[0]),
                                              "world_b":workers._record(created[1]),
                                              "calls_a":len(providers[created[0]].calls),
                                              "calls_b":len(providers[created[1]].calls)}) from exc
                    workers.operate(created[0],'pause')
                    tick_a=workers._record(created[0])['tick']
                    tick_b=workers._record(created[1])['tick']
                    until(lambda:workers._record(created[1])['tick']>tick_b,timeout=5)
                    status_a=workers._record(created[0])
                    self.assertEqual(status_a['state'],'paused',status_a)
                    self.assertEqual(workers._record(created[0])['tick'],tick_a)
                    workers.operate(created[0],'resume')
                    workers.operate(created[1],'stop')
                    self.assertEqual(workers._record(created[1])['state'],'stopped')
                    self.assertIn(workers._record(created[0])['state'],{'running','inference_in_progress'})
                finally:
                    workers.close()
            finally:
                source_sim.stop()
                manager.close()


if __name__=='__main__': unittest.main()
