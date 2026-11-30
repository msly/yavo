"""Small Win32 fixtures and exact-child memory queries; never emulated off Windows."""
from __future__ import annotations

from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import json
import os
import sys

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
