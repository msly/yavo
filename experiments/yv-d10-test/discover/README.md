# Flat selector probe

Run on Linux with an existing self-hosted compiler, including the unmodified
D9 compiler. The Python test harness builds a small ordinary Yavo selector
caller in a fresh temporary directory. None of the selected fixtures are
compiled or executed. Python and cc are **not** test command dependencies.

```sh
python3 experiments/yv-d10-test/discover/check.py "$YAVO"
ASAN_OPTIONS=detect_leaks=0 python3 experiments/yv-d10-test/discover/check.py "$YAVO" --sanitize
```

The second form runs ASan/UBSan without LeakSanitizer on hosts where process
tracing prevents it. Both builds include YV_ALLOC_CHECK. The runtime checks
live blocks on normal exit; os.exit(2) is not a normal exit.

The v1 selector takes only current-directory basenames, stripping one optional
`./` for explicit selection. No recursion, glob expansion or shell. Auto mode
selects exactly the names ending in `_test.yv`; explicit mode accepts a nonempty
stem and `.yv`. Slash, backslash, colon and ASCII controls are not allowed in a
basename. Both modes return UTF-8 byte order. Duplicate normalized spellings,
empty discovery, enumeration errors, missing files and nonregular selections
(including links, directories and FIFOs) fail the entire selection. No claim of
filesystem identity deduplication, sandboxing test code or protection from a
concurrent writer changing the directory.
