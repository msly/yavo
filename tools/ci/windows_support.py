"""Small Win32 fixtures and exact-child memory queries; never emulated off Windows."""
from __future__ import annotations

from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import json
import os
import sys


class ProcessJob:
    """Contain a suspended Popen child before any of its user code can execute.

    The job permits no breakaway and owns a retained kernel handle, so termination
    does not depend on a parent PID still being alive. Nested jobs need Windows 8+
    (all supported Windows runners). Attachment/resume errors fail closed.
    """
    CREATE_SUSPENDED = 0x00000004

    def __init__(self):
        self.kernel = kernel32()
        self.handle = None
        self.attached = False
        self.resumed = False
        self.terminated = False
        self.close = self.kernel.CloseHandle
        self.close.argtypes = [wintypes.HANDLE]
        self.close.restype = wintypes.BOOL
        create = self.kernel.CreateJobObjectW
        create.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
        create.restype = wintypes.HANDLE
        self.handle = create(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())

        class BasicLimits(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64),
                        ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD),
                        ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t),
                        ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t),
                        ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class IoCounters(ctypes.Structure):
            _fields_ = [(name, ctypes.c_uint64) for name in (
                "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

        class ExtendedLimits(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", BasicLimits), ("IoInfo", IoCounters)] + [
                (name, ctypes.c_size_t) for name in (
                    "ProcessMemoryLimit", "JobMemoryLimit", "PeakProcessMemoryUsed", "PeakJobMemoryUsed")]

        limits = ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = 0x00002000  # KILL_ON_JOB_CLOSE; no BREAKAWAY flags.
        set_info = self.kernel.SetInformationJobObject
        set_info.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
        set_info.restype = wintypes.BOOL
        if not set_info(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            error = ctypes.WinError(ctypes.get_last_error())
            self.__exit__(None, None, None)
            raise error

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.handle is not None:
            self.close(self.handle)  # Kill-on-close also covers exceptions after successful attachment.
            self.handle = None

    def attach_and_resume(self, process):
        assign = self.kernel.AssignProcessToJobObject
        assign.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        assign.restype = wintypes.BOOL
        if not assign(self.handle, wintypes.HANDLE(int(process._handle))):
            raise ctypes.WinError(ctypes.get_last_error())
        self.attached = True
        # CPython closes CreateProcess's primary-thread handle. The process was
        # created suspended, so its sole thread cannot run or create descendants
        # while we recover a documented THREAD_SUSPEND_RESUME handle.
        class ThreadEntry(ctypes.Structure):
            _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                        ("th32ThreadID", wintypes.DWORD), ("th32OwnerProcessID", wintypes.DWORD),
                        ("tpBasePri", wintypes.LONG), ("tpDeltaPri", wintypes.LONG),
                        ("dwFlags", wintypes.DWORD)]
        snapshot = self.kernel.CreateToolhelp32Snapshot
        snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        snapshot.restype = wintypes.HANDLE
        handle = snapshot(0x00000004, 0)  # TH32CS_SNAPTHREAD
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            first, following = self.kernel.Thread32First, self.kernel.Thread32Next
            for operation in (first, following):
                operation.argtypes = [wintypes.HANDLE, ctypes.POINTER(ThreadEntry)]
                operation.restype = wintypes.BOOL
            item = ThreadEntry()
            item.dwSize = ctypes.sizeof(item)
            found = []
            success = first(handle, ctypes.byref(item))
            while success:
                if item.th32OwnerProcessID == process.pid:
                    found.append(item.th32ThreadID)
                item.dwSize = ctypes.sizeof(item)
                success = following(handle, ctypes.byref(item))
            if ctypes.get_last_error() != 18:  # ERROR_NO_MORE_FILES
                raise ctypes.WinError(ctypes.get_last_error())
            if len(found) != 1:
                raise RuntimeError("suspended child did not have exactly one primary thread: " + repr(found))
            open_thread = self.kernel.OpenThread
            open_thread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            open_thread.restype = wintypes.HANDLE
            thread = open_thread(0x0002, False, found[0])
            if not thread:
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                resume = self.kernel.ResumeThread
                resume.argtypes = [wintypes.HANDLE]
                resume.restype = wintypes.DWORD
                previous = resume(thread)
                if previous == 0xFFFFFFFF:
                    raise ctypes.WinError(ctypes.get_last_error())
                if previous != 1:
                    raise RuntimeError("unexpected primary-thread suspend count: " + str(previous))
                self.resumed = True
            finally:
                self.close(thread)
        finally:
            self.close(handle)

    def accounting(self):
        class BasicAccounting(ctypes.Structure):
            _fields_ = [(name, ctypes.c_int64) for name in (
                "TotalUserTime", "TotalKernelTime", "ThisPeriodTotalUserTime", "ThisPeriodTotalKernelTime")] + [
                (name, wintypes.DWORD) for name in (
                    "TotalPageFaultCount", "TotalProcesses", "ActiveProcesses", "TotalTerminatedProcesses")]
        query = self.kernel.QueryInformationJobObject
        query.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID]
        query.restype = wintypes.BOOL
        info = BasicAccounting()
        if not query(self.handle, 1, ctypes.byref(info), ctypes.sizeof(info), None):
            raise ctypes.WinError(ctypes.get_last_error())
        return {"total_processes": info.TotalProcesses, "active_processes": info.ActiveProcesses,
                "terminated_processes": info.TotalTerminatedProcesses}

    def terminate(self):
        terminate = self.kernel.TerminateJobObject
        terminate.argtypes = [wintypes.HANDLE, wintypes.UINT]
        terminate.restype = wintypes.BOOL
        if not terminate(self.handle, 124):
            raise ctypes.WinError(ctypes.get_last_error())
        self.terminated = True

ERROR_ACCESS_DENIED = 5
ERROR_NO_UNICODE_TRANSLATION = 1113


def kernel32():
    if sys.platform != "win32":
        raise RuntimeError("Win32 fixtures require an actual Windows host")
    return ctypes.WinDLL("kernel32", use_last_error=True)


def peak_working_set(process):
    """Query the retained CreateProcess handle after wait, including very short children."""
    kernel32()  # Refuse a platform mock before loading Psapi.

    class ProcessMemoryCounters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in (
                "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                "PagefileUsage", "PeakPagefileUsage")]

    query = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
    query.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessMemoryCounters), wintypes.DWORD]
    query.restype = wintypes.BOOL
    counters = ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    # Popen owns this handle until destruction. Opening by PID after exit would race
    # PID reuse, and polling WorkingSetSize would miss short-lived process peaks.
    handle = wintypes.HANDLE(int(process._handle))
    if not query(handle, ctypes.byref(counters), counters.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    if counters.PeakWorkingSetSize <= 0:
        raise RuntimeError("GetProcessMemoryInfo returned no peak working set")
    return int(counters.PeakWorkingSetSize)


def read_attempt(handle):
    kernel = kernel32()
    read = kernel.ReadFile
    read.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
                     ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
    read.restype = wintypes.BOOL
    buffer = ctypes.create_string_buffer(1)
    got = wintypes.DWORD()
    ctypes.set_last_error(0)
    success = bool(read(handle, buffer, 1, ctypes.byref(got), None))
    error = 0 if success else ctypes.get_last_error()
    return {"success": success, "bytes_read": got.value, "error": error}


@contextmanager
def unreadable_stdin_pipe():
    """A valid, connected pipe write handle cannot be read; EOF is not an error fixture."""
    kernel = kernel32()
    import msvcrt
    read_fd, write_fd = os.pipe()
    try:
        handle = wintypes.HANDLE(msvcrt.get_osfhandle(write_fd))
        file_type = kernel.GetFileType
        file_type.argtypes = [wintypes.HANDLE]
        file_type.restype = wintypes.DWORD
        observed = read_attempt(handle)
        if file_type(handle) != 3 or observed != {
                "success": False, "bytes_read": 0, "error": ERROR_ACCESS_DENIED}:
            raise RuntimeError("write-only pipe is not the required ReadFile error fixture: " + repr(observed))
        yield write_fd, {"kind": "win32-pipe-write-end", "api": "ReadFile",
                         "reader_kept_open": True, "expected_error": ERROR_ACCESS_DENIED,
                         "native_precondition": observed}
    finally:
        os.close(write_fd)
        os.close(read_fd)


def environment_utf16(name):
    kernel = kernel32()
    get = kernel.GetEnvironmentVariableW
    get.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    get.restype = wintypes.DWORD
    capacity = get(name, None, 0)
    if not capacity:
        raise ctypes.WinError(ctypes.get_last_error())
    value = ctypes.create_unicode_buffer(capacity)
    length = get(name, value, capacity)
    if not length or length >= capacity:
        raise RuntimeError("environment value was absent or changed while reading")
    return ctypes.string_at(value, length * 2)


def strict_utf8(raw):
    """Independent native oracle for the runtime's CP_UTF8 + WC_ERR_INVALID_CHARS contract."""
    kernel = kernel32()
    if not raw or len(raw) % 2:
        raise ValueError("fixture needs nonempty, complete UTF-16 code units")
    units = (ctypes.c_uint16 * (len(raw) // 2)).from_buffer_copy(raw)
    convert = kernel.WideCharToMultiByte
    convert.argtypes = [wintypes.UINT, wintypes.DWORD, wintypes.LPVOID, ctypes.c_int,
                        wintypes.LPVOID, ctypes.c_int, wintypes.LPVOID, wintypes.LPVOID]
    convert.restype = ctypes.c_int
    ctypes.set_last_error(0)
    size = convert(65001, 0x80, units, len(units), None, 0, None, None)
    if not size:
        return {"utf8_hex": None, "error": ctypes.get_last_error()}
    output = ctypes.create_string_buffer(size)
    written = convert(65001, 0x80, units, len(units), output, size, None, None)
    if written != size:
        raise RuntimeError("WideCharToMultiByte size changed")
    return {"utf8_hex": output.raw.hex(), "error": 0}


def main():
    # Child-side controls verify the actual inherited handle / Unicode environment.
    if len(sys.argv) == 3 and sys.argv[1] == "--environment-probe":
        raw = environment_utf16(sys.argv[2])
        result = {"utf16le_hex": raw.hex(), **strict_utf8(raw)}
    elif sys.argv[1:] == ["--stdin-probe"]:
        get = kernel32().GetStdHandle
        get.argtypes = [wintypes.DWORD]
        get.restype = wintypes.HANDLE
        result = read_attempt(get(wintypes.DWORD(-10)))
    else:
        raise ValueError("expected --environment-probe NAME or --stdin-probe")
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
