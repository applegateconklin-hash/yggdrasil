from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from uuid import uuid4

from tests.test_management import SyntheticBridge
from yggdrasil.management import COOKIE, ROLES, Management, ManagementServer
from yggdrasil.store import Store
from yggdrasil.watchtower import DeviceAccess
from yggdrasil.world_manager import WorldManager


class ManagementHTTPTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        base = self.root / 'world.sqlite3'
        with closing(Store(base)) as store:
            self.world = store.world_id
        with closing(WorldManager(base)):
            pass
        self.bridge = SyntheticBridge()
        self.service = Management(base, self.root/'management', self.bridge, self.world)
        self.origin = 'https://management.example'
        self.access = DeviceAccess(self.root/'devices.sqlite3', 'installation', self.origin, pairing_modes=ROLES)
        self.server = ManagementServer(0, self.service, self.access, 'a'*43)
        worker = Thread(target=self.server.serve_forever, kwargs={'poll_interval': .01})
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(worker.join, 3)
        self.addCleanup(self.server.shutdown)

    def request(self, path, data=None, headers=None, *, local=False):
        origin = self.server.local_origin if local else self.origin
        headers = {'Host': origin.split('//')[1], 'Origin': origin, 'Content-Type': 'application/json', **(headers or {})}
        with closing(HTTPConnection('127.0.0.1',self.server.server_port,timeout=3)) as c:
            c.request('POST' if data is not None else 'GET','/watchtower'+path,
                      None if data is None else json.dumps(data),headers)
            with c.getresponse() as response:
                return response.status, json.loads(response.read()), response.headers

    def pair(self, roles):
        key={'Authorization':'Bearer '+'a'*43}
        code=self.request('/local/challenge',{'roles':roles},key,local=True)[1]['code']
        status,result,headers=self.request('/api/pair',{'code':code,'label':'Disposable phone'})
        self.assertEqual(status,200)
        cookie={'Cookie':headers['Set-Cookie'].split(';')[0]}
        device=self.access.list_devices()['pending'][0]
        self.assertEqual(self.request('/local/approve',{'id':device['id']},key,local=True)[0],200)
        status,result,headers=self.request('/api/activate',{},cookie)
        self.assertEqual(status,200)
        cookie={'Cookie':headers.get_all('Set-Cookie')[0].split(';')[0]}
        session=self.request('/api/session',headers=cookie)[1]
        cookie['X-Yggdrasil-CSRF']=session['csrf']
        return cookie,device['id']

    def test_observation_mail_control_separate_and_revocation_immediate(self):
        self.assertEqual(self.request('/api/overview')[0],401)
        observer,device=self.pair(['observe'])
        self.assertEqual(self.request('/api/overview',headers=observer)[1]['worlds'][0]['world'],self.world)
        self.assertEqual(self.request('/api/world?world='+self.world,headers=observer)[0],200)
        self.assertEqual(self.request('/api/inbox',headers=observer)[0],403)
        request={'world':self.world,'instance':None,'request_id':str(uuid4()),'data':{}}
        self.assertEqual(self.request('/api/command/start',request,observer)[0],403)
        self.access.revoke(device)
        self.assertEqual(self.request('/api/overview',headers=observer)[0],401)
        control,_=self.pair(['control'])
        overview=self.request('/api/overview',headers=control)[1]
        self.assertNotIn('resident',overview['worlds'][0])
        self.assertEqual(self.request('/api/world?world='+self.world,headers=control)[0],403)
        self.assertEqual(self.request('/api/command/start',request,control)[0],200)
        self.assertEqual(self.request('/api/command/start',request,control)[1]['replayed'],True)

    def test_csrf_origin_method_and_revoked_mutation_refused(self):
        control,device=self.pair(['control'])
        request={'world':self.world,'instance':None,'request_id':str(uuid4()),'data':{}}
        self.assertEqual(self.request('/api/command/start',request,{'Cookie':control['Cookie']})[0],403)
        self.assertEqual(self.request('/api/command/start',request,{**control,'Origin':'https://elsewhere.example'})[0],403)
        self.access.revoke(device)
        self.assertEqual(self.request('/api/command/start',request,control)[0],401)
        self.assertFalse(self.bridge.calls)

    def test_mail_grant_cannot_observe_private_journal_or_control_world(self):
        phone,_=self.pair(['mail'])
        self.assertEqual(self.request('/api/inbox',headers=phone)[0],200)
        self.assertEqual(self.request('/api/world?world='+self.world,headers=phone)[0],403)
        self.assertEqual(self.request('/api/digest?world='+self.world,headers=phone)[0],403)
        self.assertEqual(self.request('/api/resources',headers=phone)[0],403)


if __name__=='__main__':
    unittest.main()
