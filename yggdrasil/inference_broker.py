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
    def __init__(self, *, clock=time.monotonic, aging_seconds=30, max_wait_seconds=300,
                 max_pending=64, max_priority_burst=3, priority_resolver=None,
                 policy_resolver=None):
        if (not callable(clock) or type(aging_seconds) not in (int, float) or aging_seconds <= 0
                or type(max_wait_seconds) not in (int, float) or max_wait_seconds <= 0
                or type(max_pending) is not int or max_pending < 1
                or type(max_priority_burst) is not int or max_priority_burst < 1
                or (priority_resolver is not None and not callable(priority_resolver))
                or (policy_resolver is not None and not callable(policy_resolver))):
            raise ValueError("Inference broker limits must be positive and finite.")
        self.clock, self.aging, self.max_wait = clock, aging_seconds, max_wait_seconds
        self.max_pending = max_pending
        self.max_priority_burst = max_priority_burst
        self.priority_resolver = priority_resolver
        self.policy_resolver = policy_resolver
        self.priority_burst = 0
        self.condition = threading.Condition()
        self.pending = deque()
        self.active = None
        self.runtimes = {}
        self.closed = False
        self.completed = 0
        self.cancelled = 0
        self.worker = threading.Thread(target=self._run, name="yggdrasil-inference-broker", daemon=True)
        self.worker.start()

    def register_runtime(self, installation, world, resident, incarnation):
        """Bind one live runtime incarnation to an installation/world/resident tuple."""
        key = (installation, world, resident)
        with self.condition:
            if self.closed:
                raise RuntimeError("Inference broker is closed.")
            prior = self.runtimes.get(key)
            if prior and prior != incarnation:
                raise RuntimeError("Another runtime incarnation is already registered for this resident.")
            self.runtimes[key] = incarnation

    def retire_runtime(self, installation, world, resident, incarnation):
        """Retire only the matching runtime and cancel its queued/in-flight requests."""
        key = (installation, world, resident)
        with self.condition:
            if self.runtimes.get(key) == incarnation:
                self.runtimes.pop(key, None)
            for request in list(self.pending):
                if ((request.installation, request.world, request.resident, request.incarnation) ==
                        (installation, world, resident, incarnation)):
                    self.pending.remove(request)
                    request.cancelled.set()
                    request.error = RuntimeError("Inference runtime was retired before admission.")
                    request.finished.set()
                    self.cancelled += 1
            if (self.active and (self.active.installation, self.active.world, self.active.resident,
                                 self.active.incarnation) == (installation, world, resident, incarnation)):
                self.active.cancelled.set()
            self.condition.notify_all()

    def submit(self, request):
        if request.deadline <= self.clock():
            raise TimeoutError("Inference request deadline has elapsed.")
        if type(request.priority) is not int or not -1000 <= request.priority <= 1000:
            raise ValueError("Inference priority must be an integer from -1000 through 1000.")
        with self.condition:
            if self.closed: raise RuntimeError("Inference broker is closed.")
            limits = self.policy_resolver() if self.policy_resolver else {}
            queue_limit = limits.get("inference_queue_limit", self.max_pending)
            key = (request.installation, request.world, request.resident)
            if self.runtimes.get(key) != request.incarnation:
                raise RuntimeError("Inference request belongs to a stale or unregistered runtime.")
            if any((r.installation, r.world, r.resident) == key for r in self.pending) or (
                    self.active and (self.active.installation, self.active.world, self.active.resident) == key):
                raise RuntimeError("This resident already has an outstanding inference request.")
            if len(self.pending) >= queue_limit:
                raise RuntimeError("Shared inference queue is full; retry after an admitted request completes.")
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
                request.cancelled.set(); self.cancelled += 1
                self.condition.notify_all(); return "cancelled"
            if self.active and self.active.id == request_id:
                if not self.active.cancelled.is_set(): self.cancelled += 1
                self.active.cancelled.set(); return "in_flight"
            return "unknown"

    def _rank(self, request, now):
        age = max(0, now-request.enqueued)
        # Permanent priority is honored initially; aging eventually prevents starvation.
        priority = request.priority
        if self.priority_resolver is not None:
            priority = self.priority_resolver(request.world, priority)
        limits = self.policy_resolver() if self.policy_resolver else {}
        aging = limits.get("aging_seconds", self.aging)
        return (priority + int(age // aging), -request.enqueued)

    def _run(self):
        while True:
            with self.condition:
                while not self.pending and not self.closed: self.condition.wait()
                if self.closed and not self.pending: return
                now = self.clock()
                expired=[r for r in self.pending if now >= r.deadline or now-r.enqueued >= self.max_wait]
                for item in expired:
                    self.pending.remove(item)
                    item.error=TimeoutError("Inference request expired while waiting for admission.")
                    item.finished.set()
                if not self.pending: continue
                # Priority affects the first few admissions, then the oldest request
                # gets a turn. This is a decision-count fairness bound even when
                # class priorities differ by more than the timeout can age away.
                if self.priority_burst >= self.max_priority_burst:
                    request = min(self.pending, key=lambda r: r.enqueued)
                    self.priority_burst = 0
                else:
                    request = max(self.pending, key=lambda r:self._rank(r, now))
                    self.priority_burst += 1
                self.pending.remove(request); self.active=request
            try:
                if request.cancelled.is_set(): continue
                if now >= request.deadline: raise TimeoutError("Inference request deadline elapsed in queue.")
                request.result=request.callback(request.cancelled)
                key = (request.installation, request.world, request.resident)
                with self.condition:
                    if (self.runtimes.get(key) != request.incarnation or request.cancelled.is_set()):
                        raise RuntimeError("Inference response belongs to a cancelled or stale runtime.")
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
                    "completed":self.completed,"cancelled":self.cancelled,"serialized":True,
                    "max_priority_burst": self.max_priority_burst,
                    "registered_runtimes":len(self.runtimes),
                    "queue_limit":((self.policy_resolver() or {}).get("inference_queue_limit",self.max_pending)
                                   if self.policy_resolver else self.max_pending)}

    def close(self, timeout=5):
        with self.condition:
            self.closed=True
            for request in self.pending:
                request.cancelled.set()
                request.error=RuntimeError("Inference broker is shutting down.")
                request.finished.set()
                self.cancelled+=1
            self.pending.clear()
            if self.active: self.active.cancelled.set()
            self.condition.notify_all()
        self.worker.join(timeout)
        return not self.worker.is_alive()
