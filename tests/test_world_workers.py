from contextlib import closing
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from uuid import uuid4

from tests.support import MockProvider, until
from yggdrasil.knowledge import LocalArchive
from yggdrasil.inference_broker import InferenceBroker
from yggdrasil.desktop import Settings
from yggdrasil import mail, making
from yggdrasil.management import Management, RuntimeBridge
from yggdrasil.server import LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store, utc
from yggdrasil.world_manager import WorldManager, checked_path
from yggdrasil.world_workers import WorldWorkers
from yggdrasil.process_world_workers import ProcessWorldWorkers
from resident_compute.runtime import WasiRuntime
from resident_compute.service import ServiceComputeResources


class ConcurrentWorldWorkerTests(unittest.TestCase):
    @staticmethod
    def _capture_crash(proxy, errors):
        try: proxy.call('crash')
        except RuntimeError as exc: errors.append(str(exc))

    def test_process_workers_isolate_ginnungagap_programs_across_world_restart(self):
        assets = Path("resident_compute/.runtime")
        runtime = WasiRuntime(None, assets / "python-wasi/python.wasm", assets / "python-wasi/lib")
        if not runtime.available():
            self.skipTest("Pinned CPython-WASI assets are not bootstrapped in this checkout")
        with TemporaryDirectory() as folder:
            base = Path(folder) / "root.sqlite3"
            broker = InferenceBroker()
            with closing(Store(base)) as store:
                source = store.world_id
                with store.transaction() as db:
                    state = store.state(db)
                    state["config"].update(paused=False, retries=0, interval=2)
                    store.save(db, state)
            manager = WorldManager(base, source)
            primary_provider = MockProvider([{"choice": "awaken", "title": "World A",
                                             "body": "Synthetic Midgard resident."}])
            primary = manager.start(lambda store: Simulation(store, primary_provider, LocalArchive(),
                inference_broker=broker, installation_id="process-compute-qualification"))
            worlds = []
            workers = None
            admission = None
            service = None
            try:
                for name, preset, seed in (("Process Void", "VOID", 701),
                                           ("Process Frontier", "FRONTIER", 702)):
                    definition = {"version": 1, "world_type": "GINNUNGAGAP",
                        "environment_preset": preset, "seed": seed,
                        "configuration": {"laboratory_mode": True, "computing_enabled": True}}
                    item = manager.spawn({"confirm": True, "name": name, "terrain": "custom",
                        "seed": seed, "welcome_letter": False, "classification": "test",
                        "world_definition": definition}, manager.selection())
                    with manager.update() as db:
                        manager.insert(db, item)
                    with closing(Store(checked_path(base, item), create=False, expected_world=item.id)) as store, store.transaction() as db:
                        state = store.state(db)
                        state["config"].update(paused=False, retries=0, interval=2)
                        store.save(db, state)
                    worlds.append(item.id)
                service = ServiceComputeResources(Path(folder) / "resident-compute-service",
                    bundled_runtime=assets, laboratory_enabled=True, host_programs=3,
                    per_world=2, per_resident=2)
                admission = service.admission
                providers = {}
                def provider_factory(world):
                    provider = MockProvider([{"choice": "awaken", "title": "Synthetic " + world[:6],
                                              "body": "Independent process resident."}])
                    providers[world] = provider
                    return provider
                workers = ProcessWorldWorkers(base, "process-compute-qualification",
                    provider_factory=provider_factory, broker=broker,
                    worker_options=service.worker_options())
                started = [workers.start(world) for world in worlds]
                self.assertTrue(all(item["execution"] == "isolated-process" for item in started))
                self.assertNotEqual(started[0]["pid"], started[1]["pid"])
                self.assertIsNone(primary.computer, "Midgard must not receive a resident computer.")
                until(lambda: primary.snapshot().get("identity") is not None
                      and all(workers.simulation(world).snapshot().get("identity") is not None for world in worlds), timeout=12)
                self.assertTrue(primary_provider.calls, "World A must use synthetic inference.")
                self.assertTrue(all(providers[world].calls for world in worlds),
                                "Both process workers must use synthetic inference.")
                self.assertEqual([workers.simulation(world).snapshot()["world_id"] for world in worlds], worlds)
                void, frontier = [workers.simulation(world) for world in worlds]
                self.assertTrue(void.snapshot()["identity"]["id"] != frontier.snapshot()["identity"]["id"])
                def action(proxy, operation, arguments, label):
                    return proxy.computer_action(operation, arguments, "process-fixture-" + label)
                def start_program(proxy, name, code, label):
                    created = action(proxy, "project_create", {"name": name}, label + "-project")
                    project = created["result"]["project_id"]
                    action(proxy, "file_create", {"project_id": project, "path": "main.py", "text": code},
                           label + "-source")
                    run = action(proxy, "program_run", {"project_id": project, "entry": "main.py"}, label + "-run")
                    return project, run["result"]["execution_id"]
                def wait_program(proxy, execution_id, expected, label):
                    deadline = time.monotonic() + 60
                    last = None
                    sequence = 0
                    while time.monotonic() < deadline:
                        last = action(proxy, "program_status", {"execution_id": execution_id},
                                      label + "-" + str(sequence))
                        sequence += 1
                        state = last.get("result", {}).get("state")
                        if state == expected:
                            return last["result"]
                        if state in {"runtime_error", "failed", "sandbox_unavailable", "service_interruption"}:
                            self.fail({"execution": execution_id, "expected": expected, "receipt": last})
                        time.sleep(.1)
                    output = action(proxy, "program_output", {"execution_id": execution_id, "after": 0,
                                                                 "budget": 2048}, label + "-diagnostic-output")
                    self.fail({"execution": execution_id, "expected": expected, "last": last,
                               "output": output})
                project_b, waiting_b = start_program(void, "shared-name", "input('World B> ')\n", "b-wait")
                project_c, waiting_c = start_program(frontier, "shared-name", "input('World C> ')\n", "c-wait")
                self.assertNotEqual(project_b, project_c)
                wait_program(void, waiting_b, "waiting_for_input", "b-wait-status")
                wait_program(frontier, waiting_c, "waiting_for_input", "c-wait-status")
                self.assertEqual(admission.snapshot()["host_active"], 2)
                owner_id = "synthetic-owner-service"
                created = action(void, "project_create", {"name": "owner-play"}, "owner-project")
                owner_project = created["result"]["project_id"]
                owner_source = ("name = input('Owner name> ')\n"
                    "print('Welcome, ' + name)\n"
                    "open('owner-save.json', 'w').write(name)\n")
                action(void, "file_create", {"project_id": owner_project, "path": "main.py",
                    "text": owner_source}, "owner-source")
                owner_revision = action(void, "revision_save", {"project_id": owner_project,
                    "label": "published"}, "owner-revision")["result"]["revision_id"]
                before_owner = action(void, "project_facts", {"project_id": owner_project}, "owner-facts-before")
                publication = void.owner_computer_action(owner_id, "publish", {"project_id": owner_project,
                    "revision_id": owner_revision}, "owner-publish")
                self.assertTrue(publication["published"])
                player = void.owner_computer_action(owner_id, "start", {"project_id": owner_project,
                    "revision_id": owner_revision}, "owner-start")
                player_session = player["session_id"]
                run = void.owner_computer_action(owner_id, "run", {"session_id": player_session}, "owner-run")
                owner_execution = run["execution_id"]
                deadline = time.monotonic() + 60
                status_poll = 0
                while time.monotonic() < deadline:
                    status_poll += 1
                    current = void.owner_computer_action(owner_id, "status", {"session_id": player_session,
                        "execution_id": owner_execution}, f"owner-status-{status_poll}")
                    if current["state"] == "waiting_for_input":
                        break
                    time.sleep(.05)
                self.assertEqual(current["state"], "waiting_for_input", repr({"status": current,
                    "output": void.owner_computer_action(owner_id, "output", {"session_id": player_session,
                        "execution_id": owner_execution}, "owner-output-diagnostic")}))
                void.owner_computer_action(owner_id, "input", {"session_id": player_session,
                    "execution_id": owner_execution, "text": "Matthew"}, "owner-input")
                deadline = time.monotonic() + 60
                status_poll = 0
                while time.monotonic() < deadline:
                    status_poll += 1
                    current = void.owner_computer_action(owner_id, "status", {"session_id": player_session,
                        "execution_id": owner_execution}, f"owner-status-complete-{status_poll}")
                    if current["state"] == "completed":
                        break
                    time.sleep(.05)
                self.assertEqual(current["state"], "completed")
                player_output = void.owner_computer_action(owner_id, "output", {"session_id": player_session,
                    "execution_id": owner_execution}, "owner-output")
                self.assertIn("Welcome, Matthew", "".join(event["text"] for event in player_output["events"]))
                owner_save = void.owner_computer_action(owner_id, "save", {"session_id": player_session,
                    "execution_id": owner_execution, "path": "owner-save.json"}, "owner-save")
                self.assertTrue(owner_save["saved"])
                with self.assertRaises(RuntimeError):
                    void.owner_computer_action("other-owner-service", "status", {"session_id": player_session,
                        "execution_id": owner_execution}, "owner-other")
                after_owner = action(void, "project_facts", {"project_id": owner_project}, "owner-facts-after")
                self.assertEqual(before_owner["result"]["source_project_sha256"],
                                 after_owner["result"]["source_project_sha256"])
                self.assertEqual(action(void, "file_read", {"project_id": owner_project, "path": "main.py"},
                    "owner-source-after")["result"]["text"], owner_source)
                void.owner_computer_action(owner_id, "end", {"session_id": player_session}, "owner-end")
                self.assertEqual(admission.snapshot()["host_active"], 2)
                _, failure = start_program(void, "failure", "raise RuntimeError('World B isolated failure')\n", "b-failure")
                wait_program(void, failure, "runtime_error", "b-failure-status")
                self.assertEqual(action(void, "program_status", {"execution_id": waiting_b}, "b-still-waiting")
                                 ["result"]["state"], "waiting_for_input")
                self.assertEqual(action(frontier, "program_status", {"execution_id": waiting_c}, "c-unaffected")
                                 ["result"]["state"], "waiting_for_input")
                prior_frontier_runtime = workers._record(worlds[1])["runtime"]
                workers.operate(worlds[1], "restart")
                frontier = workers.simulation(worlds[1])
                self.assertNotEqual(workers._record(worlds[1])["runtime"], prior_frontier_runtime)
                self.assertEqual(action(void, "program_status", {"execution_id": waiting_b}, "b-after-c-restart")
                                 ["result"]["state"], "waiting_for_input")
                self.assertEqual(action(frontier, "program_status", {"execution_id": waiting_c}, "c-interrupted")
                                 ["result"]["state"], "service_interruption")
                self.assertEqual(admission.snapshot()["host_active"], 1)
                self.assertTrue(primary.worker.is_alive())
            finally:
                if workers:
                    workers.close()
                if service:
                    service.close()
                if primary:
                    primary.stop()
                manager.close()
                broker.close()

    def test_process_worker_has_os_identity_and_restart_recovers_same_world(self):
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
                inference_broker=broker,installation_id='process-test-installation'))
            item=manager.spawn({'confirm':True,'name':'Disposable Process World','terrain':'custom','seed':314,
                                'welcome_letter':False},manager.selection())
            with manager.update() as db: manager.insert(db,item)
            path=checked_path(base,item)
            with closing(Store(path,create=False,expected_world=item.id)) as store, store.transaction() as db:
                identity={'id':store.resident_id,'name':'Isolated Resident',
                          'description':'A disposable process isolation fixture.',
                          **{key:[] for key in ('interest','preference','goal','project','relationship')}}
                state=store.state(db);state['config'].update(paused=True,retries=0)
                state['identity']=identity;store.save(db,state)
            workers=ProcessWorldWorkers(base,'process-test-installation',
                provider_factory=lambda world:MockProvider(),broker=broker,
                worker_options={'controlled':True})
            try:
                started=workers.start(item.id)
                same=workers.start(item.id)
                self.assertEqual(same['pid'],started['pid'])
                self.assertEqual(started['execution'],'isolated-process')
                self.assertNotEqual(started['pid'],os.getpid())
                self.assertGreater(started['process_created_at'],0)
                self.assertEqual(len(started['source_identity']),64)
                self.assertGreater(started['resources']['rss_bytes'],0)
                self.assertEqual(started['state'],'paused',started)
                self.assertEqual(workers.simulation(item.id).snapshot()['identity'],identity)
                original_runtime=started['runtime']
                proxy=workers.simulation(item.id)
                proxy.admin('resume',{})
                action=proxy.call('controlled-decision')
                self.assertEqual(action['kind'],'idle')
                proxy.admin('pause',{})
                process=workers.workers[item.id][1]
                crash_errors=[]
                crashing=Thread(target=lambda: self._capture_crash(proxy,crash_errors))
                crashing.start()
                process.join(timeout=4)
                crashing.join(timeout=2)
                self.assertFalse(process.is_alive())
                self.assertEqual(workers.list()[1]['state'],'failure')
                recovered=workers.operate(item.id,'restart')
                self.assertEqual(recovered['state'],'paused')
                self.assertNotEqual(recovered['runtime'],original_runtime)
                self.assertEqual(recovered['resident']['name'],'Isolated Resident')
                workers.operate(item.id,'stop')
                with closing(Store(path,create=False,expected_world=item.id)) as store:
                    self.assertEqual(store.state(store.db)['identity'],identity)
            finally:
                workers.close();primary.stop();manager.close();broker.close()

    def test_process_world_records_mail_inventory_and_memory_stay_world_scoped(self):
        with TemporaryDirectory() as folder:
            base = Path(folder) / "root.sqlite3"
            broker = InferenceBroker()
            with closing(Store(base)) as store:
                source = store.world_id
                with store.transaction() as db:
                    state = store.state(db)
                    state["config"].update(paused=True, retries=0)
                    store.save(db, state)
            manager = WorldManager(base, source)
            primary = manager.start(lambda store: Simulation(store, MockProvider(), LocalArchive(),
                held=True, inference_broker=broker, installation_id="record-isolation"))
            worlds, providers = [], {}
            workers = None
            try:
                for index, quantity in enumerate((11, 22, 33), start=1):
                    item = manager.spawn({"confirm": True, "name": f"Record fixture {index}",
                        "terrain": "custom", "seed": 9300, "welcome_letter": False}, manager.selection())
                    with manager.update() as db:
                        manager.insert(db, item)
                    worlds.append(item.id)
                    path = checked_path(base, item)
                    with closing(Store(path, create=False, expected_world=item.id)) as store, store.transaction() as db:
                        state = store.state(db)
                        state["config"].update(paused=True, retries=0, interval=1,
                                                correspondence="portable", model=f"mock:world-{index}")
                        state["place"] = "workshop"
                        state["identity"] = {"id": store.resident_id, "name": f"Record resident {index}",
                            "description": f"Identity marker {index}.",
                            **{key: [] for key in ("interest", "preference", "goal", "project", "relationship")}}
                        event = store.event(db, state, "inhabitant", "fixture_observation",
                                            f"World-specific event marker {index}.")
                        store.remember(db, event, "observation", f"Private memory marker {index}.")
                        db.execute("INSERT INTO messages(event_id,speaker,body,pending) VALUES(?,?,?,0)",
                                   (event, "inhabitant", f"Conversation marker {index}."))
                        making.increment(db, store.resident_id, "wood", quantity)
                        mail_event = store.event(db, state, "owner", "mail_send", "Fixture owner reply.")
                        record = mail.insert(db, event=mail_event, sender="rigr", recipient=store.resident_id,
                            body=f"Private correspondence marker {index}.", kind="note",
                            key=f"fixture-key-{index}", sent=utc())
                        state["activity"] = {"kind": "reading", "label": "Reading a letter",
                                              "resource": f"mail:{record}", "until": 0}
                        store.save(db, state)
                def make_provider(world):
                    provider = MockProvider()
                    providers[world] = provider
                    return provider
                workers = ProcessWorldWorkers(base, "record-isolation", provider_factory=make_provider,
                    broker=broker, worker_options={"controlled": True})
                for world in worlds:
                    workers.start(world)
                    proxy = workers.simulation(world)
                    proxy.admin("resume", {})
                    proxy.call("controlled-decision")
                observations = {world: providers[world].calls[0] for world in worlds}
                for index, world in enumerate(worlds, start=1):
                    observation = observations[world]
                    self.assertEqual(observation["current_reading_or_document"]["body"],
                                     f"Private correspondence marker {index}.")
                    self.assertEqual(observation["messages"][0]["body"], f"Conversation marker {index}.")
                    self.assertEqual(observation["inventory"]["wood"], (11, 22, 33)[index - 1])
                    self.assertEqual(observation["identity"]["authored_self_description"],
                                     f"Identity marker {index}.")
                    self.assertIn(f"World-specific event marker {index}.",
                                  [event["summary"] for event in observation["recent_events"]])
                    self.assertEqual(workers.simulation(world).snapshot()["config"]["model"],
                                     f"mock:world-{index}")
                    for other_index in range(1, 4):
                        if other_index == index:
                            continue
                        self.assertNotIn(f"marker {other_index}.", str(observation))
                    path = checked_path(base, manager.find(world))
                    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                        # Read the exact worker-owned DB without competing for its OS lease.
                        rows = db.execute("SELECT content FROM memories").fetchall()
                        self.assertEqual([row[0] for row in rows], [f"Private memory marker {index}."])
                for world in worlds:
                    workers.operate(world, "stop")
            finally:
                if workers:
                    workers.close()
                primary.stop(); manager.close(); broker.close()

    def test_process_worker_closes_cleanly_after_host_gateway_disappears(self):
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
                inference_broker=broker,installation_id='watchdog-test'))
            item=manager.spawn({'confirm':True,'name':'Watchdog Fixture','terrain':'custom','seed':271,
                                'welcome_letter':False},manager.selection())
            with manager.update() as db: manager.insert(db,item)
            path=checked_path(base,item)
            with closing(Store(path,create=False,expected_world=item.id)) as store, store.transaction() as db:
                state=store.state(db);state['config'].update(paused=True,retries=0);store.save(db,state)
            workers=ProcessWorldWorkers(base,'watchdog-test',provider_factory=lambda world:MockProvider(),
                broker=broker)
            try:
                workers.start(item.id)
                process=workers.workers[item.id][1]
                workers.closed=True
                workers.listener.close()
                process.join(timeout=16)
                self.assertFalse(process.is_alive(),'worker should self-stop after three lost host heartbeats')
                with closing(Store(path,create=False,expected_world=item.id)) as store:
                    self.assertEqual(store.world_id,item.id)
                new_broker=InferenceBroker()
                restarted=ProcessWorldWorkers(base,'watchdog-test',provider_factory=lambda world:MockProvider(),
                    broker=new_broker)
                try:
                    fresh=restarted.start(item.id)
                    self.assertNotEqual(fresh['pid'],process.pid)
                    self.assertEqual(fresh['state'],'paused')
                    self.assertIsNone(fresh['resident'])
                    restarted.operate(item.id,'stop')
                finally:
                    restarted.close();new_broker.close()
            finally:
                workers.close();primary.stop();manager.close();broker.close()

    def test_process_world_clocks_pause_and_failure_recovery_are_independent(self):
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
                inference_broker=broker,installation_id='clock-isolation-test'))
            worlds=[]
            try:
                for name,seed in [('Clock Ash',8201),('Clock Birch',8202)]:
                    item=manager.spawn({'confirm':True,'name':name,'terrain':'custom','seed':seed,
                        'welcome_letter':False},manager.selection())
                    with manager.update() as db: manager.insert(db,item)
                    worlds.append(item.id)
                    with closing(Store(checked_path(base,item),create=False,expected_world=item.id)) as store, store.transaction() as db:
                        state=store.state(db)
                        state['config'].update(paused=False,retries=0,interval=3600)
                        state['identity']={'id':store.resident_id,'name':name,'description':'Disposable clock and failure-isolation fixture.',
                            **{key:[] for key in ('interest','preference','goal','project','relationship')}}
                        store.save(db,state)
                workers=ProcessWorldWorkers(base,'clock-isolation-test',
                    provider_factory=lambda world:MockProvider(),broker=broker)
                try:
                    first,second=worlds
                    a=workers.start(first);b=workers.start(second)
                    self.assertNotEqual(a['pid'],b['pid'])
                    until(lambda: workers._record(first)['tick'] > 0.05 and
                                 workers._record(second)['tick'] > 0.05,timeout=5)
                    workers.operate(first,'pause')
                    frozen=workers._record(first)['tick']
                    before_second=workers._record(second)['tick']
                    time.sleep(.25)
                    after_first=workers._record(first)['tick']
                    after_second=workers._record(second)['tick']
                    self.assertAlmostEqual(after_first,frozen,delta=.03)
                    self.assertGreater(after_second,before_second)
                    workers.operate(first,'resume')
                    old_pid=workers.workers[first][1].pid
                    old_runtime=workers.workers[first][0].runtime_id
                    errors=[]
                    crashing=Thread(target=lambda:self._capture_crash(workers.simulation(first),errors))
                    crashing.start();workers.workers[first][1].join(timeout=4);crashing.join(timeout=2)
                    self.assertFalse(workers.workers[first][1].is_alive())
                    self.assertEqual(workers._record(first)['state'],'failure')
                    second_before_recovery=workers._record(second)['tick']
                    time.sleep(.25)
                    self.assertGreater(workers._record(second)['tick'],second_before_recovery)
                    recovered=workers.operate(first,'restart')
                    self.assertNotEqual(recovered['pid'],old_pid)
                    self.assertNotEqual(recovered['runtime'],old_runtime)
                    self.assertEqual(recovered['resident']['id'],a['resident']['id'])
                    self.assertIn(workers._record(second)['state'],{'running','inference_in_progress'})
                finally:
                    workers.close()
            finally:
                primary.stop();manager.close();broker.close()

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
            workers=ProcessWorldWorkers(base,'synthetic-installation',
                provider_factory=lambda world:MockProvider(),broker=broker)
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
                self.assertTrue(workers.workers[second.id][1].is_alive(),workers._record(second.id))
                self.assertEqual(started['state'],'paused',started)
                self.assertEqual(primary.runtime_id,primary_id)
                self.assertTrue(primary.worker.is_alive())
                prior_runtime = started['instance']
                for action,expected in [('resume',{'running'}),('pause',{'paused'}),
                                        ('resume',{'running'}),('restart',{'running'}),('stop',{'stopped'})]:
                    result=operate(action)
                    self.assertIn(result['state'],expected,(action,result))
                    started=result
                self.assertEqual(primary.runtime_id,primary_id)
                self.assertTrue(primary.worker.is_alive())
                started=operate('start')
                proxy=workers.simulation(second.id)
                process=workers.workers[second.id][1]
                crash_errors=[]
                crashing=Thread(target=lambda:self._capture_crash(proxy,crash_errors))
                crashing.start();process.join(timeout=4);crashing.join(timeout=2)
                self.assertFalse(process.is_alive())
                self.assertTrue(crash_errors)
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
                    a=workers._record(created[0]);b=workers._record(created[1])
                    self.assertIsNotNone(a['resident']);self.assertIsNotNone(b['resident'])
                    self.assertNotEqual(a['resident']['id'],b['resident']['id'])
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
