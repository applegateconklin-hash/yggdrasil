import unittest
from resident_compute.session_clock import SessionClock
class FakeClock:
 def __init__(self):self.now=0.0
 def __call__(self):return self.now
 def advance(self,n):self.now+=n
class SessionClockTests(unittest.TestCase):
 def test_wait_kinds_and_explicit_suspension_are_accounted_separately(self):
  c=FakeClock();t=SessionClock(active_limit=20,idle_limit=100,session_limit=200,clock=c)
  t.program_started();c.advance(2);t.waiting("resident_inference");c.advance(5)
  t.set_wait_kind("owner_interaction");c.advance(15)
  t.set_wait_kind("program_suspended");c.advance(60)
  self.assertEqual(t.termination(),None)
  t.resumed();c.advance(4)
  self.assertEqual(t.termination(),None)
  self.assertEqual(t.values()["wait_seconds"],{"resident_inference":5,"owner_interaction":15,"program_suspended":60})
  self.assertEqual(t.values()["active_seconds"],6)
 def test_human_waits_do_not_spend_active_allowance(self):
  for delay in (5,15,60,300,1800):
   with self.subTest(delay=delay):
    c=FakeClock();t=SessionClock(active_limit=120,idle_limit=1801,session_limit=7200,clock=c)
    c.advance(3);t.program_started();c.advance(2);t.waiting();c.advance(delay)
    self.assertEqual(t.values()["active_seconds"],2)
    self.assertEqual(t.startup_seconds(),3)
    self.assertIsNone(t.termination())
    t.resumed();c.advance(3)
    self.assertEqual(t.values()["active_seconds"],5)
 def test_cpu_limit_applies_after_wait_and_wait_cannot_reset_it(self):
  c=FakeClock();t=SessionClock(active_limit=10,idle_limit=1801,session_limit=7200,clock=c)
  t.program_started();c.advance(6);t.waiting();c.advance(300);t.resumed();c.advance(5)
  self.assertEqual(t.termination(),"execution_timeout")
 def test_idle_and_session_limits(self):
  c=FakeClock();t=SessionClock(active_limit=120,idle_limit=300,session_limit=3600,clock=c);t.program_started();t.waiting();c.advance(300)
  self.assertEqual(t.termination(),"idle_timeout")
  c=FakeClock();t=SessionClock(active_limit=120,idle_limit=7200,session_limit=3600,clock=c);t.program_started();t.waiting();c.advance(3600)
  self.assertEqual(t.termination(),"session_timeout")
if __name__=="__main__":unittest.main()
