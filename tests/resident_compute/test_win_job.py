"""Bounded disposable verification of native Windows Job Object memory limits."""
import os, subprocess, sys, unittest
from resident_compute.win_job import WindowsJob

@unittest.skipUnless(os.name=="nt","Windows Job Object qualification requires Windows")
class WindowsJobTests(unittest.TestCase):
 def test_reduced_process_memory_limit_terminates_allocation_child(self):
  # The child is trusted test machinery, never resident source. 64 MiB is far
  # below workstation RAM; the child attempts a bounded 192 MiB allocation.
  source="import time; x=bytearray(192*1024*1024); time.sleep(.2); print(len(x))"
  job=WindowsJob(64*1024*1024)
  child=None
  try:
   child=subprocess.Popen([sys.executable,"-c",source],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW|0x4)
   job.assign(child);job.resume(child)
   try:out,err=child.communicate(timeout=12)
   except subprocess.TimeoutExpired:
    child.kill();child.communicate();self.fail("bounded memory probe did not terminate")
   self.assertNotEqual(child.returncode,0,"child exceeded Job limit without termination")
  finally:
   if child and child.poll() is None:child.kill();child.wait(timeout=3)
   job.close()

if __name__=="__main__":unittest.main()
