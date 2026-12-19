"""Deterministic active, idle and total-session time accounting."""
from __future__ import annotations
import time

class SessionClock:
    def __init__(self,*,active_limit,idle_limit,session_limit,clock=time.monotonic):
        self.clock=clock;self.active_limit=active_limit;self.idle_limit=idle_limit;self.session_limit=session_limit
        self.started=clock();self.active_seconds=0.0;self.program_started_at=None;self._active_since=None;self.wait_started=None;self.last_input=self.started
    def program_started(self):
        if self.program_started_at is None:
            self.program_started_at=self.clock();self._active_since=self.program_started_at
    def waiting(self):
        if self.wait_started is None and self._active_since is not None:
            now=self.clock();self.active_seconds+=now-self._active_since;self.wait_started=now;self.last_input=now
        elif self.wait_started is None:
            self.wait_started=self.clock();self.last_input=self.wait_started
    def resumed(self):
        if self.wait_started is not None:
            self.wait_started=None;self._active_since=self.clock()
    def input_delivered(self):self.last_input=self.clock()
    def values(self):
        now=self.clock();waiting=self.wait_started is not None
        active=self.active_seconds+(0 if waiting or self._active_since is None else now-self._active_since)
        idle=(now-self.last_input) if waiting else 0.0
        return {"active_seconds":max(0,active),"idle_seconds":max(0,idle),"session_seconds":max(0,now-self.started),"waiting":waiting}
    def startup_seconds(self):
        end=self.program_started_at if self.program_started_at is not None else self.clock()
        return max(0.0,end-self.started)
    def termination(self):
        v=self.values()
        if v["session_seconds"]>=self.session_limit:return "session_timeout"
        if v["active_seconds"]>=self.active_limit:return "execution_timeout"
        if v["waiting"] and v["idle_seconds"]>=self.idle_limit:return "idle_timeout"
        return None
