from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.error import HTTPError
from uuid import uuid4

from tests.support import until
from tools.management_fixture import FixtureRuntime
from yggdrasil.management import Management
from yggdrasil.store import Store


class RuntimeIntegrationTests(unittest.TestCase):
    def test_actual_guarded_runtime_mail_restart_and_stopped_observation(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)
            base=root/'world.sqlite3'
            with closing(Store(base)) as store, store.transaction() as db:
                world=store.world_id
                state=store.state(db)
                state['config'].update(paused=True,retries=0,correspondence='portable',interval=3600)
                store.save(db,state)
            with closing(FixtureRuntime(base)) as bridge:
                bridge.start(world)
                sim=bridge.manager.active
                sim.provider.outputs.append({'choice':'awaken','title':'Synthetic Ash','body':'Only a test resident.'})
                sim.admin('step',{})
                until(lambda:sim.snapshot()['identity'] and not sim.snapshot()['status']['busy'])
                service=Management(base,root/'management',bridge)
                def request(data=None):
                    return {'world':world,'instance':service.health()['instance'],
                            'request_id':str(uuid4()),'data':data or {}}
                original=service.catalog.observe(world)['resident_id']
                old=service.health()['instance']
                with self.assertRaises(HTTPError) as denied:
                    bridge.lifecycle.owner_api('/api/admin/watchtower-command',
                        {'world':'f'*32,'instance':old,'action':'pause','data':{}})
                self.assertEqual(denied.exception.code,409)
                letter={'body':'Synthetic owner reply only.','kind':'note','request_id':str(uuid4())}
                service.perform('test-phone','mail-send',request(letter))
                inbox=service.catalog.inbox(world)
                self.assertEqual(inbox['items'][0]['body'],letter['body'])
                self.assertEqual(inbox['items'][0]['recipient'],original)
                service.perform('test-phone','resume',request())
                service.perform('test-phone','pause',request())
                self.assertTrue(service.health()['status']['paused'])
                service.perform('test-phone','restart',request())
                self.assertNotEqual(service.health()['instance'],old)
                self.assertEqual(service.catalog.observe(world)['resident_id'],original)
                service.perform('test-phone','stop',request())
                self.assertEqual(service.overview()['worlds'][0]['runtime']['state'],'stopped')
                self.assertEqual(service.catalog.inbox(world)['items'][0]['body'],letter['body'])
                service.perform('test-phone','start',request())
                self.assertEqual(service.catalog.observe(world)['resident_id'],original)


if __name__=='__main__':
    unittest.main()
