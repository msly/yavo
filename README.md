# Yavo — Agent-first systems language

Yavo is a native systems-language prototype whose primary users are coding agents. Its design goal combines Go's simple, consistent engineering experience, Rust's ownership and resource safety, and Zig's cost control and cross-platform development. The current implementation has ownership and deterministic destruction without a tracing GC, a compiler written in Yavo, a C17 backend, and a pinned Zig toolchain; these foundations do not establish that the full design goal has been met.

The [design goals and evolution principles](docs/design-goals.md) define the current direction and acceptance criteria. Token savings are not a language goal. Command-line tools are an initial validation vehicle; the intended scope also includes native applications, services and embeddable libraries. The next priority is composability across ownership, generics, modules, errors and resource lifetimes, with real programs and measured costs guiding further development.

The [daily-development roadmap](docs/daily-development-roadmap.md) records the current usable surface, reproduced project-workflow gaps and the next application-driven acceptance criteria.

## D1–D52 development milestone

The [milestone guide](docs/m1-milestone.md) describes the source candidate,
migration examples and the boundaries of the new APIs. The [Unreleased changelog](CHANGELOG.md),
[performance evidence](docs/m1-performance.md) and [experiment index](experiments/INDEX.md)
separate what is in this source line from historical and rejected candidates.
This source milestone is not a release and does not widen the 0.6.x compatibility scope.

## Native packages

