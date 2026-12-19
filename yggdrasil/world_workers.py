"""Exclusive per-world worker ownership and shared inference admission."""
from contextlib import closing
import os
import threading
import time

from .inference_broker import InferenceBroker
from .management_projection import Catalog
from .world_manager import checked_path


class WorldWorkers:
    """Own several registered worlds independently inside one host process.

    Store's per-database FileLease is the cross-process exclusivity boundary;
    the supervisor lock protects this process's worker map and lifecycle calls.
    """
    def __init__(self, base, installation_id, factory, *, broker=None, clock=time.monotonic):
        self.base=base.resolve(); self.installation_id=installation_id; self.factory=factory
        self.broker=broker or InferenceBroker(clock=clock); self.owns_broker=broker is None
        self.catalog=Catalog(self.base); self.lock=threading.RLock(); self.workers={}; self.clock=clock

    def list(self):
        items,_=self.catalog.registered()
        with self.lock:
            return [self._record(item.id,item.label) for item in items]

    def simulation(self, world):
        """Return this process's registered simulation, if it is owned here."""
        with self.lock:
            entry = self.workers.get(world)
            return entry[0] if entry else None

    def _record(self, world, name=None):
        item=next((x for x in self.catalog.registered()[0] if x.id==world),None)
        if item is None: raise ValueError("World is not registered with this installation.")
        path=checked_path(self.base,item)
        with self.lock: entry=self.workers.get(world)
        if not entry:
            return {"world":world,"name":item.label,"state":"stopped","resident":None,"runtime":None}
        sim,thread,started=entry
        with sim.store.lock: resident=sim.store.state(sim.store.db).get("identity")
        state = ("failure" if sim.error or (not thread.is_alive() and not sim.closed) else
                 "stopped" if sim.closed else "paused" if sim.paused else
                 "inference_in_progress" if sim.busy else "running")
        return {"world":world,"name":item.label,"state":state,"resident":resident,
                "runtime":sim.runtime_id,"pid":os.getpid(),"thread":thread.name,
                "execution":"in-process-thread",
                "started_monotonic":started,"database":str(path),"tick":sim.tick(),
                "busy":sim.busy,"worker_alive":thread.is_alive(),"queue":self.broker.status(),"error":sim.error}

    def start(self, world):
        with self.lock:
            if world in self.workers: return self._record(world)
            item=next((x for x in self.catalog.registered()[0] if x.id==world),None)
            if item is None: raise ValueError("World is not registered with this installation.")
            path=checked_path(self.base,item)
            sim=self.factory(path,world,self.broker,self.installation_id)
            thread=sim.worker
            self.workers[world]=(sim,thread,self.clock())
            if not thread.is_alive():
                self.workers.pop(world,None);sim.stop()
                raise RuntimeError("The simulation worker did not start; its database lease was released.")
            sim.release_hold()
            return self._record(world)

    def operate(self, world, operation):
        with self.lock:
            entry=self.workers.get(world)
            if operation=="start": return self.start(world)
            if entry is None: raise ValueError("World has no worker to operate.")
            sim=entry[0]
            if operation in {"pause","resume"}:
                sim.admin(operation,{})
            elif operation=="stop":
                sim.stop();self.workers.pop(world,None)
            elif operation=="restart":
                sim.stop();self.workers.pop(world,None)
                return self.start(world)
            else: raise ValueError("Unsupported world lifecycle operation.")
            return self._record(world)

    def close(self):
        errors=[]
        for world in list(self.workers):
            try:self.operate(world,"stop")
            except BaseException as exc:errors.append((world,str(exc)))
        if self.owns_broker and not self.broker.close(): errors.append(("broker","shutdown timeout"))
        if errors: raise RuntimeError(f"Some world workers did not stop cleanly: {errors}")
