"""Read a supervised Windows worker's CPU time and peak working set."""

import ctypes
from ctypes import wintypes


class _Memory(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]


def usage(process):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel.GetProcessTimes.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                       ctypes.c_void_p, ctypes.c_void_p)
    kernel.GetProcessTimes.restype = wintypes.BOOL
    psapi.GetProcessMemoryInfo.argtypes = (ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD)
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    creation, exit_time, kernel_time, user_time = (ctypes.c_ulonglong() for _ in range(4))
    handle = int(process._handle)
    cpu = None
    if kernel.GetProcessTimes(handle, ctypes.byref(creation), ctypes.byref(exit_time),
                              ctypes.byref(kernel_time), ctypes.byref(user_time)):
        cpu = round((kernel_time.value + user_time.value) / 10_000_000, 4)
    counters = _Memory()
    counters.cb = ctypes.sizeof(counters)
    peak = current = None
    if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
        peak = counters.PeakWorkingSetSize
        current = counters.WorkingSetSize
    return {"process_cpu_seconds": cpu, "peak_working_set_bytes": peak,
            "current_working_set_bytes": current}
