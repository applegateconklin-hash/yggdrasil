"""Fair, serialized admission for independent resident inference requests."""
from collections import deque
from dataclasses import dataclass, field
import threading
import time
import uuid


@dataclass
class Request:
    installation: str
    world: str
    resident: str
    incarnation: str
    priority: int
    deadline: float
    callback: object
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    enqueued: float = field(default_factory=time.monotonic)
    cancelled: threading.Event = field(default_factory=threading.Event)
    finished: threading.Event = field(default_factory=threading.Event)
    result: object = None
    error: BaseException = None


class InferenceBroker:
    """One inference call at a time; resident fairness with priority aging.

    The callback owns its prompt and provider request. Only the opaque request
    identity and result are brokered; conversation and memory are never shared.
    """
    def __init__(self, *, clock=time.monotonic, aging_seconds=30, max_wait_seconds=300):
        self.clock, self.aging, self.max_wait = clock, aging_seconds, max_wait_seconds
        self.condition = threading.Condition()
        self.pending = deque()
        self.active = None
        self.closed = False
        self.completed = 0
        self.cancelled = 0
        self.worker = threading.Thread(target=self._run, name="yggdrasil-inference-broker", daemon=True)
        self.worker.start()

    def submit(self, request):
        if request.deadline <= self.clock():
            raise TimeoutError("Inference request deadline has elapsed.")
        with self.condition:
            if self.closed: raise RuntimeError("Inference broker is closed.")
            if any(r.world == request.world and r.resident == request.resident for r in self.pending) or (
                    self.active and self.active.world == request.world and self.active.resident == request.resident):
                raise RuntimeError("This resident already has an outstanding inference request.")
            self.pending.append(request)
            self.condition.notify_all()
        return request

    def complete(self, installation, world, resident, incarnation, priority, deadline, callback):
        """Synchronous provider adapter used by one simulation decision thread."""
        request=Request(installation,world,resident,incarnation,priority,deadline,callback)
        self.submit(request)
        remaining=max(0,deadline-self.clock())
        if not request.finished.wait(remaining):
            self.cancel(request.id)
            raise TimeoutError("Inference request exceeded its admission deadline.")
        if request.error: raise request.error
        if request.cancelled.is_set(): raise RuntimeError("Inference request was cancelled.")
        return request.result

    def cancel(self, request_id):
        with self.condition:
            request = next((r for r in self.pending if r.id == request_id), None)
            if request:
                request.cancelled.set(); self.condition.notify_all(); return "cancelled"
            if self.active and self.active.id == request_id:
                self.active.cancelled.set(); return "in_flight"
            return "unknown"

    def _rank(self, request, now):
        age = max(0, now-request.enqueued)
        # Permanent priority is honored initially; aging eventually prevents starvation.
        return (request.priority + int(age // self.aging), -request.enqueued)

    def _run(self):
        while True:
            with self.condition:
                while not self.pending and not self.closed: self.condition.wait()
                if self.closed and not self.pending: return
                now = self.clock()
                request = max(self.pending, key=lambda r:self._rank(r, now))
                self.pending.remove(request); self.active=request
            try:
                if request.cancelled.is_set(): continue
                if now >= request.deadline: raise TimeoutError("Inference request deadline elapsed in queue.")
                request.result=request.callback(request.cancelled)
                self.completed += 1
            except BaseException as exc:
                request.error=exc
            finally:
                request.finished.set()
                with self.condition: self.active=None; self.condition.notify_all()

    def status(self):
        with self.condition:
            now=self.clock()
            return {"queued":len(self.pending),"in_flight":self.active.id if self.active else None,
                    "oldest_wait_seconds":max((now-r.enqueued for r in self.pending),default=0),
                    "completed":self.completed,"cancelled":self.cancelled,"serialized":True}

    def close(self, timeout=5):
        with self.condition:
            self.closed=True
            for request in self.pending: request.cancelled.set()
            self.pending.clear()
            if self.active: self.active.cancelled.set()
            self.condition.notify_all()
        self.worker.join(timeout)
        return not self.worker.is_alive()
