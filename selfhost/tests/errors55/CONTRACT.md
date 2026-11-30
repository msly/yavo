# Windows standard-error counterparts, batch 55

This supplement preserves the 48 frozen errors51 scenarios. Its four Windows-only
scenarios cover the two POSIX-only mechanisms using actual Win32 representations;
all stage0, stage1 and stage2 products execute them in Debug and Release with
allocation exit checking. Exact exit status, raw stdout/stderr, input directory
contents, source identities and native fixture preconditions enter the receipt.

| ID | Native input | Required result |
| --- | --- | --- |
| env_unicode | `GetEnvironmentVariableW` returns UTF-16 for `é汉🙂` | Owned UTF-8 String; `env:é汉🙂\n` |
| env_invalid_utf16_high | UTF-16 code units `0061 D800` | `OsError.Io(1113)`; `os:io:1113\n` |
| env_invalid_utf16_low | UTF-16 code units `0061 DC00` | `OsError.Io(1113)`; `os:io:1113\n` |
| stdin_write_pipe_error | Valid connected anonymous-pipe **write** handle inherited as stdin | `IoError.Io(5)`; `io:io:5\n` |

Every scenario exits 0, emits no stderr and leaves its empty input directory empty.
The allocation exit interceptor must also succeed. Python passes the environment
through CreateProcessW, retaining unpaired UTF-16 units with surrogatepass; a
separate child reads them with GetEnvironmentVariableW and records their exact
UTF-16 bytes. An independent WideCharToMultiByte call verifies valid UTF-8 bytes or
ERROR_NO_UNICODE_TRANSLATION before the Yavo products run. Win32 conversion errors
are I/O codes: POSIX `OsError.Utf8(offset)` is not substituted for this contract.

The pipe reader remains open until the child exits. Both parent and child controls
call ReadFile on the write handle and require ERROR_ACCESS_DENIED (5); a closed pipe
that merely returns EOF cannot satisfy the fixture. No runtime fault injection or
mock implementation supplies either native result. Non-Windows runs record this
supplement as not applicable and continue executing all 48 POSIX scenarios.

Primary API contracts:

- [WideCharToMultiByte](https://learn.microsoft.com/en-us/windows/win32/api/stringapiset/nf-stringapiset-widechartomultibyte): CP_UTF8 with WC_ERR_INVALID_CHARS rejects invalid UTF-16 using ERROR_NO_UNICODE_TRANSLATION.
- [CreatePipe](https://learn.microsoft.com/en-us/windows/win32/api/namedpipeapi/nf-namedpipeapi-createpipe): separate read and write handles.
- [ReadFile](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-readfile): the supplied handle requires read access; actual fixture preconditions verify error code 5 on Windows.
- [PROCESS_MEMORY_COUNTERS](https://learn.microsoft.com/en-us/windows/win32/api/psapi/ns-psapi-process_memory_counters): PeakWorkingSetSize is measured in bytes.

Windows memory observations use GetProcessMemoryInfo on the exact Popen process
handle retained after wait. They report the kernel's single-process peak working
set, not the Python parent, a process-tree sum, or a timed sample. Native controls
require a real peak for short-lived children and a larger peak after a touched
64 MiB allocation; a live 128 MiB parent allocation must not inflate the small child.
