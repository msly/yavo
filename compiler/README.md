# Runtime, toolchain and preserved compiler fixtures

The production compiler is written in Yavo under [`selfhost/`](../selfhost/README.md). Build it from the committed C seed:

```sh
python3 tools/seed/seed.py install-zig
python3 tools/seed/seed.py build --require-current --with-apps --output build/seed
build/seed/yavo build examples/csv-check/main.yv --release -o csv-check
```

Run these commands from the repository root. Windows uses `python` and `.exe` suffixes. No Cargo project remains in this directory.

| Path | Retained purpose |
| --- | --- |
| `runtime/yavo_rt.h` | Production C17 runtime, embedded into generated C by the Yavo compiler |
| `toolchain.lock` | Fixed Zig versions and downloadable archive hashes |
| `tests/` | Unmodified Yavo/C fixture inputs, conformance baselines and documented superseded expectations |
| `validation/` | Historical and current delivery indexes with source, CI and archive identities |
| `target/` | Ignored local build and validation output; never a source dependency |

The 18 Rust compiler modules, 23 Rust integration harness files, Cargo manifest/lock and two Rust-dependent drivers were archived byte-for-byte before removal. [`tools/ci/rust-archive.json`](../tools/ci/rust-archive.json) binds all 45 files to `82ed3252026e240abb584697727308b5bb95c954`. The annotated tag [`archive/rust-stage0-final`](https://github.com/msly/yavo/tree/archive/rust-stage0-final) and immutable Git commit retain the original source tree. The [manual historical workflow](../.github/workflows/rust-reference.yml) rebuilds that revision in a separate checkout; automatic production CI does not run Rust.

[Retirement contracts and current qualification](../docs/rust-retirement104.md) list the replacement gates and explicit historical dispositions. [The complete former Rust implementation guide](https://github.com/msly/yavo/blob/82ed3252026e240abb584697727308b5bb95c954/compiler/README.md) remains available at its original revision; its Cargo commands apply to that historical checkout.
