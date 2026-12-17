# D8: where Result handling actually repeats

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

Scope: changed `examples/*.yv` and `std/*.yv` from pre-D1 `985e28dc` to D7
`258ca3f`, including nested paths. D6 reworked two existing programs, not
two new workloads. Locations below are **baseline** lines. These are static
sites, not run-time frequencies. No new propagation operator is indicated.

| Application | try | catch | Why the handler cannot just be replaced with try |
| --- | ---: | ---: | --- |
| log-stats | 0 | 1 | main:47 read error → stderr, status 1 |
| ndjson-to-csv | 0 | 7 | main:7,18 map structured errors to a line-relative byte offset (the second adds the token start); 30,38,52,65 report write/read failures; 44 skip or abort with line + byte |
| yv-search | 0 | 6 | matcher:7,9 report a closed sender/write via false, 35 distinguish UTF-8 and read failures; workers:18 stop sending, 73 account for write failure in order, 83 return a failed job |
| process-batch | 4 | 4 | main:17,34 fall back to partial env or hex data; 82,88 report an invalid window or a write failure, status 2 |
| loopback-json | 6 | 5 | main:28 close the listener after the scope joins, preserve the exchange error over any close error; 37 write failure; 45,54,65 HTTP or JSON detail, including byte offsets |
| **Total** | **10** | **23** | Three handlers re-emit an error: two translations and one cleanup, zero bare rethrows. |

The most repeated **CLI** action is reporting write failure (five sites:
three D2, one D4, one D5). Four return 1; D4 returns 2. Two more report a
read failure and return 1. A local formatting helper returning the original
status is enough when several sites agree. Moving the print to a later
caller, exiting from the helper, or borrowing `args.writeHelp` (status 2)
would not preserve the same contracts. The counts exclude tail forwarding
(D4's last write, D5's two responses), D5's explicit discard of the
secondary close failure and Optional `??`.

Separately, eight touched **library** files contain 33 try and 20 catch.
The largest identical group is TCP → HttpError in `std/http.yv`
(55,60,65,76,81,143,196): seven calls to the same `transport` mapping.
Lines 144,172,197 close an owned socket before rethrow; these are not bare
propagation either. The local and standard-library evidence point to a
**diagnostic** gap: mismatched error types look like success-value mistakes,
although the correct conversion depends on the caller's context.

## Existing contract and actual checks

- `docs/v0.6.0-compatibility.md` §结果 and `docs/cheatsheet.md` lines 196–198:
  try requires the same error type. Use a terminating catch block for
  cleanup. A catch arrow can provide a fallback; the existing compiler also
  accepts a return expression there. No implicit conversion is required.
- `docs/semantics.md` V10–V12: normal early returns perform cleanup;
  `os.exit` does not unwind. Preserve the binder: `catch _` drops an owned
  error **before** the handler; `catch _e` retains it until handler exit.
  Never turn a read-only borrowed Result into an implicit move or clone.
- On the D7 compiler (Linux SHA256
  `f1779a830b65c3236007efb300df2d9c5f5d3d981027e04dc6dd38ef1bc15fdb`),
  both original sources and both explicit arrow variants pass check. Replacing
  the mappings with try gives E0001 at the try token: D2 7:17
  `expected int, found JsonStringError`, D5 55:18
  `expected HttpError, found tcp.Error`. Neither suggests a mapping on D7.
  Omitting the entire handler is different: the D2 error first surfaces at
  the later `for` (9:5); a dropped HTTP send fails at 180:5. Do not suggest
  try indiscriminately or guess a projection from the type names.

Reproduce in a checkout containing both Git commits, with an already built
compiler. This reads immutable sources via Git even after a CLI migration:

```sh
python3 experiments/yv-d8-errors/survey/audit.py /absolute/path/to/yavo
```

The script checks four accepts and four rejects, preserving primary messages
and locations while allowing diagnostic notes to improve. It only runs
`check --json`, not networking, code generation benchmarks or runtime tests.