[Yavo v0.7.0-rc.3](https://github.com/msly/yavo/releases/tag/v0.7.0-rc.3) is a **prerelease**.
On Linux x64 or Apple Silicon macOS with `curl` and `jq`, run the one-line bootstrap (no sudo):

```sh
# Default channel: latest published stable release.
bash -o pipefail -c 'curl -qfsSL --proto "=https" --proto-redir "=https" https://raw.githubusercontent.com/msly/yavo/main/get-yavo.sh | sh'
# While only release candidates are published, opt into prereleases explicitly.
bash -o pipefail -c 'curl -qfsSL --proto "=https" --proto-redir "=https" https://raw.githubusercontent.com/msly/yavo/main/get-yavo.sh | sh -s -- --prerelease'
```

The [bootstrap script](get-yavo.sh) queries GitHub each time, verifies the
release and archive checksums, and upgrades a recognized installation at its
existing prefix (`~/.yavo` by default). The previous compiler and toolchain are
retained for explicit rollback. Re-running the same version does not download the
package again. Unknown or modified installations are not overwritten. The default
channel never silently installs a prerelease; a newer installed version is not
silently downgraded. No shell profiles are edited.
For Windows x64, manual installation, channel selection or rollback, see
[installation and checksums](docs/native-release.md). Use native release assets,
not GitHub's source archive. The bundled installer prepares the pinned Zig for
`build` and `run`; no Python, Git or Rust is required. See the [0.7 compatibility guide](docs/v0.7.0-compatibility.md);
the [RC1](docs/v0.7.0-rc.1-notes.md) and [RC2](docs/v0.7.0-rc.2-notes.md) preparation notes are historical.

## Build and use

Python 3.11+, Git and the locked Zig are sufficient. Rust is not a build or production-validation dependency.

```sh
python3 tools/seed/seed.py install-zig
python3 tools/seed/seed.py build --require-current --with-apps --output build/seed
build/seed/yavo run selfhost/examples/gcd.yv
build/seed/yavo build examples/csv-check/main.yv --release -o csv-check
```

On Windows, use `python` and the `.exe` executable suffix. The seed builder independently rebuilds the same compiler sources and requires matching C and native binaries. The committed seed is regenerated when compiler/runtime inputs change; it is not a fallback for unsupported source programs.

Start writing programs with the [compact guide](docs/agent-start.md) and [API index](docs/agent-api-index.md). The [selfhost reference](selfhost/README.md) describes implemented language and command contracts. Semantics remain defined by [the specification](docs/semantics.md) and [dated decisions](docs/decisions.md).

## Production validation and historical Rust

Phase B batch 45 (`retire104`) removes the frozen Rust compiler and Cargo integration harness from the main source tree. The complete old bytes remain reachable at [`archive/rust-stage0-final`](https://github.com/msly/yavo/tree/archive/rust-stage0-final), pinned to `82ed3252026e240abb584697727308b5bb95c954`; [the manifest](tools/ci/rust-archive.json) records every retired file and the deterministic archive identity.

```sh
# Daily selected semantics, fixed point and source identities.
python3 selfhost/bootstrap.py --tier core
# Complete frozen semantic suite, seven applications and independent receipt replay.
python3 selfhost/bootstrap.py --tier full
```

The public Full command builds from the committed C seed. The [Source-free Full CI](.github/workflows/ci.yml) also executes independent native CLI, target, filesystem, process, allocation and sanitizer gates, packages raw evidence, replays the archives and attests the complete environment. Each platform separately runs Native Core on the same commit. Full CI runs at milestones and the established five-batch cadence.

Live Rust differential testing is available only through [the manual historical workflow](.github/workflows/rust-reference.yml). It checks out the immutable historical compiler into a separate directory and verifies its archived file hashes. A local live comparison requires **both** `--live-reference` and `--stage0 PATH`; production Full accepts neither an implicit Rust compiler nor an unqualified seed compiler.

Linux x86-64, macOS arm64 and Windows x86-64 passed [Native Core and Source-free Full](https://github.com/msly/yavo/actions/runs/48954863314) on `f396270`. The [delivery index](compiler/validation/retire104-delivery-2026-12-12.json) records all 10 jobs and the review of 40 CI archives. [Contract coverage and earlier failures](docs/rust-retirement104.md) document which historical checks were migrated and which require the manual workflow. Rust benchmark comparators and historical experiment programs remain available as reference material.

## Implemented surface

| Area | Current entry |
| --- | --- |
| Compiler and diagnostics | `check`, `build`, `run`, `emit-c`, JSON diagnostics and immutable source identities |
| Language | Ownership, borrowing, deterministic `Drop`, Optional/Result, generics, interfaces, closures, source modules and scoped OS threads |
| Containers | String, Vec, Map, Set, Heap, Deque, Arena with typed generational IDs |
| Local testing and formatting | [`yavo test`](docs/native-test.md) runs explicit project tests; [`yavo fmt`](docs/native-fmt.md) formats to stdout or checks files, without modifying them. |
| Agent tools | `fix`, `allocations`, and evidence-bound `verify` in the native compiler. See the [v0.6.x compatibility scope](docs/v0.6.0-compatibility.md). |
| Native targets | Linux musl, Windows GNU and macOS; x86-64 and arm64 cross-builds, with separate native-platform execution |
| Practical applications | [test-summary](examples/test-summary/README.md), [csv-check](examples/csv-check/README.md), [dep-index](examples/dep-index/README.md), plus four frozen selfhost examples |
| Local cache | Explicit opt-in private cache; same-output hits preserve binary identity and skip the backend |

`verify` still reports `not_verified` when required audit evidence is unavailable. The private cache is disabled by default; it does not provide PCH, cross-machine sharing, deleted-artifact restoration or concurrent publication to one output. Multi-file `fix` is explicitly unsupported. Module symbolic-link aliases are rejected before snapshotting.

## Repository

| Path | Purpose |
| --- | --- |
| `selfhost/` | Yavo compiler, C seed, bootstrap and frozen semantic fixtures |
| `compiler/` | C runtime, locked toolchain, original `.yv` fixtures and validation indexes |
| `tools/ci/` | Rust-free acceptance producers, raw-receipt readers, archives and negative controls |
| `tools/sanitizers/` | Independent GCC ASan/UBSan execution and preserved original P0 protocol data |
| `yavo-tests/` | Unchanged 129-case specification package |
| `docs/` | Language contracts, decisions, migration and validation scope |
| `experiments/`, `benchmarks/` | Historical task sets, cost records and performance comparisons |

[Handoff](HANDOFF.md) · [Validation tiers](docs/validation-tiers.md) · [Self-hosting roadmap](docs/self-hosting.md) · [Original pre-retirement README](https://github.com/msly/yavo/blob/82ed3252026e240abb584697727308b5bb95c954/README.md)
