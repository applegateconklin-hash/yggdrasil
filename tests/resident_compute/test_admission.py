import tempfile
import sqlite3
import threading
import time
import unittest
from pathlib import Path
from resident_compute import AdapterError, HostAdmission, ExecutionAdapterV1, WasiRuntime

ROOT=Path(__file__).resolve().parents[2]
ASSETS=ROOT/"resident_compute"/".runtime"
RUNTIME=WasiRuntime(ASSETS/"wasmtime/wasmtime-v51.0.2-x86_64-windows/wasmtime.exe",ASSETS/"python-wasi/python.wasm",ASSETS/"python-wasi/lib")

class AdmissionTests(unittest.TestCase):
    def test_fifo_bounded_admission_and_queued_cancellation(self):
        with tempfile.TemporaryDirectory(prefix="ygg-admission-fifo-") as d:
            path=Path(d)/"ledger.sqlite"
            controller=HostAdmission(path,host_programs=1,per_world=1,per_resident=1)
            waiter=HostAdmission(path,host_programs=1,per_world=1,per_resident=1,max_wait_seconds=5)
            held=controller.admit("i","w","holder","inc-hold")
            order=[];granted={};errors={}
            def request(name):
                try:
                    token=waiter.admit("i","w",name,"inc-"+name)
                    granted[name]=token;order.append(name)
                except AdapterError as exc:errors[name]=exc.code
            first=threading.Thread(target=request,args=("first",));second=threading.Thread(target=request,args=("second",))
            first.start()
            deadline=time.monotonic()+1
            while time.monotonic()<deadline:
                db=sqlite3.connect(path);count=db.execute("SELECT count(*) FROM admission_queue").fetchone()[0];db.close()
                if count>=1:break
                time.sleep(.01)
            second.start()
            deadline=time.monotonic()+1
            while time.monotonic()<deadline:
                db=sqlite3.connect(path);count=db.execute("SELECT count(*) FROM admission_queue").fetchone()[0];db.close()
                if count>=2:break
                time.sleep(.01)
            controller.release(held,"inc-hold")
            deadline=time.monotonic()+3
            while "first" not in granted and time.monotonic()<deadline:time.sleep(.01)
            self.assertEqual(order,["first"],errors)
            waiter.release(granted["first"],"inc-first")
            first.join(2);second.join(2)
            self.assertEqual(order,["first","second"])
            waiter.release(granted["second"],"inc-second")
            held=controller.admit("i","w","holder","inc-hold-2")
            cancel=threading.Event();cancelled={}
            def request_cancelled():
                try:waiter.admit("i","w","cancelled","inc-cancel",cancel_event=cancel)
                except AdapterError as exc:cancelled["code"]=exc.code
            thread=threading.Thread(target=request_cancelled);thread.start()
            deadline=time.monotonic()+1
            while time.monotonic()<deadline:
                db=sqlite3.connect(path);count=db.execute("SELECT count(*) FROM admission_queue").fetchone()[0];db.close()
                if count:break
                time.sleep(.01)
            cancel.set();thread.join(1);controller.release(held,"inc-hold-2")
            self.assertEqual(cancelled["code"],"admission_cancelled")
            db=sqlite3.connect(path);self.assertEqual(db.execute("SELECT count(*) FROM admission_queue").fetchone()[0],0);db.close()
    def test_cross_instance_quotas_incarnation_and_recovery(self):
        with tempfile.TemporaryDirectory(prefix="ygg-host-admission-") as d:
            path=Path(d)/"ledger.sqlite"
            one=HostAdmission(path,host_programs=2,per_world=2,per_resident=1,stale_after=10)
            two=HostAdmission(path,host_programs=2,per_world=2,per_resident=1,stale_after=10)
            a=one.admit("i","w","r1","inc-A",now=100)
            with self.assertRaises(AdapterError) as caught:two.admit("i","w","r1","inc-A",now=101)
            self.assertEqual(caught.exception.code,"resident_capacity")
            b=two.admit("i","w","r2","inc-A",now=101)
            with self.assertRaises(AdapterError) as caught:one.admit("i","w","r3","inc-A",now=102)
            self.assertEqual(caught.exception.code,"host_capacity")
            with self.assertRaises(AdapterError) as caught:one.heartbeat(a,"inc-B",now=103)
            self.assertEqual(caught.exception.code,"stale_reservation")
            one.heartbeat(a,"inc-A",now=109)
            self.assertEqual(two.snapshot(now=109)["host_active"],2)
            self.assertEqual(two.snapshot(now=120)["host_active"],0)

    def test_running_wasi_reservation_is_renewed_until_cancel(self):
        if not RUNTIME.available():self.skipTest("Pinned WASI runtime unavailable")
        with tempfile.TemporaryDirectory(prefix="ygg-admission-live-") as d:
            path=Path(d)
            ledger=HostAdmission(path/"host.sqlite",host_programs=1,per_world=1,per_resident=1,stale_after=3)
            first=ExecutionAdapterV1.create_environment(path/"a","i","w","r1",RUNTIME)
            second=ExecutionAdapterV1.create_environment(path/"b","i","w","r2",RUNTIME)
            try:
                first.configure_admission(ledger,runtime_incarnation="inc-a")
                second.configure_admission(HostAdmission(path/"host.sqlite",host_programs=1,per_world=1,per_resident=1,stale_after=3),runtime_incarnation="inc-b")
                p1=first.create_project(first.context(),"waiter")["project_id"]
                first.write_file(first.context(),p1,"main.py","input('hold')\n")
                eid=first.execute(first.context(),p1,"main.py")["execution_id"]
                deadline=time.monotonic()+8
                while time.monotonic()<deadline:
                    if first.inspect_execution(first.context(),eid)["state"]=="waiting_for_input":break
                    time.sleep(.05)
                self.assertEqual(first.inspect_execution(first.context(),eid)["state"],"waiting_for_input")
                time.sleep(4)
                p2=second.create_project(second.context(),"blocked")["project_id"]
                second.write_file(second.context(),p2,"main.py","print('no')\n")
                with self.assertRaises(AdapterError) as caught:second.execute(second.context(),p2,"main.py")
                self.assertEqual(caught.exception.code,"host_capacity")
                first.terminate(first.context(),eid)
                self.assertEqual(ledger.snapshot()["host_active"],0)
            finally:
                first.destroy_disposable_environment();second.destroy_disposable_environment()

if __name__=="__main__":unittest.main()
