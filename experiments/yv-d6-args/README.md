# D6: ordinary Yavo option helpers

`use std/args` reads the same `[]str` returned by `os.args()`; no new
syntax, builtins, parser state, copied token list, or conversion rules.
The caller decides flags, aliases, defaults, positional grammar and whether
`--` is required. In particular, the presence of an option does not imply
that its name is valid.

- `args.isHelp(argv)`: exactly one argument, `-h` or `--help`.
- `args.hasOption(argv, i)`: in-bounds, starts with a dash, not `--`.
  A lone dash remains a candidate; apps may reject it. Stop calling this
  when the positional portion begins.
- `args.afterOptions(argv, i)`: skip exactly one optional `--`, never
  a second one. Check for a mandatory separator separately.
- `args.takeInt(argv, &i, &slot, lo, hi)`: use after matching the option
  at `i`. Initialize the slot below the minimum. The first occurrence
  accepts a nonempty ASCII decimal, including leading zeroes, in the
  inclusive nonnegative range. Success stores the value and advances
  by two. Errors, including duplicates through an alias, leave both
  variables unchanged. Apply defaults **after** option parsing.
- `args.badUsage(usage)`: trimmed usage plus newline to stderr, status 2.
  `args.writeHelp(text)`: exact text to stdout, status 0, or
  `error: write` to stderr and status 2 on write failure.

See [yv-search](../../examples/yv-search/main.yv) for optional `--` and
[process-batch](../../examples/process-batch/main.yv) for mandatory `--`.
A previous compiler without the embedded source table entry will reject
the import. Use the D6 compiler, not a project-local module alias.

## Focused Linux regression

From the project root, with `YAVO` pointing at the D6 compiler:

```sh
set -eu
t=experiments/yv-d6-args
d=$(mktemp -d)
"$YAVO" emit-c "$t/probe.yv" -o "$d/probe.c"
for opts in '-O0' '-O2' '-O1 -g -fno-omit-frame-pointer -no-pie -fsanitize=address,undefined -fno-sanitize-recover=all'; do
  gcc -Icompiler/runtime -fno-strict-aliasing -DYV_ALLOC_CHECK -pthread $opts "$d/probe.c" -o "$d/probe" -lm
  ASAN_OPTIONS=detect_leaks=0 python3 -B "$t/check.py" "$YAVO" "$d/probe"
done
```

The probe checks slot/index preservation on failure, invalid indices and
bounds, signs, Unicode digits, overflow, duplicate options and separator
handling. It tests the generic numeric primitive, **not** a CLI flag
allowlist. On Linux with `/dev/full`, expect 38 process checks per mode
and four compile rejections (missing reference, aliased mutable arguments,
type and arity). The write-failure fixture is skipped without `/dev/full`.
