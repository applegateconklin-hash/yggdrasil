"""Disposable real-browser targets for 046-02; exclusively synthetic/mock inference."""

import argparse
from contextlib import ExitStack, closing
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import time

from tests.support import MockProvider, until
from yggdrasil import desktop
from yggdrasil.host_control import send
from yggdrasil.knowledge import LocalArchive
from yggdrasil.management import Management, ManagementServer, RuntimeBridge, ROLES
from yggdrasil.server import LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.test_lab import TestLab
from yggdrasil.watchtower import DeviceAccess
from yggdrasil.world_manager import WorldManager


class FixtureRuntime(RuntimeBridge):
    """Actual simulation and HTTP controls; process startup replaced by an owned thread."""

    def __init__(self, base):
        self.base = base
        self.manager = WorldManager(base)
        self.server = None
        self.thread = None
        self.failing = False
        super().__init__(desktop.Settings(port=1, ollama_port=1, world=base))

    @staticmethod
    def factory(store):
        return Simulation(store, MockProvider(), LocalArchive(), held=True)

    def attach(self, sim, access):
        self.server.sim = sim

    def start(self, world):
        with self.manager.update() as db:
            self.manager.verify_world(self.manager.find(world))
            db.execute('UPDATE selection SET selected=? WHERE singleton=1', (world,))
        sim = self.manager.start(self.factory)
        self.server = LocalServer(0, sim, ollama_port=1)
        self.server.manager = self.manager
        self.server.make_world = self.factory
        self.server.attach_world = self.attach
        self.server.prepare_world = lambda world: None
        self.settings = replace(self.settings, port=self.server.server_port)
        self.lifecycle.settings = self.settings
        self.thread = Thread(target=self.server.serve_forever, kwargs={'poll_interval':.02}, daemon=True)
        self.thread.start()
        sim.release_hold()

    def status(self):
        if self.failing:
            raise RuntimeError('Synthetic health connection failure; resident records preserved.')
        if self.server is None:
            return {'state':'stopped','world':None,'instance':None}
        return super().status()

    def perform(self, action, world, instance, data):
        if action == 'start':
            self.start(world)
            return self.status()
        if action == 'stop':
            self.lifecycle.owner_api('/api/admin/shutdown', {'world':world,'revision':instance})
            self.thread.join(3)
            self.server.server_close()
            self.manager.active.stop()
            self.manager.active = None
            self.server = None
            return self.status()
        return super().perform(action, world, instance, data)

    def close(self):
        if self.server:
            self.server.shutdown()
            self.thread.join(3)
            self.server.server_close()
        self.manager.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    with TemporaryDirectory(prefix='ygg-04602-browser-') as directory, ExitStack() as stack:
        root=Path(directory)
        base=root/'synthetic.sqlite3'
        with closing(Store(base)) as store, store.transaction() as db:
            world=store.world_id
            state=store.state(db)
            state['config'].update(paused=True,retries=0,correspondence='portable',interval=3600)
            store.save(db,state)
        bridge=stack.enter_context(closing(FixtureRuntime(base)))
        bridge.start(world)
        sim=bridge.manager.active
        for proposal in [
            {'choice':'awaken','title':'Fixture Rowan','body':'Synthetic resident for management qualification.'},
            {'choice':'reflect','title':'A disposable journal','body':'This text exists only in a disposable browser fixture.'},
            {'choice':'mail_send','body':'A synthetic fixture message to Matthew.','mail_kind':'note'},
        ]:
            sim.provider.outputs.append(proposal)
            count=len(sim.provider.calls)
            sim.admin('step',{})
            until(lambda:len(sim.provider.calls)>count and not sim.snapshot()['status']['busy'])
            assert sim.snapshot()['status']['error'] is None, sim.snapshot()['status']['error']
        # Explicit synthetic event payloads test presentation, not autonomous achievements.
        with sim.store.transaction() as db:
            state=sim.store.state(db)
            sim.store.event(db,state,'inhabitant','read','Synthetic reading event',
                book_title='Bookbinding, and the Care of Books',page=20,total_passages=40,
                reading_percent=50,passages_read=20,new_passage=True,first_open=False,
                choice='read:synthetic-reading')
            state['activity']={'kind':'reading','label':'Synthetic passage reading',
                'resource':'synthetic-reading','page':19,'start':state['tick'],'until':state['tick']+20}
            sim.store.save(db,state)
        other=bridge.manager.spawn({'confirm':True,'name':'Second disposable world','terrain':'custom','seed':42},
                                    bridge.manager.selection())
        with bridge.manager.update() as db:
            bridge.manager.insert(db,other)
        service=Management(base,root/'management',bridge)
        access=DeviceAccess(root/'management/devices.sqlite3','fixture-installation',
                            'https://fixture.example',pairing_modes=ROLES)
        server=stack.enter_context(ManagementServer(0,service,access,'f'*43))
        # Browser-only transport fixture: no production TLS settings or grants are altered.
        # Chromium treats loopback as trustworthy; secure cookie behavior is tested here,
        # private HTTPS header enforcement has separate HTTP tests.
        access.origin=server.local_origin
        server.origin=access.origin
        thread=Thread(target=server.serve_forever,kwargs={'poll_interval':.03},daemon=True)
        thread.start()
        stack.callback(thread.join,3)
        stack.callback(server.shutdown)
        lab=TestLab(root/'lab',mock_enabled=True)
        lab_server=stack.enter_context(LocalServer(0,None,ollama_port=1,test_lab=lab))
        lab_server.test_lab_only=True
        lab_thread=Thread(target=lab_server.serve_forever,kwargs={'poll_interval':.03},daemon=True)
        lab_thread.start()
        stack.callback(lab_thread.join,3)
        stack.callback(lab_server.shutdown)
        code=access.challenge(['observe','mail','control'])['code']
        (args.output/'targets.json').write_text(json.dumps({'management':server.local_origin+'/watchtower/',
            'midgard':bridge.server.origin,'test_lab':lab_server.origin,'code':code,'world':world,
            'second_world':other.id,'mock_only':True,'local_fixture_transport':True},indent=2),encoding='utf-8')
        print('Disposable management fixture ready.',flush=True)
        deadline=time.monotonic()+3600
        while time.monotonic()<deadline and not (args.output/'stop').exists():
            pending=access.list_devices()['pending']
            (args.output/'pending.json').write_text(json.dumps(pending),encoding='utf-8')
            approval=args.output/'approve'
            if approval.exists():
                identifier=approval.read_text().strip()
                access.approve(identifier)
                approval.unlink()
            revoke=args.output/'revoke'
            if revoke.exists():
                for device in access.list_devices()['devices']:
                    access.revoke(device['id'])
                revoke.unlink()
            bridge.failing=(args.output/'simulate-disconnect').exists()
            time.sleep(.2)
        (args.output/'closed.json').write_text(json.dumps({'graceful':True,'mock_only':True}),encoding='utf-8')


if __name__=='__main__':
    main()
