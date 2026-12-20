from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from uuid import uuid4
from unittest.mock import patch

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


    def test_remote_testlab_cpu_profiles_and_mock_runs_remain_isolated(self):
        from tests.test_test_lab import config
        from time import monotonic, sleep
        observer,_=self.pair(['observe'])
        self.assertEqual(self.request('/api/test-lab/capabilities',headers=observer)[0],403)
        body={'config':config()}
        self.assertEqual(self.request('/api/test-lab/config/save',body,observer)[0],403)
        control,_=self.pair(['control'])
        self.assertEqual(self.request('/api/test-lab/capabilities',headers=control)[0],403)
        lab_grant,_=self.pair(['lab'])
        with patch('yggdrasil.test_lab.Ollama.status', return_value={
                'models':['qwen3.8:27b'], 'reachable':True}):
            status,caps,_=self.request('/api/test-lab/capabilities',headers=lab_grant)
        self.assertEqual(status,200)
        self.assertEqual(caps['remote_devices'],['mock','cpu'])
        self.assertFalse(caps['gpu_available_remotely'])
        cpu=config();cpu['device']='cpu';cpu['model']='qwen3.8:27b'
        status,cpu_saved,_=self.request('/api/test-lab/config/save',{'config':cpu},lab_grant)
        self.assertEqual(status,200,cpu_saved)
        self.assertEqual(cpu_saved['config']['device'],'cpu')
        with patch('yggdrasil.test_lab.Ollama.status', return_value={
                'models':['qwen3.8:27b'], 'reachable':True}):
            status,cpu_ready,_=self.request('/api/test-lab/readiness',{'config':cpu},lab_grant)
        self.assertEqual(status,200,cpu_ready)
        self.assertEqual(cpu_ready['state'],'READY')
        request_id='b'*32
        with patch.object(self.service.lab,'start',return_value={'id':'c'*32,'started':True}) as start:
            status,started,_=self.request('/api/test-lab/run/start',
                {'config_id':cpu_saved['id'],'request_id':request_id},lab_grant)
        self.assertEqual(status,200,started)
        start.assert_called_once_with({'config_id':cpu_saved['id'],'request_id':request_id})
        self.assertFalse(self.service.lab.worker_busy(), 'mocked remote CPU-start gate must not spawn a worker')
        gpu=config();gpu['device']='gpu';gpu['model']='qwen3.8:27b'
        self.assertEqual(self.request('/api/test-lab/config/save',{'config':gpu},lab_grant)[0],403)
        status,saved,_=self.request('/api/test-lab/config/save',body,lab_grant)
        self.assertEqual(status,200)
        status,ready,_=self.request('/api/test-lab/readiness',body,lab_grant)
        self.assertEqual(status,200)
        self.assertEqual(ready['state'],'READY')
        status,run,_=self.request('/api/test-lab/run/start',
            {'config_id':saved['id'],'request_id':'a'*32},lab_grant)
        self.assertEqual(status,200)
        deadline=monotonic()+20
        while monotonic()<deadline:
            result=self.request('/api/test-lab/status/'+run['id'],headers=lab_grant)[1]
            if result.get('state')=='COMPLETE':break
            sleep(.1)
        self.assertEqual(result.get('state'),'COMPLETE',result)
        self.assertTrue(any(item.endswith('actions.csv') for item in result['exports_available']))
        deadline=monotonic()+5
        while monotonic()<deadline and self.service.lab.worker_busy():
            sleep(.02)
        self.assertFalse(self.service.lab.worker_busy(), 'completed worker must release its lease before deletion')
        worker=self.service.lab.process
        if worker is not None:
            worker.wait(timeout=5)
        with closing(HTTPConnection('127.0.0.1',self.server.server_port,timeout=3)) as c:
            c.request('GET','/watchtower/api/test-lab/export?run='+run['id']+'&artifact=report.md',
                      headers={'Host':self.origin.split('//')[1],'Origin':self.origin,**lab_grant})
            with c.getresponse() as response:
                self.assertEqual(response.status,200)
                self.assertIn(b'Test Lab',response.read())
        status,deleted,_=self.request('/api/test-lab/run/delete',{'id':run['id']},lab_grant)
        self.assertEqual(status,200,deleted)

    def test_remote_testlab_resource_refusal_is_reported_and_notified(self):
        from tests.test_test_lab import config
        from yggdrasil.resource_governance import AdmissionRefused
        lab_grant,_=self.pair(['lab'])
        saved=config()
        saved['device']='mock'
        status,record,_=self.request('/api/test-lab/config/save',{'config':saved},lab_grant)
        self.assertEqual(status,200,record)
        request_id='d'*32
        refusal=AdmissionRefused('world_limit','Configured maximum running worlds has been reached')
        with patch.object(self.service.resources,'reserve',side_effect=refusal):
            status,body,_=self.request('/api/test-lab/run/start',
                {'config_id':record['id'],'request_id':request_id},lab_grant)
        self.assertEqual(status,400)
        self.assertIn('Configured maximum running worlds has been reached',body.get('error',''))
        notice=next(item for item in self.service.notifications.list()
                    if item['source_key']=='resource-refused:'+request_id)
        self.assertEqual(notice['world'],'test-lab')
        self.assertEqual(notice['category'],'resource_refused')
        self.assertEqual(notice['summary'],'A new recorded YGGDRASIL event is available.')
        self.assertEqual(self.service.lab.runs(),[])

    def test_global_resource_policy_and_notifications_are_role_checked_and_persistent(self):
        observer,_=self.pair(['observe'])
        self.assertEqual(self.request('/api/resources',headers=observer)[0],200)
        self.assertEqual(self.request('/api/notifications',headers=observer)[0],200)
        policy=self.request('/api/resources',headers=observer)[1]['requested_policy']
        policy['max_running_worlds']=2
        request={'request_id':str(uuid4()),'policy':policy}
        self.assertEqual(self.request('/api/resources/policy',request,observer)[0],403)
        control,_=self.pair(['control'])
        status,result,_=self.request('/api/resources/policy',request,control)
        self.assertEqual(status,200)
        self.assertEqual(result['requested_policy']['max_running_worlds'],2)
        self.assertTrue(self.request('/api/resources/policy',request,control)[1]['replayed'])
        notice={'world':self.world,'resident':None,'category':'resident_message','enabled':False,
                'quiet_start':'22:00','quiet_end':'07:00','priority':'high','private_content':False}
        self.assertEqual(self.request('/api/notifications/preferences',notice,observer)[0],403)
        self.assertEqual(self.request('/api/notifications/preferences',notice,control)[0],200)


if __name__=='__main__':
    unittest.main()
