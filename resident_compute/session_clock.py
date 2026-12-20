"""Deterministic active, idle and total-session time accounting."""
from __future__ import annotations
import time

class SessionClock:
    def __init__(self,*,active_limit,idle_limit,session_limit,clock=time.monotonic):
        self.clock=clock;self.active_limit=active_limit;self.idle_limit=idle_limit;self.session_limit=session_limit
        self.started=clock();self.active_seconds=0.0;self.program_started_at=None;self._active_since=None;self.wait_started=None;self.wait_kind=None;self.wait_totals={"resident_inference":0.0,"owner_interaction":0.0,"program_suspended":0.0};self.last_input=self.started
    def program_started(self):
        if self.program_started_at is None:
            self.program_started_at=self.clock();self._active_since=self.program_started_at
    def waiting(self,kind="resident_inference"):
        if kind not in self.wait_totals:raise ValueError("Unsupported wait kind")
        if self.wait_started is None and self._active_since is not None:
            now=self.clock();self.active_seconds+=now-self._active_since;self.wait_started=now;self.wait_kind=kind;self.last_input=now
        elif self.wait_started is None:
            self.wait_started=self.clock();self.wait_kind=kind;self.last_input=self.wait_started
        else:self.set_wait_kind(kind)
    def set_wait_kind(self,kind):
        if kind not in self.wait_totals:raise ValueError("Unsupported wait kind")
        if self.wait_started is None:raise ValueError("Program is not waiting")
        now=self.clock();self.wait_totals[self.wait_kind]+=max(0.0,now-self.wait_started);self.wait_started=now;self.wait_kind=kind
    def resumed(self):
        if self.wait_started is not None:
            now=self.clock();self.wait_totals[self.wait_kind]+=max(0.0,now-self.wait_started)
            self.wait_started=None;self._active_since=self.clock()
    def suspend(self):
        now=self.clock();previous=self.wait_kind if self.wait_started is not None else None
        if self.wait_started is None and self._active_since is not None:
            self.active_seconds+=max(0.0,now-self._active_since);self._active_since=None
            self.wait_started=now;self.wait_kind="program_suspended"
        elif self.wait_started is not None:self.set_wait_kind("program_suspended")
        else:raise ValueError("Program clock has not started")
        return previous
    def resume_suspension(self,previous_wait_kind=None):
        if self.wait_kind!="program_suspended" or self.wait_started is None:raise ValueError("Program is not suspended")
        now=self.clock();self.wait_totals["program_suspended"]+=max(0.0,now-self.wait_started)
        if previous_wait_kind is None:self.wait_started=None;self.wait_kind=None;self._active_since=now
        else:self.wait_started=now;self.wait_kind=previous_wait_kind
    def input_delivered(self):self.last_input=self.clock()
    def values(self):
        now=self.clock();waiting=self.wait_started is not None
        active=self.active_seconds+(0 if waiting or self._active_since is None else now-self._active_since)
        idle=(now-self.last_input) if waiting else 0.0
        waits=dict(self.wait_totals)
        if waiting:waits[self.wait_kind]+=max(0.0,now-self.wait_started)
        return {"active_seconds":max(0,active),"idle_seconds":max(0,idle),"session_seconds":max(0,now-self.started),"waiting":waiting,"wait_kind":self.wait_kind,"wait_seconds":waits}
    def startup_seconds(self):
        end=self.program_started_at if self.program_started_at is not None else self.clock()
        return max(0.0,end-self.started)
    def termination(self):
        v=self.values()
        if v["session_seconds"]>=self.session_limit:return "session_timeout"
        if v["active_seconds"]>=self.active_limit:return "execution_timeout"
        if v["waiting"] and v["wait_kind"]!="program_suspended" and v["idle_seconds"]>=self.idle_limit:return "idle_timeout"
        return None
