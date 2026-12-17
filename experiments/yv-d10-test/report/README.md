# Native test event contract

Read stdout from `yavo test --json` as UTF-8 JSON delimited by LF. The parent
writes one event per case in selection order, then a summary. An invalid
selection or invocation produces an error event instead. All events carry
`"schema":"yavo-test/v1"`. The clock is measured, not deterministic. Check the
exit status too: a failed write can leave an incomplete line and no summary.

- `case`: `path`, `status` (pass, compile_fail, run_fail, timeout, output_limit,
  runner_fail), `stage` (compile, run, runner), `code`, `signal`, `duration_ms`
  (includes compilation), `stdout`, `stderr`, `stdout_encoding`, `stderr_encoding`,
  `out_truncated`, `err_truncated`. For each stream, read `utf8` as decoded JSON
  text and `hex` as lowercase hex pairs. Hex preserves even a prefix ending
  mid-scalar. Truncation flags refer to the captured prefix, not the size of
  its JSON encoding. A zero code alone does not imply a pass.
- `summary`: `total`, `passed`, `failed` count the cases.
- `error`: `message` describes a command or selection error.

Reproduce the focused Linux probe from the integrated tree:

```sh
python3 experiments/yv-d10-test/report/check.py /path/to/yavo --sanitize
```

This offline fixture uses the actual reporter and executor's result type with
synthetic captures. It checks all byte values, a 65536-byte partial UTF-8
capture, valid diagnostic control bytes, escaped filenames, human and NDJSON
output and closed-pipe handling. It does not require Zig, compile the compiler
or execute any discovered files. Python and cc are only test tools.

On ptrace-hosted Linux systems where LeakSanitizer cannot start, prefix the
command with `ASAN_OPTIONS=detect_leaks=0:halt_on_error=1`. This tests ASan
and UBSan, not LSan. Both builds enable Yavo's independent live-block check
on normal exit (`-DYV_ALLOC_CHECK`).
