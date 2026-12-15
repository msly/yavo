# Standard library experiment candidate

This experimental candidate combines only the following three independent
qualifications; it is not a release branch or a request to alter any tag.

| Module | Independent commit | Three-platform gate |
| --- | --- | --- |
| time | dd697fc26753e0ff4b9651e55ec2da655f60e3a6 | [49468874603](https://github.com/msly/yavo/actions/runs/49468874603) |
| math | 3a6cb83a6a77785f025e7d4c1614e61f20e621cc | [49469783167](https://github.com/msly/yavo/actions/runs/49469783167) |
| random | 34ecddf3e8b70299aaf7f0cbb499dc2c896757fa | [49469705987](https://github.com/msly/yavo/actions/runs/49469705987) |

The module source and individual qualification fixtures are unchanged from
those exact commits. The shared standard-module registration and generated
bootstrap seed are combined in this candidate. The existing math builtins
remain available, including in files that also use the new gcd.

`stdlib-candidate01/check.py` adds a clean consumer that imports and
composes all three modules together: deterministic state -> signed Unix
milliseconds -> fractional component and gcd. It also exercises existing
floating-point math functions, invalid inputs, and project-module shadow
controls. The other std gates and frozen regression corpus still run.

```sh
python3 -B tools/seed/embed_std.py --check
python3 -B tools/seed/seed.py build --require-current --output build/seed
python3 -B experiments/abstractions-2026-12-14/stdlib-candidate01/check.py build/seed/yavo
# Linux: also verify instrumented generated C.
python3 -B experiments/abstractions-2026-12-14/stdlib-candidate01/check.py build/seed/yavo --sanitize-cc gcc
```

On Windows use `python` and `build/seed/yavo.exe`.
