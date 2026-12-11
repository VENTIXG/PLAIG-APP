"""Windows resource limits for the extraction sandbox: a Job Object per extraction.

The child process is added to a job that limits the memory of each process in it and the total user-mode CPU
time of the job, kills every process in the job (Tesseract included) when the job is terminated or its last
handle closed, and makes a crashing process exit instead of opening an error dialog. Processes the child starts
belong to the same job.

Only the Windows API is used (``ctypes``); this module is imported only on Windows (``sys.platform == "win32"``).
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
JOB_OBJECT_LIMIT_JOB_TIME = 0x00000004
JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x00000400
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000

_JobObjectBasicAccountingInformation = 1
_JobObjectExtendedLimitInformation = 9

_PROCESS_SET_QUOTA = 0x0100
_PROCESS_TERMINATE = 0x0001


class _IoCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_ulonglong) for name in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_longlong),
        ("PerJobUserTimeLimit", ctypes.c_longlong),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BasicLimits),
        ("IoInfo", _IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class _BasicAccounting(ctypes.Structure):
    _fields_ = [
        ("TotalUserTime", ctypes.c_longlong),
        ("TotalKernelTime", ctypes.c_longlong),
        ("ThisPeriodTotalUserTime", ctypes.c_longlong),
        ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
        ("TotalPageFaultCount", wintypes.DWORD),
        ("TotalProcesses", wintypes.DWORD),
        ("ActiveProcesses", wintypes.DWORD),
        ("TotalTerminatedProcesses", wintypes.DWORD),
    ]


def _kernel32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k.SetInformationJobObject.restype = wintypes.BOOL
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.QueryInformationJobObject.restype = wintypes.BOOL
    k.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                            ctypes.c_void_p]
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.AssignProcessToJobObject.restype = wintypes.BOOL
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k.TerminateJobObject.restype = wintypes.BOOL
    k.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k.CloseHandle.restype = wintypes.BOOL
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    return k


def _check(ok: int, what: str) -> None:
    if not ok:
        raise OSError(ctypes.get_last_error(), f"{what} failed")  # type: ignore[attr-defined]


class Job:
    """A Job Object with memory and CPU-time limits. Use as a context manager: leaving it kills the job."""

    def __init__(self, *, memory_bytes: int, cpu_seconds: int) -> None:
        self._k = _kernel32()
        self.memory_bytes = memory_bytes
        self.cpu_seconds = cpu_seconds
        handle = self._k.CreateJobObjectW(None, None)
        _check(handle, "CreateJobObjectW")
        self._handle = handle
        info = _ExtendedLimits()
        info.BasicLimitInformation.LimitFlags = (JOB_OBJECT_LIMIT_PROCESS_MEMORY | JOB_OBJECT_LIMIT_JOB_TIME
                                                 | JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION
                                                 | JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE)
        info.BasicLimitInformation.PerJobUserTimeLimit = cpu_seconds * 10_000_000  # 100-ns units
        info.ProcessMemoryLimit = memory_bytes
        try:
            _check(self._k.SetInformationJobObject(handle, _JobObjectExtendedLimitInformation, ctypes.byref(info),
                                                   ctypes.sizeof(info)), "SetInformationJobObject")
        except OSError:
            self.close()
            raise

    def assign(self, pid: int) -> None:
        proc = self._k.OpenProcess(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, pid)
        _check(proc, "OpenProcess")
        try:
            _check(self._k.AssignProcessToJobObject(self._handle, proc), "AssignProcessToJobObject")
        finally:
            self._k.CloseHandle(proc)

    def peak_process_memory(self) -> int:
        info = _ExtendedLimits()
        _check(self._k.QueryInformationJobObject(self._handle, _JobObjectExtendedLimitInformation,
                                                 ctypes.byref(info), ctypes.sizeof(info), None),
               "QueryInformationJobObject")
        return int(info.PeakProcessMemoryUsed)

    def user_cpu_seconds(self) -> float:
        info = _BasicAccounting()
        _check(self._k.QueryInformationJobObject(self._handle, _JobObjectBasicAccountingInformation,
                                                 ctypes.byref(info), ctypes.sizeof(info), None),
               "QueryInformationJobObject")
        return info.TotalUserTime / 10_000_000

    def hit_limit(self) -> bool:
        """True if the job reached its memory or CPU limit (used to classify an abnormal exit)."""
        try:
            return (self.peak_process_memory() >= self.memory_bytes * 0.9
                    or self.user_cpu_seconds() >= self.cpu_seconds)
        except OSError:
            return False

    def kill(self) -> None:
        if self._handle:
            self._k.TerminateJobObject(self._handle, 1)

    def close(self) -> None:
        if self._handle:
            self._k.TerminateJobObject(self._handle, 1)
            self._k.CloseHandle(self._handle)
            self._handle = None

    def __enter__(self) -> Job:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
