# Native test runner: independent POSIX checks

From any directory, with a built compiler and the pinned Zig installed under
the usual `YAVO_HOME`:

```sh
python3 -B experiments/yv-d10-test/verification/check.py /absolute/path/to/yavo
python3 -B experiments/yv-d10-test/verification/check.py /absolute/path/to/yavo --timing 5
```

The first invocation creates its own projects and sibling fixtures; it never
runs tests from the caller's directory. Direct argv only. It checks selection
and malformed options before any execution, duplicate aliases, links and
nonregular entries, import confinement (including a valid chain replaced by
a link), deterministic ordering, diagnostics, output limits and a timeout
followed by other tests. Project contents and the private temporary directory
are checked after every call. Test programs are trusted; path policy applies
to the runner's source loading, not what a program can do after launch.

The second invocation is separate to keep timing off busy machines. It measures
one passing program in a clean project with `yavo test --json`, no Yavo cache,
one discarded warm-up and N fresh processes. Wall times include discovery,
build, execution, reporting and cleanup; case times are the runner's child
durations, not pure test execution. Zig caches can warm. Use absolute
`ZIG_GLOBAL_CACHE_DIR` and `ZIG_LOCAL_CACHE_DIR` for dedicated caches or leave
them unset to use disposable ones. Choose a TMPDIR with more than 3 GiB free.
Python is used for independent verification only.
