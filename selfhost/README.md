# Yavo-written compiler: self-hosted bootstrap subset

This directory implements the [self-hosting roadmap](../docs/self-hosting.md).
It contains a compiler written in Yavo: source is tokenized, parsed into an
AST, checked, and lowered to C17. The [Rust-free seed route](seed/README.md)
builds it from committed C and pinned Zig. The bootstrap validator also keeps
an explicit historical Rust stage0 only for manually requested live differential runs.
`--tier full` now runs complete frozen semantics and seven applications from the C
seed; formal Source-free Full CI adds the independent native, CLI and sanitizer gates. The C seed builds stage1; stage1
compiles the same files to stage2 C; stage2 compiles them again to stage3 C.
Stage2/stage3 C and binaries are byte-identical. No selfhost stage delegates an
input back to Rust.

**Phase B batch 45, retire104 (2026-12-10).** The production source tree no longer
contains the Rust compiler or Cargo harness. Core and Full use the committed C seed;
live Rust comparisons are manual-only and use the archived immutable checkout.
[Qualification and retirement map](../docs/rust-retirement104.md).

**Historical batch 32, core91 (2026-12-05).** Core introduced selected fixtures
and the original corpus using frozen expectations. [Local commands](#build-and-validate).

**Phase B batch 31, allocations90 (2026-12-05).** The checked expression types,
resolved calls and implicit cleanup sites feed a per-function allocation query.
[Allocation effects and source evidence](#allocations).

**Phase B batch 30, fix89 (2026-12-05).** Single-file repairs, candidate patches and
guarded source replacement run on the self-hosted frontend. [Fix contract](#fix).

**Phase B batch 29, verify88 (2026-12-05).** The first seed adds binary file I/O,
single-directory creation, atomic rename and executable identity. The second
seed uses those interfaces to implement [verification](#verify).

**Phase B batch 28, process87 (2026-12-05).** `bootstrap.py` builds stage1 with
the committed C seed instead of the Rust stage0, which now only judges fixtures.
The library adds `process.runWith`, the first interface stage0 does not have.
[Cases](tests/process87/CONTRACT.md).

**Phase B batch 27, cliinfo86 (2026-12-04).** `help`, `--version` and
`toolchain status` describe the compiler without a source file.
[Contract](#help-version-and-toolchain-status).

**Phase B batch 26, runtarget85 (2026-12-04).** Run accepts an explicit target
when its OS and CPU match the compiler host. [Run contract](#explicit-run-targets).

**Phase B batch 25, buildtarget84 (2026-12-04).** Build accepts six explicit
[targets](#explicit-build-targets) on the same installed Zig. The target selects
the binary format, architecture and default executable name.

**Phase B batch 24, buildemit83 (2026-12-04).** Native build accepts
`--emit-c OUTPUT` and retains the exported C if the backend fails. The
[build contract](#export-c-during-native-build) describes output conflicts.
The existing [check export](#export-c-during-check) works without a backend.

**Batch 53:** user enums with multiple Copy/owned payloads, recursive enum/Optional/Result
patterns and owned String/named Optionals share one matcher with standard errors.
Pattern matrices check exhaustiveness; temporary payloads move or drop before arm
execution. Returned views retain immutable-parameter sources. C string literals now
keep safe ASCII readable, reducing the embedded-runtime representation.
See [batch 53 scope and evidence](../docs/batch53-patterns.md).

bootstrap.py defaults to --tier core; --tier full-fixtures checks every semantic
case without Rust. The CI Source-free Full job adds the application, CLI and
sanitizer gates. Public --tier full runs the complete semantic and seven-application
bootstrap. Live Rust comparisons require --live-reference plus --stage0 PATH on a
separate reference VM and are never scheduled by push or pull_request. Full CI runs every fifth batch and on declared
ownership milestones/releases. [Validation tiers](../docs/validation-tiers.md).
subset-features/subset_sweep.py inspect complete module ASTs and typed IR,
retain unresolved restrictions, and rank feature-set candidates without claiming
future acceptance. [SH-3 exit checklist](../docs/sh3-roadmap.md).

**Status: SH-2 fixed point reached for the bootstrap subset (2026-11-23).**
The compiler sources were rewritten into a *bootstrap dialect*: a strict
subset of the stage0 language that the compiler itself implements (see
[decision 20–24](../docs/decisions.md)). Broader container/Optional compositions
and remaining Map/Set forms retain the boundaries below. Bounded Channel operations and dynamic
Send/Sync interface capabilities are implemented by channels79 and dyncaps80 below.
Batch 49 adds a native ordinary `build`/`run` entrypoint in Yavo, using the
already-installed locked backend and an embedded runtime header. Seven public
system interfaces cover environment values, host identity, temporary directories,
file removal/identity and synchronous argv-based processes. Read-only
`[]String` parameters carry process arguments and the complete source-path
inventory. The driver has no Yavo build cache and does not yet migrate cross
targets or toolchain installation. Batch 50 adds independent first-error JSON
checking with source snapshots, exact byte/scalar ranges and a pure Yavo SHA256
module. Driverjson81 extends the same frontend protocol to native build/run;
program output and the driver's final status retain their existing meanings.
Batch 51 adds four nominal standard error enums and prelude Utf8Error, full
Results from existing fallible calls, terminating named catches, error display
and an initial standard-error payload matcher, unified with general patterns in batch 53. These values remain Copy while owned
success payloads follow the existing movement and cleanup rules.
Batch 48 is driven by the independently authored five-module
[yavo-dep-index](../examples/dep-index/SPEC.md): `main`, `model`, `parser`,
`graph` and `report` were implemented with stage0 and frozen before extending
selfhost. Its unchanged natural data structures require `Vec[Vec[int]]`,
flat String tuples and their Optional form, `Heap[(String, int)]` with a pure
capture-free expression comparator, temporary Optional `while let`, and
read-only access to owned structs through slice parameters. The implementation
also supports sink transfer of existing supported types and read-only alias
chains from those slice parameters. `dep_application.py` adds the application
compatibility gate; `tools/ci/dep_check.py` checks independent native delivery.
Batch 47 adds owned `Set[String]` values, driven by the independently authored
four-module [csv-check](../examples/csv-check/README.md) application. Its
source passes stage0 before selfhost support is added. `csv_application.py`
adds a sixth application compatibility gate; `tools/ci/csv_check.py` separately
validates the project's native delivery requirements.
Batch 46 adds read-only `Map[String, int/bool/byte]` traversal and stable
`Vec[String].sort()`. The unchanged r5/yavo-b/T01 atomic-transfer ledger is
checked by `ledger_application.py` as a fifth bootstrap application gate.
Batch 45 adds stable, in-place `Vec[int].sort()` on writable local, field and
inout receivers. The unchanged r5/yavo-b/T11 window-median CLI is checked by
`median_application.py` as a fourth bootstrap application gate.
Batch 44 adds int/byte `min` and `max`, preserving bidirectional literal inference
and left-to-right value snapshots. The unchanged r4 T11 diff CLI is checked by
`diff_application.py` as a third bootstrap application gate.
Batch 43 adds flat Copy tuples, numeric projection, Optional tuples and integer
`abs`. The unchanged two-module r5/yavo-b/T04 unit-conversion CLI is checked by
`conversion_application.py` as a second bootstrap application gate.
Batch 42 adds `for index, item in values`, Copy Optional `if let`, and static
`os.args()` iteration. The compiler itself uses both new binding forms;
a named match of an existing Optional keeps it unchanged for the then scope.
Batch 41 adds `std/io` (`io.readAll() catch _`), `trim`/`lines`/`fields`,
bindings of views into owned locals (the owner stays unchanged while a view is
in scope) and iteration over temporary vectors.
Batch 40 adds `Map[String, V]` for scalar values; the selfhost now compiles the
unmodified examples/test-summary, checked by `application.py` as a bootstrap
check. `subset_sweep.py` checks the strict-subset rule on every repository
program.
Batch 39 adds read-only iteration over owned `String` and struct elements; the
loop variable is a view of the element and the vector stays locked.
Batch 38 adds the str queries `startsWith`, `endsWith`, `contains`, `find`,
`split` and `parseInt`; the receiver is locked while the argument is evaluated.
Batch 37 adds read-only `[]T` parameters; a `Vec[T]` argument is passed as a
view of its storage.
Batch 36 adds jumping `??` fallbacks (`?? return`, `?? break`, `?? continue`)
as a whole let initializer or assigned value, as in stage0.
Batch 35 adds `Vec[str]`: a vector's sources join its elements' (push and
element stores join, assignment replaces), and element reads keep them.
Batch 34 adds borrowed returns: `-> str of a`, `of (a, b)` and `of static`; each str
local records which parameters it may point into, joined along control flow
like stage0's loans, and `inout str` parameters accept only static text.
Batch 33 adds multi-file source modules: `use a`, `use a/b` and `use a/{b, c}`
load files relative to the entry directory (cycles allowed), `pub` items are
exported, functions are called as `module.f(...)`, public types may be named
short or as `module.T`, and diagnostics and run-time panics name the original
file. Batch 32 adds `${expr}` interpolation in direct print/println/eprintln/format
arguments (int, byte, bool, str, String, payload-free enum) and an owned
`format` result; the compiler's diagnostic line and C name/position helpers now
use it. Batch 31's int/byte range `for` and read-only Copy Vec traversal,
batch 30's Copy Optional, `Vec.pop` and value-form `??`, and batch 29's
user-function results remain part of the subset. SH-3 is still incomplete.

## Build and validate

From a Git checkout containing the baseline commit in `tools/ci/validation-policy.json`,
run the daily Core gate with Python and the pinned Zig.

```sh
python3 tools/seed/seed.py install-zig
python3 selfhost/bootstrap.py --tier core
python3 tools/ci/subset_core.py --bootstrap-output compiler/target/ci/selfhost
python3 tools/ci/selfhost_driver.py --bootstrap-output compiler/target/ci/selfhost
```

Core reads expected diagnostics, stdout, stderr and panic categories from
`tests/cases.json`. The stage2 sweep checks classifications for all entries in
`tests/original-corpus.json` and frontend acceptance for each run and panic
fixture. It also builds and executes both reference-backend gap programs against
their independently specified outputs. The bootstrap receipt records
`reference_mode: frozen-fixtures`.

For the independent Rust comparison, build stage0 and pass its executable to
the same Core runner. On Windows append `.exe` to the stage0 path.

```sh
git worktree add --detach historical 82ed3252026e240abb584697727308b5bb95c954
cargo build --manifest-path historical/compiler/Cargo.toml --release --locked --offline
python3 selfhost/bootstrap.py --tier core --live-reference --stage0 historical/compiler/target/release/yavo --output compiler/target/ci/reference-core
python3 tools/ci/subset_core.py --bootstrap-output compiler/target/ci/reference-core
```

Product Full runs complete frozen semantics and seven applications without Rust:

```sh
python3 selfhost/bootstrap.py --tier full
```

Source-free Full CI adds the extended digest, standard-error, specification,
original integration-contract, native CLI and independent sanitizer suites.
Their producers require both qualified stage1/stage2 compilers. Linux supplies
external GCC ASan/UBSan; other hosts retain native Debug/Release checks. Public
Full and CI Full have explicitly recorded scopes; a development compiler path
never qualifies a product receipt. The manual historical workflow separately
runs live Rust comparisons from the immutable archived checkout.

The compiler entry is `main.yv`. The module list is maintained in
`bootstrap.py` as `COMPILER_PARTS`. It loads these through `use` and calls across files as
`module.f(...)`. `bootstrap.py` copies the complete `COMPILER_PARTS` unchanged
into the run directory and gives each compiler only the entry file; concatenating
the files is not the module build procedure. The separate lexer unit entry is
`lexer_test.yv`, which loads `support`, `lexer` and their `digest` dependency.
To build the compiler by hand:
`yavo build selfhost/main.yv --release -o yavo-selfhost`.

`runtime_source.yv` is generated from the exact bytes of
`compiler/runtime/yavo_rt.h` and the version in `compiler/toolchain.lock`.
After changing either input, run `python3 selfhost/embed_runtime.py` and commit
the regenerated module with the change. `--check` only compares the expected
bytes; it never repairs a stale embedding. Bootstrap checks freshness before
building stage1 and includes the generated module in the source identity checks.
The resulting executable can build from any working directory without locating
a runtime header in a repository or installation directory.

`bootstrap.py` accepts `--stage0`, `--zig` and `--output`. The default
output directory is `compiler/target/ci/selfhost/`. Windows executable suffixes
and the configured `YAVO_HOME` are handled automatically.

Each run creates a fresh directory and performs the following checks.

1. Verify the embedded runtime and use the committed C seed and locked Zig to build stage1.
2. Have stage1 check and compile its own sources, then have stage2 repeat the
   build. Require byte-identical stage2 and stage3 C and native binaries.
3. Exercise the selected fixtures with stage1 and stage2, comparing frontend
   results and emitted C. Build runnable and panic fixtures in Debug and Release
   and compare their executions with the manifest. Require rejected inputs to
   fail before producing output. In live reference mode, also check the selected
   sources with stage0 and run its accepted positive fixtures.
4. Check output guards and verify that the recorded inputs remained unchanged.

The runner clears `PATH` when executing Yavo-built compilers, retains complete
commands/stdout/stderr, records source/bundle/runtime/compiler/toolchain hashes,
and writes `receipt.json` with `achieved: "self-hosted-fixed-point"` and
`self_hosted: true` only when everything passes. Native CI runs this gate on
Linux, Windows and macOS; a configured job is not itself a passing result.

The separate [ordinary-driver gate](tests/driver49/README.md) runs its frozen
contract against the seed-built stage1 and the actual final stage2 from a
successful complete bootstrap. It distinguishes real locked-Zig builds from
controlled native probes of backend arguments, streams, errors and cleanup.
It also requires final stage2's ordinary `build` of the unchanged compiler
modules to produce a compiler that emits the fixed-point C and executes the
independent multi-module fixture with ordinary `run`. This gate does not replace
the broader bootstrap, application or specification checks.

## Current validation: batch 53 (2026-11-28)

Complete local bootstrap passes **1,209/1,209 cases and 20/20 checks**. The final
stage2 accepts **135/394** original entries and **68/224** complete module graphs,
up from 125/394 and 62/224. The seven original runnable paths pass Debug/Release;
T-C5 retains its check-only contract. Twelve existing unsupported fixtures are
promoted without source edits. Both generated C and binaries reach fixed points.

C is **1,494,217 bytes** and the Linux compiler is **766,512 bytes**. The paired
isolated probe records frontend P50 **87.67→87.99 ms**, RSS **30.43→30.38 MB**, and
one separate backend observation **12.22→13.95 s**. The initial Full-receipt RSS
contamination is corrected and preserved as invalid measurement evidence.
[Delivery index and native CI status](../compiler/validation/batch53-delivery-2026-11-28.json).

## Historical validation: batch 51 (2026-11-27)

Four standard error enums keep distinct nominal identities and real integer
payloads; `Utf8Error` is a Copy struct with `offset`. The ten existing fallible
calls now produce complete typed Results. Named catch, display, propagation and
standard-error-only match use the same ownership and cleanup machinery as
supported user Results. Rust, the production runtime and the toolchain lock are
unchanged.

| Formal local gate | Result |
| --- | --- |
| Complete bootstrap | **1,136/1,136**, **20/20**, zero skips; all seven compatibility applications |
| Error I/O products | **288/288**: 48 cases through actual stage0/stage1/stage2, Debug and Release |
| Error controls | Six oracle controls, four clean/leak exit controls, three original nondecimal-source boundary checks; nine harness checks |
| Retained diagnostics | **196 JSON/CLI + 160 text + 16 supplemental = 372** commands |
| SHA256 / ordinary driver | **276** vector executions; **114/114** driver scenarios and nine checks |
| Fixed point | C **1,774,302 bytes**; Linux binaries **729,968 bytes**; stage2/stage3 byte-identical |
| Original corpus | **125/394**, **62/224** distinct entry-source bytes; six additional accepted original entries |
| Original-program runtime checks | Six unchanged source programs, 12 scenarios, **48/48** stage0/final-stage2 Debug/Release executions |

The manifest adds 73 probes and promotes ten original fixtures without editing
their source bytes: **319 run, 34 panic, 600 reject, 141 unsupported,
42 shared-unsupported**. One of the 73 newly authored semantic fixtures originally used `['a', 0xE2, 0x82]`, outside the existing nondecimal lexer subset. A single recorded amendment adds the equivalent decimal source `['a', 226, 130]` and changes only that manifest entry's file. The original source, freeze, manifest snapshot and first candidate U0001 failure remain preserved; old stage0 executes both versions in Debug/Release with the unchanged `1\n` output. Formal boundary checks retain stage0 acceptance and stage1/stage2 U0001 for the original source.

The error gate checks exact stdin/stdout/stderr and exit status, before/after
filesystem bytes, runtime-error payloads and preserved input identities. It
materializes fresh inputs for every product and case. Linux/macOS apply all 48
cases; Windows excludes directory stdin and invalid native UTF-8 environment
bytes, giving 46 cases / 276 executions. The local error sanitizer mode is off.
Implementation `76915bc` passes **6/6 jobs** in [run 46028799189](https://github.com/msly/yavo/actions/runs/46028799189). The three native error gates pass 288 executions on Linux/macOS and 276 on Windows; Linux independently instruments the original stage0 and actual final-stage2 C with GCC ASan+UBSan and passes 96 further executions. The three original native ZIP archives, GitHub sizes/hashes, raw receipts, inputs and product identities are verified. The first [run 46018585973](https://github.com/msly/yavo/actions/runs/46018585973) passed 5/6 jobs: the Windows error gate stopped before emitting C or executing scenarios because a native backslash path was compared with the frozen POSIX path. That comparison now uses `.as_posix()`; eight path controls and the 288-execution local error gate pass. The original failure and archives remain preserved. No new local full Rust suite was run for batch51. Current CI logs record linux: full suites, Debug/Release each 151 passed / 0 failed / 1 ignored; macos: selected native suites, Debug/Release each 90 passed / 0 failed / 1 ignored; windows: selected native suites, Debug/Release each 87 passed / 0 failed / 1 ignored.

Original 622 corpus bytes and stage0 classifications remain unchanged; acceptance
increases from 119/394 to 125/394, or 56/224 to 62/224 distinct entry bytes, with
zero regressions, subset violations or timeouts. The Rust local full-suite record
is inherited source-identical batch49 evidence, not a new batch51 execution.
See the [validation index](../compiler/validation/batch51-standard-errors-2026-11-27.json), [error contract](tests/errors51/CONTRACT.md)
and [fixture amendment](tests/errors51/semantic-amendment.json).

## Historical validation: batch 50 (2026-11-27)

The [independent diagnostic contract](tests/diagnostics50/CONTRACT.md), 98 cases
and strict Python oracle were frozen before the new JSON frontend was executed.
The original text frontend supplies only the recorded code/message/start;
byte spans, scalar coordinates and hashlib identities are independent expectations.
Eight additional legacy CLI cases were separately frozen before correcting
the candidate's leading-dash input/literal output-name regression. The first
bootstrap attempt stopped after 294 cases and is excluded from formal acceptance.

| Formal local gate | Passed |
| --- | --- |
| Complete bootstrap | 1,063/1,063 cases, 20/20 checks, zero skips |
| Actual stage1/stage2 JSON / text / supplemental CLI | 196 / 160 / 16; 372 commands |
| Independent oracle controls | 10 deliberately invalid documents rejected |
| Source-mutation rendezvous | Root and loaded-module FIFO snapshots; JSON and text for both producers |
| SHA256 | 46 frozen vectors × stage0/stage1/stage2 × Debug/Release = 276 |
| Ordinary native driver | 114/114 cases, 9/9 checks; self-rebuild and independent multi-module run |
| Existing source corpus | 119/394, 56/224 unique entry bytes; zero regressions/violations/timeouts |

Stage2/stage3 C is byte-identical at **1,684,975 bytes** and their Linux binaries
at **682,864 bytes**. The local ordinary rebuild also matches those bytes.
The existing 1,063-case manifest, 622 corpus sources and Rust/runtime/lock sources
are unchanged. No entry in the existing subset manifest was added or promoted; 31 new lexer range
unit scenarios, SHA256 vectors and diagnostic contract scenarios are separate units.
Local complete Rust results remain the source-identical batch49 runs; CI results
are recorded against this batch's implementation commit. Compile P50 and token/currency costs remain unmeasured.

Implementation `6e1d22f` passes **6/6 jobs** in [run 45991816609](https://github.com/msly/yavo/actions/runs/45991816609). All three native SHA256, JSON-diagnostic and ordinary-driver gates pass; Linux passes the JSON gate using the actual stage2 C compiled with ASan+UBSan. All three native ZIP archives were downloaded, matched to GitHub hashes, and their source/receipt/artifact identities independently checked. Windows excludes two POSIX-only path cases and two FIFO cases: its
dual-producer JSON/text/supplemental counts are 188/152/16 (356 commands).
Linux/macOS use 196/160/16 (372 commands). The Linux instrumented compiler gate
requires 98/80/8, 10 oracle controls and all four FIFO rendezvous, in addition
to the existing compiler/program/self-compile/stress gates.
See the [validation index](../compiler/validation/batch50-json-diagnostics-2026-11-27.json) for source and artifact identities.

## Historical validation: batch 49 (2026-11-27)

The implementation adds the native driver, public system calls and read-only
String slices. The primary driver contract and independent expectations were
frozen before executing the implementation; two later scenarios separately
freeze the review-discovered leading `-`/`@` temporary-root boundary. The gate
checks source aliases, literal argv, inherited streams, child exit/signal
statuses, backend diagnostics, failure precedence and temporary-file inventory.

The language regressions cover API arity/types, argument borrowing and
evaluation order, temporary-owner cleanup, String-slice ownership and explicit
unsupported standard-error types. Namespace regressions reject a standard and
user module with the same alias, in either import order and even when unused;
local variable shadowing and an ordinary same-named function remain distinct
from that import collision.

The final local bootstrap passes **1,063/1,063 cases, 20/20 checks, zero skips**,
including all seven existing compatibility applications. The matrix adds 36
fixtures and one unchanged-source promotion: 279 run, 34 panic, 571 reject,
141 unsupported and 38 shared-unsupported cases. Stage2/stage3 C is identical at
**1,616,267 bytes**; their Linux binaries are identical at **680,160 bytes**.

The independent ordinary-driver gate passes **114/114 and 9/9 checks** locally.
On the local Linux run, actual final stage2 rebuilds the compiler with ordinary build; the resulting
binary and emitted C match the bootstrap fixed point, and the result runs an
independent multi-module program through ordinary run. All 133 commands have
wait4 RSS observations; the maximum is 373,264,384 bytes for a waited child,
not simultaneous process-tree memory. Compile P50 and token/currency cost are unmeasured.

Rust Debug/Release each pass **151/0/1**, with frozen conformance **124/3/2**.
The production runtime changes in this batch; six new native system integration
tests, six target object builds and an independent GCC 14.2 ASan+UBSan probe pass.
Existing corpus coverage remains **119/394**, or **56/224** distinct entry bytes,
with unchanged sources and zero regressions, subset violations or timeouts.

Corrected head `e03cfc0` passes **6/6 jobs** in [run 45975880319](https://github.com/msly/yavo/actions/runs/45975880319); all three native ordinary-driver gates and Linux system ASan+UBSan pass. The [validation index](../compiler/validation/batch49-build-run-2026-11-27.json) separates final acceptance from the stopped preliminary namespace-audit run.
SH-3 default replacement, formal performance and relative delivery-cost acceptance remain open.

The macOS ordinary rebuilt executable and bootstrap stage2 have different raw
file hashes. All 1,262 differing bytes are in the code-signature region; the
preceding 632,752 bytes, code, data, load commands and UUID are identical.
The output names `yavo-selfhost` and `rebuilt-selfhost` change the CodeDirectory
identifier and its dependent lengths and offsets; all 39 code-page hashes were
independently recomputed and match. The generated C fixed point and execution
checks pass. The [byte comparison record](../compiler/validation/batch49-macos-binary-comparison-2026-11-27.json)
preserves both original file hashes and the complete comparison.

## Historical validation: batch 48 (2026-11-27)

The unchanged five-module dependency index passes the final selfhost gate:
**672/672 executions** across stage0/final-stage2 Debug, Release and exit-cleanup
artifacts. Independent local native delivery passes **336/336** and produces
byte-identical C and 39,328-byte executables in two separate Release builds.

The matrix has **1,027 cases**: 271 run, 34 panic, 549 reject, 135 unsupported
and 38 shared_unsupported. Batch 48 adds 68 fixtures and promotes two existing
sources without changing their bytes. Full bootstrap passes **1,027/1,027,
19/19 checks, zero skips**, including seven compatibility application gates.
Stage2/stage3 C is byte-identical at **1,171,654 bytes**; their Linux binaries
are identical at **545,632 bytes**. Rust Debug/Release each retain 145/0/1,
with frozen conformance 124/3/2 and no Rust or production-runtime changes.

The original 613 source files remain unchanged: coverage rises 112 to 117/392,
or 52 to 54/222 by entry-source bytes. Including CSV and dep-index gives
**119/394 accepted paths**, or **56/224 distinct entry sources**, with zero
regressions, strict-subset violations or timeouts. The five historical gains
are two sink programs with archived copies; the dependency index adds one entry.

Implementation `cc78059` passes **6/6 jobs** in [run 45955439200](https://github.com/msly/yavo/actions/runs/45955439200); all three native gates and Linux independent dual-producer C sanitizers pass. **All three formal SH-4 applications are complete within their declared scope.** Seven compatibility gates use a separate counting scope.
SH-3, formal performance thresholds and relative delivery-cost acceptance remain
open. See the [validation index](../compiler/validation/batch48-dep-index-2026-11-27.json).

## Historical validation: batch 47 (2026-11-27)

Owned String sets compile the independently authored four-module CSV checker
without changing its stage0-accepted source. The matrix has **959 cases and
274 executable inputs**: 242 run, 32 panic, 524 reject, 123 unsupported and
38 shared_unsupported. The 34 additions are four run, 21 reject, six unsupported
and three shared_unsupported fixtures; no older source was promoted. Both
compilers agree on the targeted classifications, and all four run programs
pass Debug and Release with allocation checks (16 executions).

The Set fixtures cover ownership transfer, duplicate/empty/UTF-8/NUL keys,
growth/removal/reinsertion, deep clone, aggregate fields, both Result payloads,
early exits and receiver locks. Independent checking fixed Set iteration to
reject with U0001 and Set field default `[:]` to reject with E0001, matching
the stage0 boundary. Local Set initialization with `[:]` remains accepted.

The sixth compatibility gate, `csv_check_application`, binds the SPEC, four
modules, independent oracle, fixed cases, runtime, toolchain and gate scripts.
Its 139 frozen cases include 138 POSIX / 137 Windows cases. Both frontends
produce Debug, Release and an exit-cleanup Release artifact, giving **828
POSIX / 822 Windows executions**. Clean/leak controls verify the cleanup
checker; exact streams, diagnostics and status are compared for every case.
The native delivery gate separately checks three artifacts, reproducibility,
cache conditions and Linux required ASan+UBSan on C from each frontend.

Final full local bootstrap passes **959/959, 18/18, zero skips**, with the
RSS-aware scripts bound. Stage2 and stage3 C are byte-identical at **1,057,805
bytes**, and their Linux binaries match at **490,192 bytes**. Separate native
acceptance with those scripts passes **414/414**;
two independent Release builds produce identical C and 30,456-byte binaries.
Linux/macOS runners record per-command wait4 RSS, with platform and scope
stated explicitly; Windows records unavailable rather than an invented value.
Cold, unchanged and edited builds are single observations, not P50/P95.

The 613 original sources and 392 stage0-accepted members remain byte-identical:
**112/392** accepted, **52/222** by distinct entry-source bytes, with no gains
or losses. Adding the four CSV modules gives 617 files, **113/393** accepted
and **53/223** distinct entries. The final-stage2 scan reports no subset violations
or timeouts. Complete Rust suites each
retain 145/0/1 and frozen conformance 124/3/2; no Rust/runtime files changed.
Implementation `0373fb8` passes **6/6 jobs** in [run 45937402633](https://github.com/msly/yavo/actions/runs/45937402633).
Native Linux, Windows and macOS pass bootstrap and both formal application
gates; Linux additionally passes CSV ASan+UBSan on stage0 and final-stage2 C.
Formal SH-4 delivery is **two of three applications**. Six compatibility gates
have a different counting scope.
The [validation index](../compiler/validation/batch47-csv-set-2026-11-27.json)
retains local receipt identities, compiler hashes and the exact counting scopes.

## Historical validation: batch 46 (2026-11-26)

Read-only Map[String,int/bool/byte] iteration and owned String vector sorting
compile the original r5/yavo-b/T01 atomic-transfer ledger without source edits.
The matrix has **925 cases and 270 executable inputs**: 238 run, 32 panic,
503 reject, 117 unsupported and 35 shared_unsupported. There are 28 new
fixtures (five run, 18 reject, five unsupported); indexed_map and sort45_string
move to run with identical source bytes. All 60 stage0/candidate classification
checks and 28 Debug/Release execution checks passed before the full run.

Map keys retain reference semantics: immutable, non-owning, non-movable, with
explicit clone to obtain ownership. Existing insertion order and deleted-slot
handling are tested. Whole temporary Maps survive the loop; a field borrowed
from a temporary structure fails with E0305, matching stage0. String sorting
preserves the prior receiver checks and tests duplicate, empty, UTF-8 and NUL
values, nested fields, inout and lexical view boundaries.

The fifth application gate, atomic_ledger_application, has **32 scenarios,
783 commands and 517 batch payment rows**. All 14 archived scenarios remain
byte-identical. Eighteen contract-valid boundaries include 200 commands,
batch0/100, failure at the first/middle/last payment, remaining-row consumption,
ASCII ordering, Map growth, self-transfer checks and 64-bit balances/totals.
Independent delta-journal and clone-ledger oracles agree; both compilers in
Debug and Release pass **128 normal-return allocation-check executions**.
Eight source/contract/oracle/runner inputs are bound before and after the run.

Full local bootstrap passes **925/925 cases, 17/17 checks, zero skips**.
Stage2/stage3 C is byte-identical (1,039,982 bytes), as are the Linux binaries
(484,496 bytes). All five application gates, lexer and input identity checks
pass. Rust was unchanged; complete Debug and Release suites each pass
145/0/1, with frozen conformance 124/3/2.
[CI run 45826605112](https://github.com/msly/yavo/actions/runs/45826605112)
for implementation `bc8aefa` passes **6/6 jobs** on its first attempt: native
Linux, Windows and macOS bootstrap/application gates, Linux selfhost ASan/UBSan
and the independent checks.

The frozen 613-source corpus and its 392 stage0-accepted members are unchanged.
Final stage2 coverage is **106 to 112/392**, with no losses, subset violations
or timeouts and no admission of the 221 stage0-rejected inputs. The six gains
are two T01 implementations with three snapshots each. Deduplicating entry
file bytes gives **52/222 distinct inputs**; this does not deduplicate task or
dependency graphs and is not overall completion. SH-3 and formal SH-4 remain
incomplete; five compatibility gates do not change the one-of-three formal
application count.

## Historical validation: batch 45 (2026-11-26)

The matrix contains **897 cases / 263 executable inputs**: 231 run, 32 panic,
485 reject, 114 unsupported and 35 shared unsupported. The 22 additions have
fixed stage0 oracles: three run, 12 reject, three unsupported and four shared
unsupported cases. No old fixture is promoted. Targeted runs cover empty and
reserved vectors, int extrema, repeated sorting, field/inout permissions,
push/pop and whole-owner moves, plus return/break/continue cleanup. Compound
errors retain stage0's receiver, mutability/loan and arity precedence.
Complete local bootstrap passes **897/897 cases, 16/16 checks, zero skips**.
Stage2/stage3 C (1,027,977 bytes) and Linux binaries (479,152 bytes) are
byte-identical; all four application gates and input-identity checks pass.
[CI run 45794313520](https://github.com/msly/yavo/actions/runs/45794313520)
for implementation `67407bb` passes **6/6 jobs**: native Linux, Windows and macOS
bootstrap/application gates, Linux ASan/UBSan and the independent checks.

The new `sliding_median_application` check builds the unchanged original
`experiments/coldstart-2026-11-22-r5/runs/yavo-b/tasks/T11/final/main.yv`.
Its 28 fixed scenarios preserve all 14 archived inputs/outputs and add 14
contract boundaries: K=25, 0/24/25/200 values, even lower medians, duplicates,
mixed whitespace and window sums of ±25,000,000,000. Independent rank counts
and a second window-sort oracle agree on every output. Across 1,405 input
values and 1,112 windows, 112 stage0/selfhost Debug/Release executions must
match exact stdout, empty stderr and exit 0. Every run returns normally with
allocation checking. Eight inputs bind source, harness, shared runner,
fixed scenarios, two contracts and the archived/public cases. The gate uses
only the published valid ASCII/LF domain; it does not infer behavior for
empty files or invalid fields. All three previous application gates remain.

The final stage2 repository sweep preserves all 613 source files and all 392
stage0-accepted members. Coverage rises **100 to 106 / 392** with no losses
or strict-subset violations; none of 221 stage0-rejected inputs is accepted.
The six additions are yavo-a/yavo-b T11 final/work/snapshot paths, comprising
two distinct entry sources. Rust is unchanged; full Debug/Release suites
were rerun and pass 145/0/1 each, with frozen outcomes 124/3/2.
See [HANDOFF section 25](../HANDOFF.md).

## Historical validation: batch 31 (2026-11-24)

The matrix contains **490 cases / 172 executable inputs**: 144 run, 28 panic,
243 reject, 61 unsupported and 14 shared unsupported. There are 51 new cases;
the old for fixture was promoted without changing its bytes. All 52 batch
cases have independent fixed Rust oracles; 17 run programs pass 34 Debug/Release
executions with normal-return allocation checking.

The [local receipt](../compiler/validation/selfhost-for-2026-11-24.json) records
**490/490 cases, 12/12 checks and no skips**. Stage2/stage3 C is byte-identical
(685,990 bytes), as are the Linux binaries (321,368 bytes). The real lexer unit
passes stage1/stage2 C equality and Debug/Release heap checks. Full Rust suites
pass 145/0/1 per mode; frozen conformance remains 124 pass / 3 unsupported /
2 superseded. The sanitizer adapter binds 173 programs: 172 fixtures plus lexer.

The [oracle index](tests/evidence/batch31-for-oracle/oracle-index.json) preserves
a reference correction. Rust formerly read local/field/byte range starts after
the end expression's inout effects; its For lowering now snapshots the start
first. A new P0 fixture verifies local, field, index, byte and cached-end cases;
old Debug/Release failures and fixed runs are retained. Runtime and frozen
specification inputs are unchanged.

[Run 45354873591](https://github.com/msly/yavo/actions/runs/45354873591) passed all six jobs at `046ccc6`.
Linux x86-64, Windows x86-64 and macOS arm64 each pass 490 cases, 12 checks,
zero skips, within-platform C/binary fixed points and the real lexer in both
modes. Each also passes 213 executions of the existing test-summary application.
Linux GCC ASan/UBSan passes 173 generated programs plus stage2 self-compilation,
490 checks, 172 emissions and 8 malformed inputs. The
[native index](../compiler/validation/batch31-native-2026-11-24.json) records
three API-matched archives, 44,165 rehashed files, 25,476 verified embedded
streams and 837 committed local input bindings. The original local receipt's
pending fields remain historical, supplemented by this native index.

## Historical validation: batch 30 (2026-11-24)

The frozen manifest has **439 cases and 155 executable inputs**: 127 run,
28 panic, 218 reject, 52 subset-unsupported and 14 shared-unsupported cases.
Batch 30 adds 67 cases and promotes the original `unsupported_vec_pop` input
byte for byte to `vec_pop_basic`. Its 68 targeted cases cover five Copy payload
families, mutable local/field/inout receivers, repeated pop/push, implicit
wrapping, lazy defaults, context-sensitive rejection and early-exit cleanup.

All 14 former truncation sites now pop the suffix in place. `cleanTemps` and
`cleanLocals` still only emit cleanup; metadata is removed at the original
discard points. Lock marks retain their outer prefixes, and loop exit states
are copied before the frames are removed. This removes rebuilding the retained
prefix; no performance improvement is claimed without measurement.

The [local receipt](../compiler/validation/selfhost-optional-pop-2026-11-24.json)
passes **439/439 cases, 12/12 auxiliary checks and zero skips**. Stage2/stage3
C is identical (668,302 bytes), as are the Linux binaries (308,504 bytes).
The real lexer passes both modes and both compiler generations. Full Rust
Debug/Release each pass 145/0/1 with frozen conformance 124/3/2.
[Independent oracles](tests/evidence/batch30-optional-oracle/oracle-index.json)
preserve the original attempts, source identities and diagnostic differences.
[Native run 45345384747](https://github.com/msly/yavo/actions/runs/45345384747)
passes **six of six jobs** at `7297e3b`. Linux, Windows and macOS each pass
439 cases, 12 checks and zero skips, with stage2/stage3 C and binaries equal
within each platform. Each platform passes the real lexer and 213 existing
application executions. Linux GCC ASan/UBSan passes 156 generated programs
and instrumented stage2 self-compilation, 439 checks, 155 emissions and 8
malformed inputs. The [native index](../compiler/validation/batch30-native-2026-11-24.json)
records the three API-matched archives, 40,102 rehashed files, 22,892 checked
embedded streams and 783 local input bindings matched to the implementation
commit. The local receipt retains its original pending fields.

## Historical validation: batch 29 (2026-11-24)

Local validation passes **372/372 cases**, including **140 executable C
emissions**: 112 normal programs, 28 panic programs, 190 rejected programs,
33 inputs accepted by stage0 but outside this subset, and 9 boundaries
unsupported by both frontends. The expanded corpus covers user-function
Result/try/catch behavior, owned success and error payloads, early-exit cleanup,
and explicit unsupported boundaries. Rust Debug and Release each pass
**145 tests, 0 failures and 1 existing ignored test**.

The compiler now returns an owned `Diagnostic` from `lex` through `compile`;
`main` reports it and exits with status 1. Parsing, type checking and lowering
still report the first error directly. A related stage0 return-completeness
bug is fixed: a `break` nested in a catch expression must count as an exit
from its enclosing loop. Targeted validation includes 18 missing-return
rejections with E0013 and 6 legal loop/closure boundaries.

The [final local receipt](../compiler/validation/selfhost-result-2026-11-24.json)
records **372/372 cases, 12/12 auxiliary checks and no skips**. The fixed-point
C is 623,204 bytes and the identical Linux stage2/stage3 binaries are 293,640
bytes. The new `lexer_units_selfhost` check passes stage1/stage2 C equality and
Zig Debug/Release allocation checks on the whole production lexer unit.
All 420 fixture C files and 560 mode binaries were rehashed against the receipt.
The [native index](../compiler/validation/batch29-native-2026-11-24.json) binds
`e355cb3` to [run 45226925936](https://github.com/msly/yavo/actions/runs/45226925936),
**six of six jobs passed**. Linux, Windows and macOS each pass 372 cases,
12 checks and no skips, with identical stage2/stage3 C and binaries within
each native build. The whole lexer passes both modes on every platform.
Linux GCC ASan/UBSan passes 140 fixture programs plus that lexer unit; the
instrumented stage2 compiler passes self-compilation, 372 checks, 140 emissions
and 8 malformed inputs. Three downloaded native archives were independently
checked against GitHub's size/digest, committed sources and execution bytes.
The historical local pending fields and
[batch 28 native records](../compiler/validation/batch28-native-2026-11-23.json)
retain their original scope.

## Historical fixed-point snapshot (2026-11-23, batch 27)

The [fixed-point summary](../compiler/validation/selfhost-fixpoint-2026-11-23.json)
binds source `67794d9` and records **335/335 cases and 11/11 checks**, no skips:

| Case category | Passed |
| --- | ---: |
| Normal programs | 98 |
| Panic programs | 28 |
| Rejected programs | 172 |
| Inputs accepted by stage0 but outside this subset | 29 |
| Boundaries unsupported by both compilers | 8 |

| Fixed point | Value |
| --- | --- |
| Assembled compiler source | 134,212 bytes, 3,600 lines |
| stage2.c = stage3.c | 574,149 bytes, SHA-256 `794fc02b…a3335d` |
| stage2 = stage3 binary | 261,272 bytes (Linux x86-64, `-O2 -s`) |
| stage1 self-compile | 0.03 s; stage2 C build with Zig ≈ 5 s |

stage2 exits through the allocation checker after compiling itself, so the
self-compilation path frees every heap block. All 335 fixture checks and all
126 executable emissions agree byte for byte between stage1 and stage2.

All 321 preceding fixtures are retained; `unsupported_text_slice` is promoted
to `text_slice_owned_print` with unchanged source, and 14 cases are new
(inout, take, text slices, `std/{fs, os}` with `catch _`, and their stage0
rejection codes). The historical prefix workloads now use the pre-rewrite
`diagnostic.yv` and `model.yv` frozen in `tests/prefixes/`.

## Independent compiler sanitizer gate

On Linux, after a successful bootstrap, run:

```sh
python3 tools/ci/selfhost_sanitize.py
```

The existing gate still sanitizes generated applications. It now also compiles
the actual stage2 C once with independently probed GCC ASan/UBSan, then requires
self-compilation, all fixture checks, all executable C emissions and eight fixed
malformed inputs to agree with their recorded and independent expectations.
Compiler C and runtime copies are hash-checked in a fresh build directory so an
adjacent header cannot replace the declared runtime. Reports bind the source
bundle, fixed point, actual compiler, GCC/libraries and every input/output.

`--bootstrap-output DIR` selects a nondefault completed bootstrap directory.
The fixed corpus is not fuzzing, and this Linux gate does not claim TSan or
LeakSanitizer coverage. Normal compiler returns use the allocation checker;
first-error `os.exit` paths do not run its heap summary.

## CLI

```sh
python3 tools/seed/seed.py build --require-current --output build/seed
build/seed/yavo build selfhost/main.yv --release -o yavo-selfhost
./yavo-selfhost check selfhost/examples/gcd.yv
./yavo-selfhost emit-c selfhost/examples/gcd.yv -o gcd.c
./yavo-selfhost build selfhost/examples/gcd.yv --release -o gcd
./yavo-selfhost run selfhost/examples/gcd.yv --release
./yavo-selfhost run selfhost/examples/gcd.yv --json
```

On Windows use `.exe` for the compiler and explicitly named native output.
The command forms are:

| Command | Supported form |
| --- | --- |
| Check | `check <input.yv> [--emit-c <output.c>] [--json \| --json-diagnostics]` (options may precede the input) |
| Emit C | `emit-c <input.yv> -o <output.c>` |
| Build | `build <input.yv> [--target <name>] [--emit-c <output.c>] [-o <output>] [--release] [--json \| --json-diagnostics]` |
| Native run | `run <input.yv> [--target <name>] [--release] [--json \| --json-diagnostics] [-- <program arguments>...]` |
| Toolchain | `toolchain [status]` |
| Help, version | `help`, `-h`, `--help`; `--version`, `-V` |

### Structured check diagnostics

Check accepts one input and one optional `--json` or `--json-diagnostics` flag,
before or after the input. A successful check without an export writes one
compact UTF-8 object plus LF in JSON mode, leaves stderr empty and exits 0. A frontend rejection writes one
diagnostic and exits 1. Usage errors exit 2. Root read/UTF-8 errors exit 3 with
empty stdout and the existing text stderr, since no valid source snapshot exists.
The original three-argument text form keeps leading-dash filenames; the two new
JSON spellings alone are reserved as missing-input requests. Emit-C's positional
input/output paths remain literal, including an output named `--json`.

The schema is `yavo-diagnostics/p0`, with `frontend: selfhost` and
`diagnostic_mode: first-error`. Each primary range is a UTF-8 byte half-open
interval with one-based Unicode scalar line/column coordinates. LF starts a
new line; CR and TAB each advance one column. Parser/type/ownership diagnostics
cover the original primary token, not an inferred whole-expression span;
lexical failures use the separately frozen consumed/lookahead boundary. EOF
and synthetic newline ranges may be empty. The original error precedence,
code and message are preserved; warnings are zero and notes/fixes are empty.

`source_sha256` identifies the root's original bytes. `sources` lists each
successful UTF-8 read in the existing BFS load order, including a lexically
invalid file already read, and excluding a missing or invalid-UTF-8 file.
The list is the loaded prefix at the first failure; there is no project digest.
Rendering uses the captured source even if disk contents subsequently change.
Full JSON field and lexical boundary rules are in the
[frozen contract](tests/diagnostics50/CONTRACT.md).

### Export C during check

```sh
./yavo-selfhost check selfhost/examples/gcd.yv --emit-c gcd.c --json
```

Check uses the generated C and captured source identities from a single frontend
invocation. With the same input path spelling, the new file is byte-identical to
the output of the standalone `emit-c` command. Neither command needs to launch Zig.

The `--emit-c` option consumes one literal output path, including a name such as
`--json`. Supply at most one output and one JSON flag. A lone `check --emit-c`
retains its meaning as a text check of an input file named `--emit-c`.

| Result | Status and effects |
| --- | --- |
| Valid source and fresh output | Exit 0. Text mode is silent. JSON mode writes a success document plus LF to stdout. |
| Frontend rejection | Exit 1. The output path is never opened. |
| Invalid option combination | Exit 2 with the usage text. |
| Root read or UTF-8 failure | Exit 3 with the read diagnostic on stderr. |
| Frontend succeeds, export fails | Exit 3 with `cannot write output` on stderr. JSON mode also emits the successful frontend document. |

Check attempts exclusive creation only after compilation. An existing file,
directory, or link is protected, including when the output names a source
module. A failure after creation can leave a partial new file. Standalone
`emit-c INPUT -o INPUT` keeps its earlier same-string guard and exits 2.
[Acceptance contract](tests/driveremit82/CONTRACT.md).

### Explicit build targets

```sh
build/seed/yavo build main.yv --target aarch64-linux-musl --release --emit-c main.c
```

| Target OS | x86-64 | arm64 |
| --- | --- | --- |
| Linux | `x86_64-linux-musl` | `aarch64-linux-musl` |
| Windows | `x86_64-windows-gnu` | `aarch64-windows-gnu` |
| macOS | `x86_64-macos` | `aarch64-macos` |

Use one exact target name. Unknown, empty, missing or duplicate targets exit 2
before source I/O. The host selects the installed Zig. The driver sends the
target to `zig cc -target` for both Debug and Release. The generated C for a
given input spelling stays identical across all targets. The frontend JSON and
exclusive C export follow the [build export contract](#export-c-during-native-build).

An explicit target uses the source basename with its last extension removed.
Windows targets then set the extension to `.exe`. For `lib/task.test.yv` the
defaults are `task.exe` on a Windows target and `task.test` on a Linux or macOS
target. An explicit `-o` supplies the actual output name on any host. Windows
Debug also reserves the PDB that the linker writes beside the executable,
including when cross-compiling and when building without a C export.
[Acceptance contract](tests/buildtarget84/CONTRACT.md).

### Export C during native build

```sh
build/seed/yavo build main.yv --emit-c generated.c -o app --json
```

Supply one fresh C path. Build compiles the root and imports once. The exported
file and the private C file read by Zig receive the same bytes. Flags may precede
or follow the input. Each of `--emit-c` and `-o` consumes its next argument as
a literal path. An empty or missing operand exits 2.

| Phase | Result |
| --- | --- |
| Frontend | A rejected program exits 1. A root read failure exits 3. Both persistent outputs are untouched. |
| Output checks | A program output that aliases a loaded source exits 2. A known conflict between the export and program paths exits 2 before either is changed. |
| Export | Exclusive creation refuses existing files, directories and links with status 3. A failure after file creation may leave a partial new C file. |
| Identity check after export | Creating the C can reveal an alias between previously missing paths. A detected conflict exits 2 and preserves the complete C. |
| Native build | Toolchain configuration, temporary-file, launch or compiler failures preserve the completed C. Once the driver starts replacing the program, the previous executable may be gone or a partial output may exist. Reusing the C path exits 3 before another link attempt. |

Debug builds for Windows also write a PDB beside the program. In dual-output
mode, build checks the inferred PDB against the export, executable and loaded
sources. Windows Release accepts a fresh C export at the usual PDB path.
In JSON mode the success document describes the frontend. Use the command's
exit status to determine whether the executable was built. The two file
outputs have no joint atomic commit.
[Acceptance contract](tests/buildemit83/CONTRACT.md).

### Help, version and toolchain status

```sh
build/seed/yavo help
build/seed/yavo --version
build/seed/yavo toolchain status
```

`help` (also `-h`, `--help`) prints the command reference on stdout: every
command and option this compiler accepts, the six target names, the rule that
`run --target` must match the host, where the pinned Zig lives, the exit codes
and the commands still only in the frozen reference. `--version` (also `-V`)
prints `yavo-selfhost (self-hosted compiler; zig 0.17.1; runtime 4b490ca18f81)`,
where the last field is the start of the embedded runtime header's SHA-256. Both
need no source, toolchain or PATH. Extra arguments are usage errors.

`toolchain` and `toolchain status` print `C toolchain: zig VERSION (PATH)`,
where PATH is exactly what build and run would start. The path comes from
`YAVO_HOME`, or from `~/.yavo` (`%USERPROFILE%\.yavo` on Windows). Status checks
that the file exists but does not run it. A missing Zig, an unusable home or a
non-empty `YAVO_CC` exits 3 with the same message build and run would give. For a
missing Zig, it also prints the install command
`python3 tools/seed/seed.py install-zig`. `toolchain install` is not part of the
compiler and exits 2. [Acceptance contract](tests/cliinfo86/CONTRACT.md).

### Explicit run targets

```sh
build/seed/yavo run examples/csv-check/main.yv --target x86_64-linux-musl -- data.csv
```

Use a [supported target name](#explicit-build-targets) that matches both the OS
and CPU of the compiler process. Run passes the selected target to the installed
Zig, launches the resulting temporary executable, and returns the child status
after cleanup. The example runs on Linux x86-64. A known foreign target exits 2
with a suggestion to use `build --target` for that target. The check precedes
source reads, frontend JSON, toolchain resolution and temporary files.

Put the target before or after the input. Unknown, empty, missing or duplicate
targets are usage errors. Everything after the first `--` goes to the child,
including an empty argument or a literal `--target`. Use `--release` for an
optimized build and `--json` or `--json-diagnostics` for the frontend document.
[Acceptance contract](tests/runtarget85/CONTRACT.md).

### Native build/run JSON and process streams

Build/run use the same single frontend compilation and captured source identities
as check. In JSON mode, a frontend rejection writes one diagnostic object plus LF
to stdout, leaves stderr empty, and exits 1 before backend resolution, temporary
creation or output changes. Usage and root read failures retain empty stdout,
text stderr and exits 2 and 3 respectively.

After frontend success, the driver writes one success JSON object plus LF before
entering the existing native build/run path. This object records frontend success;
output protection, backend launch/compilation, program execution and cleanup can
still determine a nonzero final status. Backend streams go to stderr. Run appends
the program's raw stdout after the JSON prefix and preserves raw stdin, stderr,
arguments and exit status. Consumers must parse the first document and its LF,
then handle the remaining bytes as program output; non-UTF-8 and NUL bytes are
allowed there. The existing process launch flush is checked with a live prefix
observer that releases a controlled backend only after validating the prefix.

The [independent driverjson81 contract](tests/driverjson81/CONTRACT.md) has 61 cases
on Linux/macOS and 56 on Windows; the five POSIX-only exclusions are two FIFO
snapshot mutations, one symlink case and two signal cases. Expected documents
come from frozen source bytes and the existing independent diagnostic oracle.
Three old JSON rejection cases are explicitly promoted with their original
case IDs and source bytes retained in [the promotion record](tests/driverjson81/promotions.json).
The complete ordinary driver replay also exposed one older float62 acceptance
still recorded as U0001. Its unchanged 45-byte source is separately
[promoted to real build and execution](tests/driverjson81/historical-driver49-promotions.json),
with the first failed replay and prior-compiler equivalence retained as evidence.
Ordinary driver, structured diagnostic and new JSON driver gates run against
both actual bootstrap stages on every native CI platform. The diagnostic gate
keeps Full qualification by default; explicit `--allow-core` validates the exact
current Core selection and producer identities, then runs the entire CLI suite.

Build/run options may precede or follow the input. Duplicate options, additional
inputs and unknown options are usage errors. Arguments following run's `--`
are opaque, including empty strings and option-like values; `run` rejects `-o`.
The two JSON spellings are mutually exclusive, and either spelling repeated is
a usage error. Build's `-o` consumes its next argument literally, including
`--json`; JSON-looking arguments after run's `--` are program arguments.
With no explicit target, build's default output is the input basename with a trailing `.yv` removed
(a basename exactly `.yv` is preserved), with `.exe` appended on Windows.
Run accepts an explicit host-matching target and rejects `--emit-c` among its own options.

`emit-c` retains exclusive creation through `fs.writeNewText`: an existing
output, including a source link, is refused. Its frontend finishes before
opening the output; a failed write can leave a partial newly created file.
Native `build` may replace an existing non-source output. Before creating
temporary files or launching the backend, it compares that output's file
identity against the entry and every reachable source module, including
hardlink and symlink aliases. Frontend rejection leaves existing output
untouched. Backend output is not promised atomic on a failed compilation.
Manually compiling emitted C still requires `compiler/runtime/yavo_rt.h`;
ordinary build/run write their embedded copy automatically.

The backend is the already-installed native
`YAVO_HOME/toolchains/zig-HOST-VERSION/zig[.exe]`. If `YAVO_HOME` is absent,
the root is `HOME/.yavo` on POSIX or `USERPROFILE/.yavo` on Windows; a defined
empty root is an error. A nonempty `YAVO_CC` is rejected, while an empty value
is ignored. The compiler CLI has no toolchain-install command yet; the Rust-free
`python3 tools/seed/seed.py install-zig` installs the locked backend after checksum
verification.
The driver passes `cc -std=c17 -fno-strict-aliasing`, adds `-O0 -g` for Debug
or `-O2 -s` for Release, and forwards the presence-based `YAVO_ALLOC_CHECK`
instrumentation switch. Backend stdout and stderr both go directly to driver
stderr. A launched program inherits stdin/stdout/stderr and receives its argv
without shell expansion or PATH lookup.

Temporary roots use `TMPDIR` or `/tmp` on POSIX, and `TEMP`, then `TMP`, then
the current directory on Windows. Defined empty roots fail. The driver creates
a unique directory after frontend success, deletes its known C/header/program
files on every handled return path, then requires the directory to be empty
and removable. Unexpected files are preserved and reported as cleanup failure.
Experimental Linux projects use `check --project project.json --entry report [--json]`,
`run --project project.json --entry report [-- args...]` or
`build --project project.json --entry report -o bin/report`. Both paths are
relative to the caller's working directory. The output directory must exist.
Project build requires a trusted, stable temporary parent, `openat2`, target
filesystem `O_TMPFILE` support and permission to use `linkat(AT_EMPTY_PATH)`.
Older kernels can reject unprivileged publication even in writable directories.
There is no overwrite or pathname fallback. Only a complete owner-executable
file (0700) is published, in the pinned directory, without a durability guarantee.
Cleanup failure returns 4 even after publication; the diagnostic distinguishes
that case, and the new file is not rolled back.

`test --project project.json [--json] [--timeout-ms MS]` selects only manifest
`tests`, in path order, and reports `app:` paths. The Linux parent pins the
roots once (not the file contents). Each frontend receives the manifest and
borrowed roots via an explicit Unix socket on stdin and emits up to 8 MiB of
C to a private capture stream. This requires `/proc/self/exe`, a local socket
queue large enough for the manifest and sufficient descriptor capacity. A
truncated or failed frontend never feeds Zig. The parent owns the temporary
directory and shares the 120 s compilation budget across frontend and Zig.
Program output and the run timeout follow the ordinary test contract. This
executes trusted tests, not sandboxed code.

Native `build --emit-c` can opt into a local **same-output memo** by setting
`YAVO_CACHE_DIR` to an existing private directory. It is disabled by default;
nonempty `YAVO_NO_CACHE` other than `0` disables it. Set
`YAVO_CACHE_TRACE=1` for `yavo: build cache hit|miss <key>` on stderr.
Use a fresh C export path for each invocation: existing C exports are never
replaced, even on a hit.

The memo key binds the generated C hash, embedded runtime and toolchain lock,
compiler/backend file identities, native host, input/output spelling,
optimization and the recorded build environment. A record also binds the
regular output's identity and SHA-256 (and the native Windows Debug PDB).
A valid hit preserves the existing executable and skips the C compiler.
Missing, replaced or damaged output/records cause a real build. Records
contain only hashes; no cached executable is copied or launched by the memo.
On Windows, use an absolute private cache directory. For a memo path at or
above the legacy MAX_PATH threshold the driver uses extended-length Win32
path spelling for an unambiguous absolute drive or UNC path. The v1 record
name, key, output stamp and validation hashes are unchanged. Relative paths
and ambiguous DOS spellings (dot components or trailing dots/spaces) are not
silently reinterpreted; cache publication remains best-effort. This change is
specific to the memo record, not general long-path support for all build I/O.

This is a private, single-host/single-writer output memo for a stable pinned
toolchain/SDK, not a transferable binary cache. Use distinct cache directories
for independent workspaces; change `YAVO_CACHE_CONTEXT` or disable the memo
when external toolchain libraries, SDK inputs or unrecorded inherited build
settings change. It does not hash the whole installed SDK or all possible
environment variables. It does not provide concurrent writers to the same
output, cache eviction, PCH reuse, cross-target reuse or a cache for `run`.
The caller may remove memo files when no build is using the directory. Zig's
own cache can still operate independently.

| Exit | Meaning |
| --- | --- |
| `0` | Successful check, emission or build; or a successfully run program exiting zero |
| `1` | Frontend rejection, including unsupported language constructs |
| `2` | CLI usage or attempted native output replacement of a source file |
| `3` | Input/output, environment, temporary-directory or backend-launch failure |
| `4` | Backend nonzero/signal failure, program-launch failure, or temporary-directory cleanup failure |
| Program status | Ordinary `run` forwards a completed program's normal status; POSIX signal termination maps to `128 + signal` |

Cleanup failure overrides an earlier backend or program status with `4`.
Diagnostics currently report the first error as
`path:line:column: CODE: message`; columns count Unicode scalars and stored spans
use UTF-8 byte offsets. `E0020` is syntax, `U0001` is an unimplemented construct
or explicit implementation limit, and other `E` codes indicate semantic errors.
First-error check/build/run JSON is supported as described above. Suggestions, richer
diagnostic data and multi-error recovery remain future work.

## Accepted input subset

| Area | Implemented |
| --- | --- |
| Files | Source modules via leading `use a`, `use a/b`, `use a/{b, c}`; per-file imports and top-level `pub`, cyclic imports, qualified functions and original source locations; standard fs/io/os/process imports and the supported std/collections Deque and Heap APIs; standard/user import alias conflicts are E0011; required entry `fn main()` |
| Types | `i8`/`i16`/`i32`/`i64`/`u8`/`u16`/`u32`/`u64` (`int` is `i64`, `byte` is `u8`), `bool`, borrowed `str`, owned `String`, supported scalar/str/String/named vectors and `Vec[Vec[int]]`, unit return; nominal structs, Copy/owned user enums, four nominal standard Error enums, prelude Utf8Error and Ordering, flat tuples including String, supported `T ! E` results, and Optional scalar/String/named/flat-tuple payloads |
| String | Empty construction, str.toString, len, clone, push, output, String/str comparison, UTF-8/NUL; byte indexing; startsWith/endsWith/contains/find/split/parseInt/trim/lines/fields; `toLower`/`toUpper` (ASCII and Unicode case mapping, new `String`) |
| Vec | Typed empty construction, empty/nonempty literals including Vec[byte] and Vec[Vec[int]], len, consuming push, reserve, recursive clone/drop; stable in-place int/str/String and user Ord sort; slice `toVec` of Copy elements; `join` on text elements and `contains` on integer/bool/byte/text elements (Vec, slices and `os.args()`); range slices `v[a..b]`; pop for supported Copy or owned String/named elements; checked Copy reads/writes and nested-int-vector places; expression-local owned-element access and the restricted slice-parameter aliases described below |
| Map | Map[K, V] with K String, str or an integer type (int, i8, i16, i32, byte/u8, u16, u32, u64) and supported Copy or owned values; contextual [:] and nonempty [key: value] literals, consuming set (replaced values are dropped), has/get/getMut/remove/len/clone, getCopy for Copy values, locals/parameters/returns and borrow-free aggregate fields; two-binding traversal with read-only keys and optional mutable value access. Borrowed str keys preserve their text-owner sources |
| Set | Set[String], Set[str] and Set[<integer>], empty []/[:]/Set[T]{}, add (consuming for String, copying borrowed str descriptors), has/remove, len/clone; locals, parameters, returns, supported Result payloads and borrow-free aggregate fields; read-only `for x in s` in insertion order |
| Deque | `Deque[T]{}` after `use std/collections`; pushFront/pushBack consume elements, popFront/popBack transfer `?T`, len, recursive clone/drop and ring-buffer wraparound; supported borrowed/owned elements, generic functions, fields and indexed collection receivers |
| Heap | `Heap[T].by((a, b) => ...)` after `use std/collections`; typed/untyped expression or block comparators, Copy snapshots and moved owned captures, consuming push, owning pop, len, whole-value moves and recursive element/environment cleanup; locals, ordinary/sink/inout parameters, fields and returns |
| Aggregates | Forward/nested fields, construction, reads and mutable struct fields; Copy values or owned String/Vec/Map/Set/Deque/Heap/named fields; constant struct defaults and empty aggregates; by-value cycles rejected |
| Tuples | Flat int/byte/bool/String/non-owning named elements; left-to-right construction and ownership transfer, numeric projection, locals, arguments, returns, whole-value assignment/inout and Optional payloads; bounded structural signatures |
| Enums | User enums with zero, one or multiple Copy/owned payload fields; qualified/context-inferred cases, positional/named/mixed arguments evaluated in source order, nominal type checks, recursive display and shared nested match; zero-payload enums support equality/inequality, payload enums need an explicit Eq/Ord protocol for comparison |
| Literals | Decimal, hexadecimal, binary and octal integers with supported separators, decimal `f64`/`f32` literals (fraction and/or exponent), including negative `INT64_MIN`; contextual byte-range integers, single-quoted ASCII byte literals and seven escapes, booleans, unit, non-interpolated UTF-8 strings with supported escapes and NUL; vector and Map literals with contextual or first-element/first-pair type inference |
| Functions | Typed parameters and supported return types, forward calls and recursion; ordinary owned parameters borrow read-only; sink parameters take ownership of supported owning types while Copy inputs remain copies; inout with `&variable`/`&variable.field`; borrowed str/Vec[str]/slice/Map[str, V]/Set[str] returns require `of` sources and cannot name sink parameters |
| Methods | `fn` members of structs (including generic structs) and non-generic enums: read-only `self`, `inout self`, `sink self`; a method of an exported `pub` type needs no additional `pub` marker. Generic-owner methods are instantiated from the receiver's type arguments, including `Self` and bare owner names. Non-generic owners also support static `Type.f(args)` / `module.Type.f(args)` calls. User methods win over builtin names; ordinary named inout receivers use two-phase reservations. Concrete indexed inout receivers evaluate the index once and exclude owner access in subsequent arguments. Method-owned type parameters and static calls on generic owners remain U0001; dynamic indexed inout receivers remain E0014 |
| Floats | `f64` and `f32`: decimal literals with `.digit` and/or an exponent (an integer literal takes the float type of its context or neighbour), `+ - * /`, unary minus, IEEE comparisons, `+= -= *= /=`, conversions `f64(x)`/`f32(x)`/`int(f)`/`i8(f)` (float to integer truncates and panics P-FLOAT-CONVERT when NaN or out of range), `min`/`max`/`abs`, `${x}` and `${x:.N}`, `std/math` (`sqrt floor ceil round pow`, `math.pi`, `math.e`), `s.parseFloat()` as `?f64`, floats in struct/enum fields, defaults, Vec, slices, parameters and returns; `%`, bit operations, mixed int/float operands and `f32` with `f64` are E0001, floats as Map keys, Set elements, `sort`/`contains` or `T: Ord` are E0501; same-precision `totalCmp` returns Ordering and supports float sorting through `sortBy` |
| Closures | Closure literals `(a, b) => expr`, `(a: T) => { ... }` as the argument of `v.sortBy(...)`, `m.update(key, init, ...)` and `Heap.by`; typed or untyped parameters, expression or block bodies, read-only captures of outer locals (borrowed by sortBy/update, saved by Heap.by with Copy snapshots and owned moves); `sortBy` is a stable sort whose closure says whether `a` goes before `b`, including `a.totalCmp(b) == .Less`; `Map[K, int/bool/byte].update` for supported keys starts a missing key at `init` and then applies the closure; first-class stored/returned/passed-by-name closure values remain U0001; local and captured-name shadowing follow the separate rules below |
| Comparison protocols | Explicit `Eq`/`Ord` on non-generic structs and enums, checked `eq`/`cmp` signatures, comparison operators, generic Eq/Ord function bounds and stable `Vec[T].sort()` for user Ord; `Self` in method parameter, result and local type annotations; builtin Ordering has `.Less`, `.Equal`, `.Greater`, equality, match and display; generic protocol declarations remain U0001 |
| User interfaces | Nominal method sets on non-generic structs/enums, concrete Box erasure to `Box[I]` or capability-qualified dynamic Box, independent Send/Sync proofs and one-way capability erasure, readonly/inout/sink dynamic self, owned/inout arguments, borrowed/Box/Result returns, Vec/Optional/Map composition, container clone/drop, qualified public modules and ordinary generic `T: I` function bounds; complete capability identity and retained invariant boundaries are described under dyncaps80 |
| Scoped threads | scope-owned thread records, named-function spawn, inferred linear Join, structural Send/Sync, scope-pinned borrowed arguments and whole output statement locking; the detailed retained thread boundaries are listed under threads78 |
| Channels | Bounded `Channel[T]{cap: n}`, shared-handle clone, owned send/recv, idempotent close, inferred `SendError[T].Closed(value)` and FIFO queue cleanup; payloads must be Send and carry no borrows; detailed safety and Unit boundaries are listed under channels79 |
| Results | User-function `T ! E` and complete Results from the ten supported fallible standard calls; contextual `ok(value)`/`err(error)`, implicit success wrapping, `try`, terminating `catch name { ... }`/`catch _ { ... }`; standard Error/Utf8Error and supported owned String/Vec/Map/Set/struct payloads, with cleanup on propagation |
| Optionals | `?T` for int/byte/bool/String/named types/flat tuples including String; some/none/wrapping, tag queries, lazy coalesce and terminating fallbacks; if-let borrows an existing owned payload or moves a temporary payload; while-let supports temporary owning Optional values; nested match shares the enum/Result pattern checker |
| Read-only slices | Supported element slices, including owned structs and flat tuples such as (String, int); range slices `v[a..b]` of vectors, slices and `os.args()` (also bound to locals); Vec-to-slice borrowing (also an annotated local `let s: []T = v` that keeps `v` borrowed while `s` is used), `s.toVec()` for Copy elements, read-only traversal and indexed access; direct owned-struct slice parameters support inferred aliases and alias chains, while persistent String-element aliases remain U0001 |
| Mutable iteration | `for x in &v`, `for i, x in &v` over a `var`/`inout` Vec and `for k, n in &m` over a Map (values only): the variable is an `&inout T` into the storage for Copy and owned elements, written with `*x = ...`, `x.f = ...`, `x.push(...)` or reborrowed with `bump(&x)`; Copy elements also read without `*` in arithmetic, comparisons, arguments, range bounds and `return`; the loop owns the whole collection for its body (any use of it is E0102); `let`/by-value/`&T`/slice owners are E0014/E0101, sets E0103; a field, call or literal owner and iterating through an `&inout` reference are U0001 as in stage0; `*x` also reads read-only `for` variables |
| Text slices | `s[start..end]` on str/String with int bounds and P-INDEX/P-STR-BOUNDARY checks; views of owned values may be bound locally while their owner stays unchanged; escaping the owner scope remains rejected |
| Standard calls | `take(&place)` for String/Vec places; `os.args()`, `os.exit(code)` and static `os.host()`; `io.readAll`, `io.readLine` (`Result[?String, io.Error]`, `none` at end of input), `fs.readText`, `fs.writeNewText`, `fs.writeText`, `String.fromUtf8`, `os.env`, `fs.tempDir/removeFile/removeDir/sameFile` and `process.run` return full typed Results, supporting saved values, return, try and named/discard catch; `io.readLine` and `fs.writeText` are the two additions of batch stdlib66 |
| Locals | `let`/`var`, inferred or explicit types, assignment and arithmetic compound assignment; active locals cannot be shadowed |
| Control flow | if/else-if/else, if-let and supported while-let; shared user-enum/standard-Error/Optional/Result match expressions/statements with nested payload patterns, plus scalar wildcard/bind; while/loop; int/byte half-open range for; one/two-binding read-only Vec/slice/args traversal and two-binding Map traversal; fresh per-iteration owning payloads, break/continue/return cleanup and return-path checks |
| Expressions | Parentheses, signed unary minus, boolean not, checked fixed-width integer arithmetic, wrapping arithmetic, bit operations/shifts, contextual integer arithmetic, equality/order, short-circuit boolean operators |
| Builtins | `print`/`println`/`eprintln` with one argument as direct statements including decimal byte output (`println()`/`eprintln()` with no argument print an empty line; `print()` and two arguments are E0012), `assert(cond)` and `assert(cond, message)` (the message is evaluated only when the condition fails, any printable value), `panic(message)` (exactly one argument, never returns, P-PANIC), explicit `T(x)` conversions and `T.wrap(x)` for every integer type, `T.min`/`T.max`, checked `abs` on signed types, identity `abs` on unsigned types and matching-integer `min`/`max`; user functions take precedence over assert/abs/min/max preludes |
| Ownership | Consuming bindings/assignment/construction/returns and sink calls; moved-value checking, read-only parameters/aliases, argument staging, indexed-receiver exclusive access and root-based receiver protection |
| Runtime behavior | Checked arithmetic/panic/output, ordered evaluation, moved-source zeroing and cleanup on scope/statement/control-flow exits |

Value-returning functions require an explicit return. Direct calls, method
calls, `try` and `catch` may be expression statements; a Result-valued call
must be handled or explicitly discarded with `let _ = ...`. Plain unit-returning
functions allow `return` or `return ()`. The parser bounds syntactic nesting
at 128 and expression lowering at 256; exceeding either returns `U0001`.

Aggregate fields may hold int, byte, bool, String, supported vectors/Maps/Sets,
Deque/Heap values, user enums, standard Error/Utf8Error values or nested structs.
Optional/Tuple/Result fields retain their separately documented layout boundaries. Borrowed `str` fields are rejected with E0301;
unit fields remain outside this subset. Struct equality/printing/clone and enum ordering are
rejected consistently with stage0. Explicit constructor fields are evaluated
in source order. Bare enum cases use annotation/parameter/return/field/
assignment/RHS comparison context.

### Public system calls and String slices

The seven new calls share the [public standard-library contract](../docs/stdlib_contract.md)
with stage0. Their runtime behavior is the same in both frontends. Supported
fallible calls produce ordinary typed Results with the corresponding nominal
standard error type; their successful payload and argument ownership are unchanged.

| Call | Successful value and ownership |
| --- | --- |
| `os.env(name, fallback)` | Independent owned String; missing variables copy fallback, while a present empty value remains empty |
| `os.host()` | Static `str` identifying compilation architecture and OS; no allocation |
| `fs.tempDir(parent, prefix)` | Owned path of a newly created unique directory under the explicit parent; dropping the String does not remove the directory |
| `fs.removeFile(path)` | Unit after removing one file directory entry; never recursive |
| `fs.removeDir(path)` | Unit after removing an empty directory; never recursively deletes contents |
| `fs.sameFile(first, second)` | Bool from native file identity, following links; missing paths yield false under the contract's ordered lookup |
| `process.run(program, args, stderrOnly)` | Int after a synchronous explicit-path launch and wait; args is a borrowed `[]String` without argv[0] |

Arguments are borrowed, not consumed, and evaluated left to right. Earlier
argument owners stay protected through later argument evaluation and the call.
Temporary program strings and argument vectors are released on success,
failure and early propagation. `process.run` distinguishes launch/wait errors
from an ordinary nonzero child exit; POSIX signals are successful results with
a negative signal number. `stderrOnly` selects inherited stdout/stderr or
both output streams directed to parent stderr. There is no shell, output
capture, timeout or environment override in this API.

Fallible results may be saved, explicitly discarded, returned, propagated with
`try`, or handled with `catch e { ... }` / `catch _ { ... }`. A catch handler must
terminate with return, loop control or another accepted terminating path;
fallthrough is E0601. The immutable error binding is local to the handler and
cannot shadow an existing binding. Error types do not implicitly convert across
standard modules. General user-function Results retain their existing support.

`[]String` parameters borrow an existing `Vec[String]` or supported temporary
vector. Read-only iteration, indexed text inspection, output, ordinary
borrowed calls and explicit `.clone()` are supported without moving an
element. Returning an indexed String as an owner is E0404; implicitly returning
it as `str` is E0001. An explicit text slice can return a view with the
corresponding `of` source. Persistent inferred aliases of String elements
remain U0001. The owner and each temporary stay alive for the full use.

### Range and vector loops

Batch 31 local and three-platform native acceptance have passed.
`for i in start..end` accepts matching `int` or `byte` bounds, with contextual
integer literals. Both bounds are evaluated once, left to right, before the
loop binding exists. The lower value is captured before upper-bound side
effects. The range is half-open: an equal or descending pair executes no
iterations. The binding is read-only, and `continue` still advances it.
Finite loops retain a possible zero-iteration path in return and ownership
analysis, even when their body always returns.

`for item in items` and `for index, item in items` accept the existing Vec and
read-only slice types, including locals, ordinary/inout parameters, fields and
temporary vectors. `os.args()` is a static []str and supports both forms.
The index is a read-only int; `_` can discard either binding. Copy elements
are copied; owned String/struct/tuple elements and the inner Vec[int] of a
Vec[Vec[int]] are read-only views. The iterable
is not consumed; its root remains borrowed throughout nested loops and calls.
An otherwise permitted mutation, move, `take` or inout access to that root
fails with E0102. Reads and nested read-only traversal remain allowed, and
the loop releases its borrow when it ends.

Headers run before entering the new loop's control context. A `break` or
`continue` inside a terminating header `catch` targets an enclosing loop.
Owned header temporaries survive `continue` in the new loop's body and are
cleaned when that loop completes or breaks; an enclosing jump, return or
propagation also cleans the temporaries whose scope it exits.

Mutable traversal (`in &items`) was added by mutiter68; Set traversal follows
the key rules below, extended to str by mapviews75. Two bindings use `for i, item in items`, without
parentheses. A range with two bindings is invalid syntax (E0020); an existing
non-iterable scalar name is E0001. Collection mutation/move remains E0102,
and writing either loop binding is E0014.

The earlier batch31 migrations were these four loops; batch42 additionally
uses indexed traversal in `types.declaredIn`:

| Source function | Migration |
| --- | --- |
| [`lexer_test.detachedFailure`](lexer_test.yv) | `0..32` builds the owned token text before an escaping diagnostic |
| [`lexer_test.main`](lexer_test.yv) | `0..512` builds the leading-zero integer input |
| [`lexer_test.main`](lexer_test.yv) | `0..16` repeats owned diagnostic creation and the existing code/message/position assertions |
| [`parser.store`](parser.yv) | Read-only Copy Vec traversal appends child IDs to the shared list pool |

The migrations preserve the original input strings, loop bodies and assertions;
`parser.store` replaces the indexed element read with the copied loop binding.

### Read-only Map loops

`for key, value in map` accepts every admitted Map key and value type.
Both bindings are required; `_` may discard either. Iteration follows insertion
order, skips removed entries and visits a reinserted key at its new position.
A String key is a borrowed read-only `&String`; integer and str keys are Copy
values, with str retaining its text sources. A Copy value is a read-only local copy,
and an owned value (String, Vec, Set, Map, struct, enum, tuple) is a read-only
view of the stored value, like the elements of a Vec, so it is never moved or
dropped by the loop. For String keys, `key.clone()` creates an independent
owner and `let _ = key` reads without moving or dropping it; an inferred
persistent String-key alias retains its existing U0001 boundary.

The Map or named field's owner stays frozen for the loop. Queries, cloning and
nested read-only traversal are allowed; mutation, movement or inout access to
the Map fails with E0102. Key assignment/modifying methods/take are E0103;
moving a borrowed String key into an owner, return or Vec is E0404. Supplying `&key` to
an inout String parameter is E0404, and to another inout type is E0001.
Value assignment remains E0014.

A whole temporary Map lives through the loop and is cleaned on completion,
break, return or propagation. Iterating a Map field of a temporary structure
is E0305, matching stage0; a Map reached through a reference (an element of a
`Vec[Map[...]]` loop, a `&` parameter) can be iterated. Local views produced by
`key.trim()` on String keys may be used inside the iteration; the existing
restrictions on escaping those entry-backed views remain. A str key already
points into its independent text owner and may escape the Map when that owner
outlives the destination. Mutable value iteration is provided by mutiter68;
borrow-carrying Map values remain outside the subset.

### Owned Map values

`Map[K, V]` with any supported key accepts `V` of any Copy scalar and of String, Vec, Set,
Map, named struct or enum and flat tuple types, with the Copy-versus-owned
split used everywhere else. A value that carries a borrow (`str`, slices,
`Ref`) is U0001 ("Map values that carry borrows"), as is a value type outside
that list.

`set(key, value)` consumes owned arguments, copies Copy keys, and drops the value it replaces.
`get(key)` returns `?&V` and `getMut(key)` returns `?&inout V`; both are
consumed by `if let`, and the map stays borrowed while the binding is live
(E0102 for a conflicting use). `getCopy` is for Copy values only (owned values
are E0404). `remove(key)` returns the owned value as `?V`. `clone` clones the
values recursively and `drop` releases every owned live key and value. Moving a
variable into `set` zeroes the source (E0402 if it is used afterwards). The C
helpers for the legacy int/bool/byte maps keep their names and bodies, so the
emitted C for previously accepted programs is byte-identical; owned value types
get helpers named after the interned element type.

`Map.update` is still limited to int, bool and byte values. Nonempty Map
literals and borrowed str keys are provided by mapviews75 below.

### Set iteration

`for x in set` visits the keys in insertion order. A String element is a
read-only `&String`: it can be read, compared and cloned, but moving it is
E0404. Integer and str elements are Copy values; str retains the original text
sources. Modifying the set inside the loop is E0102. A Set takes
exactly one binding (two is E0001) and `for x in &set` is E0103, as in stage0.
A Set held in a Map value or a `Vec[Set[String]]` element can be iterated the
same way. Keys other than the admitted String, str, integer and Id kinds retain
their separately documented boundaries.

### String sets

`Set[String]` is a distinct owned language type. Locals can use `[]`, `[:]` or
`Set[String]{}`; fields accept `[]` as a constant default. Stage0 rejects `[:]`
as a Set field default, and the subset preserves that distinction. Nonempty
vector literals cannot initialize a Set.

Supported methods are `add`, `remove`, `has`, `len` and `clone`. `add` consumes
the owned String key and returns unit. A duplicate insertion drops the incoming
key and keeps the original. Text queries accept str or String; `remove` returns
bool and drops the stored key only when present. Clones own independent keys.
Locals, fields, parameters, returns and either Result payload can contain Sets;
ordinary scope and early-exit cleanup releases their keys and storage.

The C representation reuses `Map[String, bool]` helpers with a hidden true value,
while type checking keeps Set and Map distinct. Writable receivers retain the
existing reservation rules during argument evaluation. A read-only query whose
argument modifies or moves its own receiver remains U0001. Integer keys were
added by intkeys67, borrowed str keys by mapviews75 and Id keys by arenaid76. `take`, bool keys
and Set-valued Optional payloads retain their existing boundaries. Set
iteration follows the rules above.

### Integer keys (batch intkeys67)

`Map[K, V]` and `Set[K]` accept `int`/`i64`, `i8`, `i16`, `i32`, `byte`/`u8`, `u16`,
`u32` and `u64` keys. The key kind is part of the Map type (`Type.key`, parsed into
`TypeRef.key` by `model.keyCode`; a Set keeps it as its element kind), so
`Map[int, V]` and `Map[String, V]` are different types and `m.has("a")` on an
integer Map is E0001, like a `Map[i32, V]` queried with an `int` variable.
Queries and insertions are typed by the key (literals take the key's type).
Integers are stored as `int64_t` whatever their width and hashed with
`yv_hash_u64`; the generated helpers carry an `i_` prefix (`sh_map_find_i_int`,
`sh_ment_i_bool` for sets, ...) next to the String-keyed ones, which are
unchanged byte for byte. There is no key allocation, so insertion, `remove`,
drop and clone never touch a key. `for k, v in m` and `for x in s` bind the key
as a Copy local of the key type; assigning to it is E0103 and iteration order is
insertion order, as for String keys. Floats are E0501 (like stage0), and so are
tuple, `Vec`, `Option` and other container keys. Borrowed str keys were added
by mapviews75 and Id keys by arenaid76. Bool keys remain U0001; other named
types that cannot be keys report E0501. Generic key parameters are checked after
substitution and may resolve to any admitted key type.

U0001 messages now end with the offending construct in backticks (statement,
expression, expression suffix, type, item, `std/...` module, Map value type and
every method site), so a rejected program names what to rewrite. Fixture cases
may pin this with a `message` substring that `bootstrap.py` checks on the
candidate's first diagnostic.

### Borrowed text collections and views (phase B batch 16, mapviews75)

`Map[str, V]` and `Set[str]` store borrowed text keys alongside the existing
owned String and integer key families. Keys use `yv_str` descriptors and compare
and hash by bytes. The collection owns its entry storage and owned values;
it neither allocates nor releases the text behind a str key. Cloning copies key
descriptors and recursively clones eligible values, preserving the same text
sources. String and integer helper families keep their existing representations.

| Operation | Borrowed-key behavior |
| --- | --- |
| `set`, `add`, `update` | Require a str key; save its text-owner sources with the collection |
| `has`, `get`, `getCopy`, `getMut`, `remove` | Text queries accept str or String without retaining the query |
| `clone` | Independent entry storage; the copied keys still borrow the same text |
| Read-only or mutable-value Map traversal | str keys are readonly Copy descriptors carrying the saved text sources |
| `for key in set` | Same borrowed-key rule; Set elements cannot be modified in place |
| Return containing borrowed keys | Requires an `of` source and preserves that source through the call |

```yv
fn counts(text: str) -> Map[str, int] of text {
    var result: Map[str, int] = [:]
    for word in text.fields() {
        result.update(word, 0, (n) => n + 1)
    }
    return result
}
fn main() {
    let text = "red blue red".toString()
    let words = counts(text)
    for word, count in words { println("${word}:${count}") }
}
```

Stored key loans participate in the existing lifetime and control-flow rules.
An expiring temporary or later-declared text owner is E0305; saving a nonstatic
borrowed key into a caller-owned inout collection is E0306. Writing borrowed keys through
an exclusive-reference collection descriptor retains stage0's U0001 boundary.
A live collection borrow prevents mutation of its text owner. Generic functions
such as `size[T](m: Map[str, T])` retain the key kind during instantiation.

A str key copied out by iteration borrows the text, independently of the Map
header. It can be stored in another `Vec[str]` or returned when that text owner
outlives the destination. String-key traversal still produces `&String` into
entry storage. Both forms protect the iterated collection for the loop body;
mutable Map iteration changes values only, and `for key in &set` remains E0103.

Nonempty Map literals `[key: value, ...]` obtain key and value types from a
Map context or infer them from the first pair. Entries are evaluated in source
order, key before value. Later pairs must fit the established types, including
integer widths. Nested literals receive the expected inner Map type. Repeated
keys use the same replacement and insertion-order rules as `set`.

```yv
let totals = [1: 3, 2: 5, 1: 7]
let nested: Map[String, Map[int, String]] = [
    "inner".toString(): [1: "one".toString()]
]
```

A partially built Map is registered as an owned temporary before its entries
are filled. An owned key remains tracked while its value expression executes;
if that expression propagates or returns, both the key and preceding entries
are cleaned. Successful insertion transfers their ownership and clears the
transferred temporary. Duplicate replacement runs the old value's destructor.

Read-only range slicing now accepts the element types already admitted by the
vector, including owned flat tuples such as `(String, int)`. A range of a sorted
`Vec[(String, int)]` can be indexed, sliced again and traversed without cloning
its Strings. Owned tuple elements and their projections remain borrowed from
the vector; writes through the slice are rejected. Existing owner protection,
bounds checks and Copy-only `toVec` rules remain in force.

A concrete user `inout self` method can use an indexed place, for example
`points[index()].moveBy(delta)`. The index is evaluated once and checked before
subsequent arguments. Reading the owner while computing that index is allowed;
once the element is borrowed, argument reads or mutations of the owner are
E0403. Named receivers retain their two-phase rule, which permits argument
reads before mutation. This also composes with generic-owner method instances
and existing indexed collection receiver paths. Indexed `sort` and `sortBy`,
including `groups[i].sort()` and `rows[i].items.sortBy(...)`, use the same
place acquisition and argument-conflict checks.

This batch changes only the Yavo frontend and generated helpers; the Rust
reference and runtime remain frozen. Map values carrying borrows, bool keys,
first-class closure values and explicit ordinary-function
indexed inout arguments (`f(&v[i])`) retain their existing subset boundaries.
Dynamic indexed inout methods remain E0014. Borrow-carrying collections cannot
be aggregate fields, and nonempty Map literals are not constant field defaults.

### Arena and typed identities (phase B batch 17, arenaid76)

`Arena[T]` owns values in reusable slots. `Id[T]` is a Copy identity containing
the Arena identity, slot index and generation; the complete `T` remains part of
its compile-time type. Neither requires an import. Arena is owned and cannot be
cloned. It has no implicit default: `Arena[T]{}` calls the runtime constructor
to acquire a unique identity. Id values come from `add`, not direct construction.

| Operation | Result and ownership |
| --- | --- |
| `add(value)` | Consumes T and returns `Id[T]`; the Id does not borrow the Arena |
| `remove(id)` | Returns `?T`, transfers the live value and invalidates that generation |
| `get(id)` | Returns `?&T` tied to Arena storage |
| `getMut(id)` | Returns an exclusive reference in an Optional, tied to Arena storage |
| `getCopy(id)` | Returns `?T` only for Copy T; otherwise E0404 |
| `has(id)`, `len()` | Query current membership and the number of live values |

An expired Id returns none/false. Passing an Id from a different Arena of the
same T panics `P-ARENA-ID`; Ids of different T are rejected by type checking.
Moving an Arena preserves its identity and existing Ids. Slot reuse increments
the generation, so an old Id cannot access a replacement value. Removal clears
the transferred payload. Destruction walks physical slots in reverse order,
drops only live values, then frees the slot storage; it does not use insertion
order after reuse. User Drop and early-return/try cleanup use the existing
ownership machinery.

Arena element borrows retain their sources on insertion and removal.
`get`/`getMut` additionally borrow the Arena's storage; nested reborrows retain
both the parent reference and the underlying owner. `getCopy` of a borrowed
Copy value, such as str, retains its text source without borrowing the Arena
header. Temporary or late owners report E0305, and storing nonstatic borrows in
a caller-owned inout Arena reports E0306. Borrowed insertion through an existing
exclusive-reference descriptor retains stage0's U0001 boundary.

Id does not inherit the borrow, Drop or non-Copy properties of T. It can outlive
its Arena, and recursive structures such as `Person { friends: Vec[Id[Person]] }`
do not recursively expand type properties through the Id. Id supports equality,
ordering, Vec sorting and Vec/Slice `contains`. `Map[Id[T], V]`, `Set[Id[T]]`,
nonempty Id-keyed literals and generic key parameters preserve complete key
identity. Hashing includes all three runtime identity components. Clones copy
the Id keys; keys extracted during iteration do not borrow the collection header.
The separate map-key pool and helper identities preserve existing String, str
and integer helper names and generated C.

The unchanged `run_arena_drops.yv` is now accepted and executable. `run_arena.yv`
uses scoped threads delivered in threads78 and Rc delivered in shared77.
The 40 new contracts are in `tests/arenaid76/`; final
validation and platform results are recorded in
[the delivery index](../compiler/validation/arenaid76-delivery-2026-12-03.json).

### Shared ownership and lock guards (phase B batch 18, shared77)

`Rc(value)`, `Arc(value)` and `Mutex(value)` consume an owned value into the
existing runtime header allocation. Rc and Arc need no import; Mutex and Guard
require `use std/sync` in the source file using their built-in names. All four
types preserve their complete element type and are non-Copy. Shared payloads
cannot contain borrowed views. Unit annotations are allowed, but a unit value
cannot be constructed into a shared allocation.

| Type | Access | Cleanup and cloning |
| --- | --- | --- |
| `Rc[T]` | Read-only field, index and method projection | Non-atomic retain/release; last release drops T and frees the header |
| `Arc[T]` | Read-only projection, including `Arc[Mutex[T]]` lock access | Atomic retain/release; last release drops T and frees the header |
| `Mutex[T]` | `lock()` and `tryLock()`; no direct payload projection | Drops T and destroys the lock; no handle clone |
| `Guard[T]` | Writable owned projection; borrowed parameters and borrowed pattern/loop aliases remain read-only | Unlocks without dropping T; the guard itself is not cloneable |

Rc/Arc `.clone()` retains the same allocation and does not require T to be
cloneable. For payloads supporting the built-in clone operation, `g.clone()`
transparently clones T without duplicating the guard; ordinary payload methods
retain their dispatch semantics. A guard extracted by `if let` from a temporary
`tryLock()` result is owned and can mutate its payload. Typed lifecycle helpers
include both pointer kind and element identity, and recursive nominal types
cross shared pointers without requiring a by-value recursive layout.

`with g = m.lock() { ... }` owns the guard for the block. Normal block exit,
return, `try`, break and continue release any guard still owned by the block.
An ordinary named Guard local
also holds the lock until its lexical cleanup; last use does not unlock it.
`let _ = m.lock()` discards it immediately. Moving a guard to a sink parameter
transfers the unlock obligation. Locking twice on the same thread panics with
`P-LOCK-REENTRANT`; `tryLock()` returns none under any contention, including
contention from that thread.

Guard values retain the Mutex storage owner's borrow source through containing
pointer handles or aggregate fields, without retaining another reference count.
Projections add the guard's protection lifetime. Views stored outside a `with` block report
E0703. A move conflicting with a later Guard use reports E0102. Frozen stage0
also accepts an unsafe corner where a mutex owner is moved after the guard's
last use even though unlock still happens at lexical cleanup. This subset
keeps those owner moves/replacements at U0001 until the guard is released;
check-only contracts record the oracle difference without executing that path.

Built-in shared types retain stage0's generic inference limits: explicit type
arguments work, but inference does not descend through a shared wrapper or
peek through its constructors and field/index projections. Generic nominal
types named Rc or Guard retain their existing lookup precedence. Read-only
`&Struct{...}` arguments materialize an owner until statement cleanup; storing
the resulting temporary reference reports E0305.

The unchanged `run_sync_local`, T-P4p, T-P6p, T-V5 and T-GP5 originals and their
historical copies are the complete-program targets. Contracts are in
`tests/shared77/`; frozen source identities, final validation and platform
results are recorded in
[the delivery index](../compiler/validation/shared77-delivery-2026-12-04.json).
Rust stage0 and the runtime remain unchanged. Scoped threads are delivered in
threads78, Channel in channels79 and dynamic Send/Sync capabilities in dyncaps80 below.

### Scoped threads and structural capabilities (phase B batch 19, threads78)

`scope { ... }` owns every thread record created by `spawn function(args)` in
its body. Named ordinary and generic functions, including exported module
functions, use the existing call argument evaluation and instantiation rules.
Arguments are evaluated once, from left to right, before allocating the typed
argument package and launching its worker. Sink arguments transfer ownership
into the worker; ordinary arguments borrow their owners. An early `try` exit
while evaluating a later argument cleans earlier temporaries.

The hidden scope owner is declared before body locals. Normal completion,
return, `try`, break and continue clean those locals, wait for all remaining
workers, drop unclaimed results and release every record before outer borrowed
owners are destroyed. The existing runtime first waits for all workers, then
drops unclaimed results in spawn order. A directly bound inferred Join supports
one `join()` call: it waits and transfers the result, with E0402 on a second use.
The record remains owned by Scope after its result is taken. Join annotations,
explicit generic spawn arguments,
moving an existing Join, and indirect/grouped/temporary join receivers retain
the frozen stage0 U0001 boundaries.

| Boundary | Capability or lifetime requirement |
| --- | --- |
| Sink arguments | Send, preserving actual sources of any admitted borrowed contents |
| Ordinary arguments | Sync, with borrowed owners declared before the receiving scope |
| Results | Send and no borrowed contents |
| `Id[T]` | Send and Sync independently of its phantom T |
| `Arc[T]` | T must be both Send and Sync |
| `Mutex[T]` | T must be Send |
| Slice and read-only reference | The referenced element must be Sync |
| Rc, Guard, Join and Scope | Neither Send nor Sync |

Containers, tuples, results and nominal fields recursively preserve the relevant
capability; Map/Set checks use full key and value identity. Recursive nominal
proofs track complete Type and capability together. Heap comparator environments
remain U0001 when crossing a thread boundary, including nested Heap values.
Mutable-reference arguments retain the frozen pre-capability U0001 check.
Borrowed aggregate fields remain forbidden by their existing type rules;
read-only references cannot be used to recover or move an exclusive reference.
Generic Send/Sync bounds, Atomic and arbitrary method/closure/function-value
spawn remain outside this increment. Channel and dynamic interface capability
suffixes, deferred by threads78, are delivered by channels79 and dyncaps80 below.

Spawn loans are stored on the hidden scope owner and stay live until that
scope ends, including after an explicit `join()`, across branches and through
loop replay. Conflicting moves or writes report E0102. Temporary owners and
owners declared inside the receiving scope report E0705. Copy descriptors and
owned containers of borrowed text retain their actual text sources; moving a
`Vec[str]` into a worker does not pin the moved vector slot itself.

Programs containing spawn evaluate every output operand before acquiring
`yv_out_lock`, then hold the lock for the complete print/println/eprintln
statement. User code in output operands can spawn, join or print without being
executed under that lock. Programs without spawn retain their previous C output.
Scopes inside lifted callbacks use the same rules: the callback inherits the
program's output locking mode, and its worker helpers are emitted before callback
definitions. Both synchronous sortBy and saved Heap comparators can contain
their own scope and named-function spawn.

The complete `run_collections` original also exposed a saved Heap capture
false positive after its former scope blocker was removed. A top-level local
binding now hides an outer name only after its initializer finishes; later
references use the local and do not move an unrelated outer owned value into
the Heap. An actual outer capture used before that declaration or in its
initializer retains the frozen E0011 redeclaration error. General sortBy/update
capture-name shadowing and unproven nested rebinding keep their prior boundary.

Contracts are in `tests/threads78/`. The original complete-program targets include
`run_threads`, `run_arena`, `run_arena_resources`, `run_arena_sync`,
`run_collections`, the Arena module graph and the frozen T06 programs.
Source identities, final Core, original execution and platform results are in
[the delivery index](../compiler/validation/threads78-delivery-2026-12-04.json).
Rust stage0 and the runtime remain unchanged.

### Bounded channels and owned payloads (phase B batch 20, channels79)

`Channel[T]{cap: n}` constructs a reference-counted bounded queue using the
unchanged `yv_chan` runtime. The capacity expression is evaluated once and must
be int; missing, repeated or unknown fields are E0001. Nonpositive capacity and
allocation-size overflow retain the runtime panic and original source position.
Channel is a non-Copy owning handle, and `clone()` retains the same queue without
requiring T to be cloneable. Dropping a handle does not implicitly close it.

| Operation | Result and ownership |
| --- | --- |
| `ch.send(value)` | Consumes T and returns `() ! SendError[T]`; waits while full and open. Success transfers the payload to the queue; failure transfers it to `Closed(value)`. |
| `ch.recv()` | Returns `?T`; waits while empty and open. A successful receive moves the complete payload out of the queue into `some`. |
| `ch.close()` | Returns unit, is idempotent and wakes both sender and receiver waiters. Already queued values remain available in FIFO order; closed and empty returns none. |
| Last-handle drop | Drops the remaining queued values in FIFO order, then releases the buffer, synchronization objects and header. |

The methods borrow the handle and support ordinary let bindings, reference
parameters, indexed handles and transparent `Arc[Channel[T]]` access. Cloning
an Arc receiver retains the Arc itself, following the existing shared-handle
rule. Saved callbacks can use Channel and retain their established capture and
thread rules. The complete original `run_channels` and both frozen T10 worker
programs are accepted; their source bytes are unchanged.

Send evaluates the receiver before its owned argument, snapshots the borrowed
queue pointer, and holds the receiver's source roots throughout argument
evaluation. It does not add a hidden retain. Four check-only fixtures cover
moving a direct or Arc owner, replacing an owner, and consuming the enclosing
indexed container from that argument. Frozen stage0 accepts these sources but
can use a freed receiver; selfhost rejects them with U0001. Existing explicit
borrow and exclusive-reference conflicts retain E0102 and E0403.

On success or closed failure, the moved send temporary is zeroed after its bytes
have been transferred. A receive fills the Optional payload and then its presence
tag; the old queue slot is no longer an owner. Temporary receivers, argument try
exits, discarded Results/Optionals, matched errors, nested owning payloads and
scope exits use the existing cleanup machinery. The typed queue drop callback
uses the complete payload identity, including generic and recursive types.

`SendError[T]` is synthesized only when a send needs it. It is an ordinary Named
enum with one `Closed` variant (tag 0) and one complete T field (`value`, field 0).
Synthetic metadata has no user declaration; dedicated name/index accessors avoid
reading negative source tokens. Adding an error type invalidates the type revision
and finishes late concrete layouts, preserving the ordinary pattern, drop and
container-clone generation paths. `Vec` of inferred errors can clone when its
payload can clone; a direct error `.clone()` retains the frozen E0010 boundary.

Channel requires a file-local `std/sync` import. A payload carrying borrowed text,
references, slices or nested borrows is E0704, even when a particular value could
refer to static storage. Construction requires T:Send (E0701 otherwise); both
Channel Send and Sync depend on that same payload Send proof. The full identity
of `Id[T]` is preserved while its phantom child remains a capability leaf.
Nested Heap payloads retain U0001 because their saved comparator owns erased
captures. Explicit `SendError[T]` annotations and cloning the send Result also
retain frozen U0001 boundaries.

Unit lowering keeps its narrow reference boundary: `send(())` is E0001;
unit-returning send arguments and `Channel[()].recv()` are U0001 because frozen
stage0 accepts their checks but emits invalid void C. Those invalid generated
programs and the four unsafe receiver programs are never executed as oracles.

The 64 contracts are in `tests/channels79/`: 22 run, 3 panic, 30 reject,
3 shared unsupported and 6 safety/backend boundaries. Concurrent close contracts
use ready-channel handshakes and process deadlines without sleeps; they do not
claim to observe entry into a condition-variable wait. Final Core, source hashes,
the 11 original paths and 15 executions per compiler, allocation checks and
platform results are recorded in
[the delivery index](../compiler/validation/channels79-delivery-2026-12-04.json).
Rust stage0 and the runtime remain unchanged. The planned
[dynamic interface capabilities](../docs/channels79-next-dyncaps.md) follow-up
is delivered by dyncaps80 below.

### Dynamic interface capabilities (phase B batch 21, dyncaps80)

`Box[I]`, `Box[I + Send]`, `Box[I + Sync]` and `Box[I + Send + Sync]` are four
complete types. Suffix order and repeated flags normalize to the same identity;
descriptions print Send before Sync. The interface remains nominal, including
different public interfaces with the same name in different modules. Capability
suffixes do not themselves require a `std/sync` import.

The parser retains suffix tokens on the complete child TypeRef. Resolution first
checks that the Box child is a non-applied interface, then accepts only Send and
Sync. `Type.decl` remains the interface declaration index; `Type.caps` records
independent Send=1 and Sync=2 bits. Type equality, generic instances, anonymous
container slots, Id phantom types and inferred SendError payloads retain both
parts. All four Dyn variants share the existing C descriptor and interface
vtable; zero-capability source keeps its previous generated C. Distinct Optional,
Result and generic instances still have their own wrapper identities and names.

| Dynamic T | T:Send | T:Sync | Arc[T]:Send / Sync | Mutex[T], Channel[T]:Send / Sync |
| --- | --- | --- | --- | --- |
| `Box[I]` | no | no | no / no | no / no |
| `Box[I + Send]` | yes | no | no / no | yes / yes |
| `Box[I + Sync]` | no | yes | no / no | no / no |
| `Box[I + Send + Sync]` | yes | yes | yes / yes | yes / yes |

Concrete `Box[T]` erasure first requires T's explicit implementation of I. When
capabilities are requested, a nested Heap retains U0001 for its erased comparator
environment; otherwise Send is checked before Sync, producing E0701 or E0702
when the corresponding proof is absent. The operand is evaluated once, and its
owning pointer is transferred to the existing concrete vtable without changing
runtime layout. Recursive capability visits distinguish the complete type and
the requested capability. `Id[T]` retains full phantom identity while remaining
a Send/Sync leaf independent of T.

An existing dynamic value may erase capabilities only within the same interface:
the requested set must be a subset of the source set. This changes its static
type without allocating, retaining or duplicating ownership. Adding a capability,
swapping Send for Sync or changing the interface remains E0001. Assignment,
ordinary/sink arguments, returns and supported implicit Optional or successful
Result wrapping use this fit; explicit `some(...)` retains exact payload typing.
Container and reference types remain invariant: no Vec, Map, Optional, Ref or Arc
conversion follows merely from an allowed conversion of their elements.

Ordinary inout arguments also require exact complete types. An interface method's
`inout self` accepts capability variants of that same interface because it mutates
the erased object through the vtable, not the owning descriptor. Readonly and
sink receiver projection preserve the original place, source loans and consumption
restrictions. Existing borrowed-result lifetimes, moved-value diagnostics,
dynamic indexed inout rejection and drop-aware container-clone limits remain.
The same actual vtable releases the object exactly once after movement, implicit
wrapping, channel transfer, early return or thread cleanup.

The ordinary `tests/dyncaps80/` contract has 63 cases: 21 run, 39 reject and
3 shared U0001 cases. The retained shared boundaries cover a direct borrow
expression used for dynamic argument conversion, container clone when an
interface implementation has user Drop, and nested Heap capability erasure.
Generic Send/Sync bounds and the other separately documented thread and
interface restrictions are not widened by these suffixes.

Two additional hashed sources live in
[tests/reference-backend-gaps.json](tests/reference-backend-gaps.json), outside
those 63 ordinary dual-oracle contracts. Frozen stage0 accepts both sources but
its C backend collides on Optional capability wrappers (`yv_opt_Dyn_Read`) and
generic function specializations (`yv_fn_wrap__Dyn_Read`).
[reference_backend_gaps.py](reference_backend_gaps.py) requires both frontends to
accept the exact sources, verifies the reference C emission and declared C-name
failure, and never executes a reference artifact. Selfhost's complete type slots
avoid those collisions; its Debug and Release programs must match independently
specified stdout and empty stderr with allocation checking. Native's
[subset_core.py](../tools/ci/subset_core.py) invokes this separate gate after the
ordinary corpus sweep and calibration. These backend gaps do not become artificial
U0001 language restrictions or successful reference executions.

On macOS, the pinned Zig can leave a zero-byte output placeholder after the
expected C error. The gate records its size and accepts only a missing output or
an empty regular file; any nonempty output still fails. Exit 4, the declared C
collision, matching emitted C and the prohibition on reference execution remain
required. The observed CI artifacts and empty/nonempty output controls are
retained in the delivery evidence.

Rust stage0 and runtime are unchanged. Final source, compiler, original-program,
fixed-point and platform evidence is recorded in the
[delivery index](../compiler/validation/dyncaps80-delivery-2026-12-04.json).
The planned [native build/run frontend JSON increment](../docs/dyncaps80-next-driver.md)
is delivered by driverjson81; its current stream and status contract is documented
in the CLI section above.

### Methods of generic structs (phase B batch 15, genericmethods74)

Ordinary methods of a generic struct are instantiated from the concrete
receiver. `Stack[int]` and `Stack[String]` share their source declaration and
receive separate concrete signatures and bodies. The method environment binds
the owner's type parameters, `Self`, and the bare owner name; parameter and
return types, local annotations and constructors all use that same instance.
Repeated and recursive calls reuse the existing function instance. Methods of
an exported `pub` type are callable across modules without marking each method
`pub` separately.

```yv
struct Stack[T] {
    items: Vec[T]
    fn push(inout self, value: sink T) { self.items.push(value) }
    fn pop(inout self) -> ?T { return self.items.pop() }
    fn size(self) -> int { return self.items.len() }
}
fn main() {
    var words = Stack[String]{items: []}
    words.push("hello".toString())
    println(words.pop() ?? "empty".toString())
}
```

Methods retain the existing receiver modes: read-only `self`, writable
`inout self`, and consuming `sink self`. Argument ownership and borrowed returns
such as `str of self` use the concrete signature. Methods can be called from
generic functions, on fields and boxed values, and in chains whose intermediate
result is another concrete instance. Computed receivers are evaluated once;
owned temporaries support read-only and sink methods, while an inout method on
an owned temporary is E0014. A call returning `&inout T` may supply a writable
receiver while retaining its original borrow sources. Concrete indexed inout
user-method receivers were added by mapviews75; dynamic indexed inout remains
E0014.

A generic owner's methods are checked only when instantiated. This also keeps
unused declarations without self as templates: their bodies are not type-checked
or emitted. A read-only method that returns a field of type T can therefore work
for a Copy instance and report E0401 when called for an owned instance that
would move the field out of borrowed self. Declaration-level errors, such as
duplicate methods or an undeclared Drop method, still apply to unused templates.
The extra type information used to select a method does not broaden generic
function argument inference; explicitly applied constructors and user-method
results retain the frozen stage0 `peek_ty` boundary.

Methods with their own type parameters, generic enums/interfaces, static calls
on generic owners, and generic structs declaring Drop/Eq/Ord/interface protocols
remain U0001. Declaring an unused static method does not make its template
callable. A generic struct may still contain an ordinary Drop type or constrain
its parameters with Copy, Eq, Ord or an interface; these use the existing
concrete capabilities and bounds.

The compact contract in `tests/genericmethods74/` contains twenty entries:
nine run, eight reject and three shared unsupported, bringing the manifest to
1,911 entries. The generic-owner protocol contract uses an empty marker
interface to isolate the unsupported declaration; every error in the three
shared-unsupported contracts is U0001. The candidate matches all twenty
contracts against frozen stage0. The three target originals—`compiler/tests/modules/basic/main.yv`,
`compiler/tests/p0/run_generics.yv`, and
`experiments/coldstart-2026-11-19/programs/T09.yv`—also match stage0 when run
with allocation checks. In the 622-original comparison, all 336 previously
accepted originals emit byte-for-byte unchanged C, and three additional
originals are accepted. These are original-program checks, not new cold-start
subject measurements.

### Deque and saved Heap comparators (phase B batch 14, collections73)

`use std/collections` enables `Deque[T]` and `Heap[T]` for supported non-unit
element types. Both own their stored elements and compose with existing generic
functions, fields, Box projections and collection ownership. Elements may carry
borrows; their sources travel through insertion, pop and returned collections.

| Collection | Construction | Operations | Ownership |
| --- | --- | --- | --- |
| `Deque[T]` | `Deque[T]{}` | `pushFront`, `pushBack`, `popFront`, `popBack`, `len`, `clone` | Push consumes T; pop transfers T in `?T`; clone recursively copies eligible elements |
| `Heap[T]` | `Heap[T].by((a, b) => ...)` | `push`, `pop`, `len` | Push consumes T; pop transfers T in `?T`; Heap has no clone operation |

Deque uses the existing ring-buffer runtime: front removal advances the logical
head, and growth preserves logical order across wraparound. Its drop helper
visits live elements in reverse logical order, then releases storage. Clone
walks logical order into independent storage. Deque constructor fields are
E0001. Runtime capacity helpers do not add public methods: `q.reserve(...)`
remains U0001. Neither collection has a language default for `take(&collection)`
(E0405); internal zeroed moved values are only lifecycle representations.

Heap comparison closures accept typed or untyped parameters, expression or block
bodies, and calls through the ordinary expression checker. Parameters and
captures are read-only inside the callback. The closure returns bool: true means
the first element goes before the second; T need not implement Ord.

Unlike the synchronous callbacks of `sortBy` and `Map.update`, `Heap.by` stores
its environment for the lifetime of the Heap. Copy captures are snapshots;
owned captures move into the saved environment at construction. Later use of a
moved capture is E0402, moving a read-only owned parameter into the environment
is E0401, callback mutation is E0014, and callback consumption of an owned
capture is E0401. A saved capture whose type carries any borrow is E0307,
including str, Vec[str] or a reference even when the borrow refers to static
text. This restriction concerns captures; Heap[str] elements remain supported.

Heap destruction drops the current physical element array in reverse order,
releases that storage, then drops captures in reverse order and releases the
environment. A partially constructed Heap is a tracked owned temporary: if a
later argument or tuple component exits through try/return, its environment is
cleaned exactly once. Whole-Heap moves transfer both elements and environment.

```yv
use std/collections
fn main() {
    let context = "saved".toString()
    var heap = Heap[String].by((a, b) => a.len() + context.len() < b.len() + context.len())
    var queue = Deque[String]{}
    queue.pushBack("work".toString())
    if let word = queue.popFront() { heap.push(word) }
    println(heap.pop() ?? "empty".toString())
}
```

Writable named and field receivers retain two-phase argument rules, including
`q.pushBack(q.len())` and `h.push(h.len())`. A collection located in a Vec element
can use its modifying methods: the index is evaluated once and the enclosing
Vec is protected during argument evaluation. An explicit call returning
`&inout Deque[T]` or `&inout Heap[T]` can be used directly as a receiver; that
reference is materialized once and retains its original owner sources. The same
receiver path supports returned exclusive String and integer-key Map references
for push, set and update. A temporary receiver that retains a borrow of an owner
still excludes conflicting argument reads, such as
`pick(&lists).push(lists.len())` (E0403).

Borrowed elements retain existing lifetime checks. A live popped view still
protects its owner (E0102); storing a borrowed element through an inout
collection parameter is E0306. The stored-comparator and element-borrow rules
remain distinct. General first-class closure values, closure-name shadowing
unsupported by the existing closure checker, and Heap thread capabilities
remain outside this batch. Direct indexing, slicing and for traversal of Deque
or Heap are not stage0 APIs.

The compact contract in `tests/collections73/` consists of 31 entry programs:
twelve run, eighteen reject and one shared unsupported. It combines ring
wraparound, clone independence, Drop order, generic and borrowed element flows,
saved capture ownership, partial construction, indexed receivers, returned
exclusive-reference receivers, and dynamic interface elements. Expected output
and first diagnostic codes come from frozen stage0; all twelve oracle run cases
pass allocation checks. Seven original batch48 Heap cases are promoted in place
from unsupported to run, retaining their IDs, paths and source bytes. The batch
therefore registered 31 new contracts plus seven promotions; its delivery
manifest had 1,891 entries. Final validation results are recorded in HANDOFF
section 51.

### User interfaces and dynamic Box dispatch (phase B batch 13, interface72)

An `interface` declares a method set. Non-generic structs and enums implement it
explicitly with `: Interface`; several interfaces and existing `Drop`, `Eq` and
`Ord` protocols can appear in a `+` list. A matching method without the declaration
does not establish an implementation. Required methods must match their parameter
types, receiver/argument modes and result types. Interface methods require a
`self` parameter and may use ordinary, `inout` or `sink self`.

```yv
interface Counter {
    fn value(self) -> int
    fn add(inout self, n: int)
}
struct Number: Counter {
    n: int
    fn value(self) -> int { return self.n }
    fn add(inout self, n: int) { self.n += n }
}
fn main() {
    var item: Box[Counter] = Box(Number{n: 1})
    item.add(2)
    println(item.value())
}
```

`Box[Interface]` owns a concrete implementation behind a vtable. Erasing an owned
`Box[T]` transfers its existing allocation; it requires T to declare and satisfy
the interface. A bare interface name is not a value type. An interface value does
not implicitly convert to a different interface, even when the concrete type
implements both or the method sets happen to match.

Dynamic calls preserve the declared ownership modes. Ordinary self borrows the
payload read-only; `inout self` modifies it through a writable owner; `sink self`
consumes it. Owned and inout nonreceiver arguments, Box/Result results, and
`str of self` views retain their existing contracts. A returned view keeps its
owner borrowed while the view is live. Named `&Box[I]` references can make
read-only dynamic calls. Methods omitted from I are unavailable through `Box[I]`.

Dynamic values compose with struct fields, Vec, Optional and Map values, and
concrete Box erasure works in assignments, arguments, returns and supported
container insertion. Ordinary generic functions may use `T: I`; method calls
then resolve for the concrete type, and a sink T can be boxed and erased to I.
Public interfaces and qualified implementation names work across imports.

Container clone uses the concrete implementation's clone callback and creates
independent payloads. Cloneability considers every implementation of I present
in the program: any implementation carrying user Drop blocks
`Vec[Box[I]].clone()` or `Map[String, Box[I]].clone()` with U0001, including an
implementation that is never constructed. `Box[I]` has no automatic public clone
method. Dropping a dynamic owner dispatches the concrete Drop/field cleanup and
releases its allocation; sink calls transfer that responsibility exactly once.

Duplicate interface methods are E0011. Missing implementations or incompatible
receiver/argument modes, parameter types or result types are E0019. Unknown
interfaces and dynamic methods are E0010. A bare interface type, a declaration
without self, a Box conversion without an explicit implementation, a conversion
between different interfaces, or an unsatisfied generic interface bound is
E0001. Read-only dynamic inout is E0014; sink through a borrowed receiver is
E0401, reuse after sink is E0402, and mutation while a borrowed view remains live
is E0102.

The stage0 receiver restrictions remain: dynamic inout calls through a Vec index
are E0014, and mutation through a temporary `if let x = values.pop()` binding is
U0001. A named writable Optional may instead provide a mutable pattern borrow.
Ordinary methods of generic structs are provided by genericmethods74 above.
Generic type protocol declarations and methods with their own type parameters
remain U0001. At interface72 delivery, dynamic Send/Sync combinations such as
`Box[I + Send]` also remained U0001; dyncaps80 above now implements those suffixes.

The compact contract in `tests/interface72/` has eleven run cases, seventeen
reject cases and one shared-unsupported clone case. It covers enum dispatch,
borrowed return lifetimes, sink/Drop cleanup, container cloning, generic bounds,
qualified modules, Result returns and stable sorting through dynamic float
methods. All expected outputs and first diagnostic codes come from the frozen
stage0 compiler; the candidate matches all 29 contracts. The 622-original
comparison against the final box71 compiler has zero regressions and four newly
accepted paths, increasing selfhost acceptance from 326 to 330. These are path
counts, including historical copies. Final coverage is 330/394 accepted paths
and 180/224 unique source/module graphs. Core passes 116/116 cases and 13/13
checks with C and binary fixed points; profile calibration is 804/0/3, and the
Rust-free seed is current. [CI 47076482334](https://github.com/msly/yavo/actions/runs/47076482334)
binds implementation commit `2f47c81`: all three Seed bootstrap and Native jobs
pass (seven successes including tier selection, four policy skips).

### Concrete Box ownership (phase B batch 12, box71)

`Box(value)` moves an owned value into a heap allocation; the type is `Box[T]`.
Concrete boxes compose with `Vec`, `Map` values, Optionals, tuples and Results.
A Box edge breaks an inline type-layout cycle, allowing recursive structures,
payload enums and generic types such as `Chain[T] { next: ?Box[Chain[T]] }`.
The constructor uses an expected `Box[T]` or `?Box[T]` to infer its payload type,
including empty vectors. An existing reference to a Copy value can supply a
copied payload. Borrow-carrying payloads, including static `str` and `Vec[str]`,
are rejected with E0301; unit payloads are rejected with E0001.

Fields, methods and indexing project through one or more concrete boxes:

```yavo
struct Node { key: int, next: ?Box[Node] }
fn main() {
    var node = Box(Node{key: 1, next: Box(Node{key: 2})})
    node.key += 10
    let branch = take(&node.next)
    if let child = branch { println(child.key) }
    var values = Box([1, 2, 3])
    values.push(4)
    values[0] = 9
    println("${node.key} ${values[0]} ${values.len()}")
}
```

The same projections apply to user methods and to borrowed results (`str of self`
or `str of value`). Read-only `for value in boxedVector` traverses its payload.
The frozen stage0 contract rejects `for value in &boxedVector` with E0001;
mutable iteration remains available on a Vec directly. Explicit `*box` is also
E0001: `*` dereferences `&T` / `&inout T`, while Box projects at field, method,
index and read-only iteration sites.

For a bare variable `b: Box[N]`, an explicitly typed writable reference projects
to the payload: `let r: &inout N = &b` is accepted. Read-only `&b` retains the Box
descriptor and has type `&Box[N]`. Asking for `&inout Box[N]` from that same bare
variable is E0001; a Box at the end of a field path can still be borrowed as a
writable Box descriptor. This follows stage0's distinction between taking a
writable reference to a bare Box variable and to a Box-valued field.

A Box is always non-Copy and has no default value. Moving it transfers ownership;
cleanup releases its payload and then its allocation. Recursive contents without
user destructors use the runtime release worklist, while contents that can run
user `Drop` are released synchronously to preserve order. Payload `Drop` runs exactly
once, including on replacement, Optional overwrite, container removal/disposal
and sink-parameter cleanup. `replace(&box, replacement)` exchanges owners;
`take(&box)` is E0405. An Optional Box has the `none` default and can be taken.
Moving an owned field out of a Box is E0401; use its existing borrow, clone, take
or replace operation. A later use of a moved Box is E0402, overlapping mutable
arguments are E0102, and assigning through an ordinary read-only Box parameter
is E0014.

A standalone `{ ... }` statement introduces a lexical scope. Its locals are
released in reverse order at the closing brace, and updates to outer values
remain visible. `return`, `break` and `continue` release the scopes they exit;
a Box moved into a return value or another owner is not released again. Nested
blocks retain the language's existing prohibition on shadowing live local names.

Direct method dispatch occurs on the payload, including `clone`: a
`Box[String].clone()` returns String and `Box[Vec[T]].clone()` returns Vec[T].
A plain struct payload does not acquire a direct `.clone()` method by being
boxed. Recursive container cloning, such as `Vec[Box[Node]].clone()` or
`Map[String, Box[Node]].clone()`, allocates independent boxes and recursively
clones their payloads. A payload with user `Drop` blocks that recursive clone;
the stage0 diagnostic is U0001.

The compact contract in `tests/box71/` contains twelve run cases, thirteen reject
cases and two shared-unsupported clone cases, with expected outputs and diagnostic
codes obtained from the frozen stage0 compiler. User interface vtables and
dynamic Box dispatch are added by interface72 above.

### Comparison protocols (phase B batch 11, protocol70)

Non-generic structs and enums can declare `: Eq`, `: Ord`, or a `+` combination
with each other and `Drop`. `Eq` requires `fn eq(self, other: &Self) -> bool`;
`Ord` requires `fn cmp(self, other: &Self) -> Ordering`. The concrete owning type
may replace `Self`. Method signatures, result types and method-local type
annotations resolve `Self` in the declaring type's module. Ordinary methods of
generic structs are provided by genericmethods74 above; methods with their own
type parameters remain U0001.

`Ord` supplies all six comparison operators; `==` and `!=` test whether `cmp`
returns `.Equal`. An explicit `Ord + Eq` declaration validates both methods,
and operators still use `cmp`; an explicit `.eq(&other)` call uses `eq`. A type
declaring only `Eq` supports `==` and `!=`, with E0501 for ordering. A method
named `eq` or `cmp` alone does not declare a protocol. Missing or mismatched
required methods are E0502. This follows the frozen stage0 implementation,
including its accepted `Ord + Eq` combination.

User protocol declarations satisfy existing generic `T: Eq` / `T: Ord`
constraints (`Ord` also satisfies `Eq`). `Vec[T].sort()` calls the user `cmp`
and remains stable, including for owned elements, vectors stored in fields,
and writable parameters. Comparisons borrow their operands, so named owners
remain usable; temporary operands retain expression cleanup and `Drop` order.
Declaring either protocol on a generic struct is U0001, as in stage0. Protocols
do not add hashing for user types. User interface dispatch is described in
interface72 above.

`Ordering` is a builtin Copy enum with `.Less`, `.Equal`, `.Greater`, qualified
case names, match, display and equality. **Frozen-reference discrepancy:**
`docs/semantics.md` K2 says Ordering itself satisfies Eq/Ord; stage0 implements
only Eq. This batch follows the executable reference: `Ordering.Less <
Ordering.Greater`, an Ordering value at `T: Ord`, and `Vec[Ordering].sort()`
are E0501. The language contract is unchanged; the discrepancy is recorded
here rather than silently broadening acceptance.

`f64.totalCmp(f64)` and `f32.totalCmp(f32)` return Ordering using the shared
runtime's bitwise total order. Negative zero sorts before positive zero;
infinities and NaN bit patterns have deterministic positions, and identical
NaN bit patterns compare `.Equal`. Ordinary floating comparisons keep IEEE
semantics, and floats still do not satisfy Eq/Ord. A stable total-order float
sort uses `xs.sortBy((a, b) => a.totalCmp(b) == .Less)`; mixed f32/f64 arguments
are E0001.

For user comparisons and `totalCmp`, a left operand that is a name, field or
dereference retains its place until the right operand has been evaluated; the
comparison therefore reads it after right-side effects, matching frozen stage0.
Index and call results keep their snapshots from left-to-right evaluation.
Two observed output differences were corrected and pinned by
[`run_evaluation_order.yv`](tests/protocol70/run_evaluation_order.yv).

The batch adds 21 fixtures (10 run, 10 reject, 1 shared_unsupported) in
[`tests/protocol70/`](tests/protocol70/); the manifest now has 1,804 cases.
The unchanged 622-source differential has no regression and raises acceptance
from 310 to 317 of 394 stage0-accepted originals: seven paths representing four
distinct sources (`run_floats`, `run_protocols`, `T-G25`, `T-K1p`). The seed
update reached its fixed point and wrote the new seed. Local Core passed all
108 selected cases and 13 checks, with identical stage2/stage3 C and binaries.
The complete corpus sweep passed; calibration was 781 passed, 0 failed,
3 skipped. [CI 47064563513](https://github.com/msly/yavo/actions/runs/47064563513),
bound to implementation commit `8fc63f6`, passed the validation plan and all
three native and seed jobs (7 successful jobs, 4 policy skips).

Two exhaustive-match fixtures produce backend `-Wreturn-type` warnings in the
generated C; execution has empty stderr and passes allocation checks. These
warnings remain a non-blocking known issue.

Core changed-case selection now uses the preceding verified drop69 head
`d4e766e` instead of `67f4a5f`, retaining the semantic spine and all new or changed
fixtures without accumulating every earlier batch's tests. Full escalation and
the complete original-corpus sweep are unchanged; the policy's legacy
`batch: 58` counter was not redefined as the phase B batch number.

A known diagnostic distinction remains: a writable float reference receiver
whose `totalCmp` argument modifies its pointee is rejected by both compilers,
with E0102 in selfhost and E0403 in stage0.

### User `Drop` (batch drop69)

`struct T: Drop { ... fn drop(inout self) { ... } }` and `enum E: Drop { ... }` run the
user's destructor when a value dies (the protocol list also accepts `Drop + Drop` and, since
protocol70, Eq/Ord combinations; interface72 adds combinations with user interfaces).
`struct G[T]: Drop` remains U0001. The destructor runs
first, on a complete value, then the fields are dropped in reverse declaration order (enums:
the live variant's payload in reverse). Every place that already dropped an owned value
now runs it: locals in reverse order at scope exit, early `return`/`try`/`break`/`continue`,
sink parameters at the end of the callee, `let _ = value` and unused call results at once,
`_e`-named catch errors at scope end (a bare `catch _` drops at once), overwritten
assignment targets and Map values, popped/removed/overwritten Vec and Option payloads, and
Vec elements in forward index order. `panic` and `os.exit` run no destructors.

A `Drop` type is never Copy, always owns resources (even with only `int` fields), and has no
clone (`.clone()` is E0010; `Vec[T].clone()` is U0001 as in stage0). Its C layout gets a
hidden `uint8_t sh_live` member: every construction (struct literal, enum case, field
defaults) sets it, `sh_drop_N` returns at once when it is clear, clears it before calling
`sh_fn_K(p)` (the user's `drop` instance, registered in `Info.dropFn`), and a moved-from value
is all zero, so a moved or already-dropped value never runs the destructor twice. A payload-less
`enum E: Drop` would need the struct layout instead of `typedef int64_t`, so it stays U0001.

Diagnostics follow stage0: E0802 for a missing, misdeclared (not exactly `fn drop(inout self)`:
extra parameter, `sink`/plain `self`, no `self`, a result) or reserved `drop` method on a type that
does not declare `Drop`; E0801 for calling `drop` yourself (`r.drop()`; the path form `T.drop(&r)` is E0001 in both compilers: write
`let _ = r`); E0803 inside the destructor for moving `self` (`let o = self`, passing it as a
`sink` argument), assigning `self`, or `take`/`replace`/`swap` of the whole `self` (fields are fine);
E0011 for a second `drop` method. `Generator.inDrop` marks the body being checked.
`checkDrops` (before any code is emitted) reports the declaration errors.

### Mutable iteration (batch mutiter68)

`for x in &v`, `for i, x in &v` and `for k, n in &m` iterate a writable owner with a
writable reference to each element: `x` has type `&inout T` for every element type
(Copy or owned) and points into the vector's storage (`T *v_x = &((T *)(v).ptr)[i]`)
or into the Map entry (`for k, n in &m` binds only the value that way; the key stays
a read-only view and assigning it is E0103). The body writes through it: `*x = ...`,
`*x += 1`, `x.n += 1`, `x.push(...)`, `x.set(...)`, a method call, or `bump(&x)`,
which reborrows into an `inout` parameter. Reading a Copy element needs no `*`:
`t += x`, `x > 1`, `println(x)`, `dbl(x)`, `0..x`, `return x` and `*x` all work, but
a reference is not an integer where stage0 says so: `w[x]`, `-x`, `!x` and `x || y`
are E0001 (write `w[*x]`, `-*x`, ...).

While the loop runs it has exclusive access to the whole collection. Any use of `v`
(or of the Map) in the body is E0102, including a nested loop over the same `v`,
`v.len()` and `v[0]`, and also after the last use of `x`; stage0 treats the loop as
holding the collection for its body. The check is a second list next to
`iterationLocks`, `exclusiveLoops`, consulted by `readable` and `writable`, so the
reads and writes made through `x` (an indirect place that borrows `v`) are not
affected, and a read-only `for x in v` keeps its old rules (reads allowed, changes
E0102). Other collections can be used freely, including a nested `for y in &w` over a
different `w`. A Map key view never conflicts with a write to the same entry's value
(`accessLoans` skips `mapKey` locals).

Rejected like stage0: a `let` owner, a by-value parameter or a `&Vec` parameter is E0014,
a slice owner is E0101 (a slice parameter reports E0014 first), a `Set` is E0103 (E0001 with two
bindings), assigning `x = ...`, `swap(&x, ...)`, `replace(&x, ...)` and `take(&x)` are E0014
(`x` itself is read-only; calls with `inout` parameters reborrow), moving a `String`
element or key out of the loop is E0404, `let y = x` moves the reference (E0402 on the next
use of `x`). The owner has to be a plain variable: `&s.xs`, `&v.len()`, `&[1, 2]` and
iterating through an `&inout` reference (`for y in &row` with `row` from `for row in &v`) are
U0001 in both compilers.

Read-only `for` variables now accept `*x` (stage0 treats them as read-only references): `*e`
on a Vec element, `*i` on a range variable, `*k`/`*n` on Map bindings read the value;
`*e = ...` is E0101. A range bound or any other Copy read of a `&T` variable is read implicitly
and materialized once.

### Vector ranges, `join` and `contains`

`v[a..b]` on a `Vec`, a slice or `os.args()` yields a read-only slice over the
elements `a` up to (not including) `b`; both bounds must be `int` (E0001) and
the runtime checks them (`P-INDEX` when `a < 0`, `b < a` or `b` is past the end).
The result is a Copy descriptor that owns nothing, so it can be indexed,
iterated, passed to a slice parameter, sliced again, joined or searched, and it
can be bound to a local (`let mid = v[1..3]` or `let s: []int = v[1..3]`).
While such a local is still used later, its owner stays borrowed: pushing to or
moving the vector is E0102, assigning an element through the slice is E0014,
and returning a slice needs an `of` clause (E0302). A range of a temporary
vector can be used inside one expression but not bound (E0305). Its element
type must be admitted by the underlying vector type. mapviews75
removes the extra slice whitelist, including the former rejection of owned
flat tuples such as `(String, int)`; owned elements remain borrowed read-only.
Text ranges `s[a..b]` are unchanged.

`join(sep)` works on a vector, slice or `os.args()` of `str` or `String` and
returns a new `String` (E0001 for other elements, E0012 unless there is exactly
one argument). `contains(x)` accepts integer, bool, byte, `str` and `String`
elements; `String` elements are searched with a `str` or `String`; floats and
other element types are E0501. The receiver is read after the argument has been
evaluated, so an argument that modifies or moves it is E0102 while an argument
that only reads it is fine. Both methods emit the same inline C loops as stage0.

### Flat tuples

Tuple elements may be int, byte, bool, String or non-owning named structs/enums. Element expressions are evaluated left to right: Copy elements are
snapshotted and String elements transfer ownership. A later inout argument
cannot change an earlier element's snapshot. Structural type identity
uses a collision-free radix encoding bounded by signed int capacity; exceeding
that capacity is U0001. Capacity depends on the program's named-type count and
the current atom encoding, which includes String.
Layouts are emitted after complete named layouts and before function declarations,
including tuple signatures used only by otherwise-unused functions.

Tuples support local bindings, whole-value assignment, parameters, return values
and inout. Numeric projection accepts decimal ordinals (including `.01`) and
reports E0010 for unknown/out-of-range members. A singleton `(value,)` is inferred;
an explicit singleton tuple type remains E0020, matching stage0. String projection
borrows the field; whole tuples can move, but a field does not implicitly move
out of its owner. Drop releases owned String elements. Nested tuples, owned
named elements, borrowed/container/Optional elements, tuple fields, tuple
Results, general references and destructuring retain their separately admitted
shape limits. Vectors of supported tuples are available; mapviews75 also
permits their read-only range slices. The original tuple-only Heap support is described below; collections73 extends
Deque and Heap to the supported non-unit element types.
Unit element expressions are E0001. Tuple element writes are
rejected (E0014 through an immutable root, otherwise E0001); comparison is E0501
for matching tuple types and E0001 for different types; direct output is E0001.

### Nested integer vectors and Heap

`Vec[Vec[int]]` is the only admitted nested vector shape. It supports contextual
and inferred literals, whole-value moves, recursive clone/drop, checked nested
integer reads/writes, inner-vector replacement and modifying methods on writable
inner places. An indexed modifying receiver takes exclusive access before its
arguments are evaluated; reading or consuming the protected outer vector in
those arguments is E0403. Read-only traversal of the inner vectors is supported.
Other nested element types, a third vector level, persistent aliases of local
owned vector elements and taking an indexed owned value remain U0001.

`use std/collections` enables `Heap[T]`. The original batch48 implementation
accepted only `(String, int)` elements with a pure expression comparator;
collections73 adds supported non-unit element types and saved typed/untyped
expression or block comparison closures. Comparator inputs and captures are
read-only during each invocation. Copy captures are copied at construction,
owned captures move into the Heap's environment, and borrow-carrying captures
are E0307. See the collections73 section for environment lifetime and receiver
rules.

`push` consumes an element, `pop` transfers one in an owning Optional, and
`len` borrows the Heap. Fields, generic functions, returned values and supported
composite ownership use the common type/lifecycle machinery. Elements are
released in reverse physical-array order before the saved environment.
`Heap.clone()` remains E0001, `take(&heap)` is E0405, matching-Heap comparison is
E0501, and construction still requires `.by(...)`.

### Fixed-width integers

Every integer type of the language is accepted: `i8`, `i16`, `i32`, `i64`, `u8`,
`u16`, `u32` and `u64`; `int` is `i64` and `byte` is `u8`, so both spellings name
one type. Literals take their type from the context (`let n: u16 = 7`) and
default to `int`; a literal that does not fit is E0003, compared as decimal text
so `u64` values above the `int` range work. `-0` is the only negative unsigned
literal, and `-128` is a valid `i8` literal.

Arithmetic reuses the runtime's per-type helpers, so overflow (P-OVERFLOW),
division by zero (P-DIV-ZERO), minimum-by-minus-one (P-DIV-OVERFLOW) and bad shift
amounts (P-SHIFT) behave as in `docs/semantics.md` section 7. A shift amount may
have any integer type; a `u64` amount is range-checked before it narrows.
Operands must have the same type (no implicit widening): `i32 + int` is E0001.
Negating an unsigned value is E0001. Bit operations on the narrow types are cast
back to the operand type.

`T(x)` is the checked conversion (P-CONVERT when the value does not fit),
`T.wrap(x)` the truncating one, and `T.min` / `T.max` the limits. Conversions take
no context, so `u8(256)` is a run-time panic rather than E0003. Vectors, struct
fields (with defaults), tuples, Optional/Result payloads, parameters, returns,
range `for` loops and `sort` work for every integer type. `Map` values stay
limited to int, bool and byte and `Set` to String (U0001 otherwise); integer match
patterns are U0001 in stage0 as well. Floats are the next section.

### Floating-point numbers

`f64` is a C `double` and `f32` a C `float`. A literal needs digits on both sides
of a `.` (`1.`, `.5` do not lex as floats) or an exponent (`1e3`, `2E-4`);
underscores are removed; a value that rounds to infinity is E0003 and a malformed
literal (`1.5e`, `1.5x`) is E0020. Literals have type `f64` unless the context says
`f32`; an integer literal is accepted wherever a float is expected (`let x: f64 = 1`,
`x * 2`, `x < 1`) and becomes the float with that value, but an integer *variable*
never converts implicitly (E0001). The lexer decides finiteness on the decimal
text, so the compiler itself needs no floating-point arithmetic.

Arithmetic is the plain IEEE operation in its own C statement (no fused
multiply-add), so results match stage0 bit for bit; division by zero gives
infinity or NaN rather than a panic. `T(x)` converts between `f64`/`f32` and the
integer types; float to integer truncates toward zero and panics with
P-FLOAT-CONVERT for NaN or an out-of-range value, and `f32` to `f64` is explicit.
Printing uses the runtime's shortest round-trip form; `${x:.N}` (N up to 17) is
fixed notation as C `printf` rounds it. `std/math` provides `sqrt`, `floor`, `ceil`,
`round`, `pow`, `math.pi` and `math.e`. `abs`, `min` and `max` work on floats with
the integer rules for arity and operand types.

Floats cannot be compared for ordering by a type bound, hashed or deduplicated:
`Map[f64, _]`, `Set[f64]`, `Vec[f64].sort()`/`contains` and `T: Ord` are E0501, as
in stage0. Since protocol70, `totalCmp` returns the builtin `Ordering` enum;
`xs.sortBy((a, b) => a.totalCmp(b) == .Less)` gives a total order including
signed zeros and NaNs. Ordinary `xs.sortBy((a, b) => a < b)` keeps IEEE comparison
semantics. Supported Map value types are listed in the Map section.

### Closures, sortBy and Map.update

A closure literal is accepted only as the argument of `Vec.sortBy`, `Map.update`
and `Heap.by`: `(a, b) => a < b` or `(a: int, b: int) => { ... }`. Parameters are
untyped or typed (a written type must equal the expected one, E0001), the
arity must match (E0012), an expression body is checked against the expected
result type (E0001) and a block body must end in `return` on every path (E0013).
Anything else in that position - a named function or a parenthesized closure -
is E0001 as in stage0, and a stored closure (`let f = (x) => ...`) is U0001 in
both compilers. Closures cannot be stored, returned or passed on.

A closure may read outer locals. Each capture becomes a read-only parameter of
the lifted C function. sortBy and Map.update borrow owned captures for their
synchronous calls. Heap.by copies Copy captures and moves owned captures into
a saved environment; a capture carrying any borrow is E0307. The closure cannot assign a capture
(E0014), move an owned capture out (E0401) or use one that was already moved
(E0402). The vector being sorted, or the map being updated, is exclusively
borrowed while the closure runs, so naming it inside the closure is E0102.
General sortBy/update callbacks conservatively reject same-name local bindings
as U0001 even when stage0 accepts a local-only use. Saved Heap callbacks exclude
references after a completed top-level local binding from outer captures;
truly capturing that name before redeclaring it reports E0011. Nested rebinding
outside this proven case retains U0001.

`v.sortBy(closure)` needs a mutable place (E0014 otherwise, E0402 after a move,
E0102 or E0403 with live loans or reservations), one argument (E0012) and a
`Vec` receiver; other receivers are U0001. The closure takes two elements by
read-only reference and returns whether the first goes before the second. The
sort is stable (a merge sort in the runtime) and terminates for any comparator,
including `<=` or a constant `true`, with the same results as stage0. Element
types are whatever the analyzer admits in a `Vec`, floats included.

`m.update(key, init, closure)` takes three arguments (E0012) on a mutable
`Map[K, V]` with a supported key kind and `V` of int, bool or byte. A missing key starts at `init`
and the closure then maps the current value to the new one (`(n) => n + 1`),
so the first call yields `init + 1`. The key may not use the map (E0403) and
the closure may not either (E0102). Integer overflow inside the closure panics
exactly as outside. Map values of other types (String, Vec, f64) make `update`
U0001.

`Heap.by` accepts expression/block bodies, typed/untyped parameters and saved
Copy/owned captures under the collections73 contract above. First-class closure
values and unsupported capture-name shadowing retain their existing boundary.

`Ordering` and `totalCmp` were added in protocol70; they compose with the
existing closure comparator without changing its bool return contract.

### Output, assert messages and panic

`println()` and `eprintln()` with no argument write a bare newline; `print()` and
`println("a", "b")` stay E0012. `assert(cond, message)` builds its message only
when `cond` fails, and the message may be any printable value, including a text
value computed by a call; a failed assertion reports `P-ASSERT` at the call.
`panic(message)` takes exactly one argument (E0012 otherwise), reports
`P-PANIC` with the same `yavo panic [CAT] at file:line:col: msg` layout, and is a
never-returning call: like `os.exit` it ends a statement block, so a
value-returning function may finish with it and a `catch` handler may end with
it. `let x = panic(...)` is not accepted (U0001 here, E0001 in stage0).

`s.toLower()` and `s.toUpper()` return a new `String` using the runtime case
mapping (ASCII and non-ASCII); arguments are E0012.

`io.readLine()` needs `use std/io` (otherwise E0010) and returns
`Result[?String, io.Error]`: `ok(some(line))` without the line terminator,
`ok(none)` at end of input, `err(...)` for read failures. `fs.writeText(path,
text)` creates or truncates the file and returns a unit Result. The
`Result[?String, io.Error]` layout is only instantiated by programs that call
`io.readLine`, so previously accepted programs keep byte-identical C.

`s.toVec()` on a slice of Copy elements returns an independent `Vec`; String
elements are E0001, Vec receivers are U0001 like stage0, and elements that
themselves borrow are U0001. A local slice may now be bound from a Vec when the
annotation is explicit (`let s: []int = v`): the Vec stays borrowed while `s` is
used later, a slice of a temporary or a call result is E0305, and mutating or
moving the Vec while `s` is live is E0102.

### Integer builtins

`abs` evaluates its argument once and preserves integer context. Signed values
use checked negation, so `abs(i32.min)` panics with P-OVERFLOW; unsigned
arguments are returned unchanged.

`min(a, b)` and `max(a, b)` require exactly two matching int/byte operands.
Each operand is evaluated once from left to right, including snapshots of locals,
fields and indexed elements before a later inout argument can change the source.
A pure numeric expression may acquire byte context from either an expected byte
result or the other operand. Its checked arithmetic still executes before RHS
effects when it is the left operand. Implicit Optional/Result wrapping supplies
no numeric payload context: `?byte = min(1, 2)` is E0001, while
`?byte = some(min(1, 2))` is accepted. User functions override the builtins;
a local with the same name remains uncallable (E0001). Wrong arity is E0012,
incompatible operands E0001 and out-of-range literals E0003.

### Integer and String vector sorting

`Vec[T].sort()` for any integer `T` and `Vec[String].sort()` take no arguments, return Unit and
sort ascending in place. They reuse the stable runtime merge sort, with a
relational int comparator or lexicographic UTF-8 byte comparison for String.
Integer comparison cannot overflow at either extreme. String descriptors move
without cloning or dropping their allocations; the vector still owns each
string and releases it once during element cleanup. The vector descriptor,
length and ownership are preserved; the auxiliary buffer is released within
the call. Empty and single-element vectors need no auxiliary buffer.

Writable names, inout parameters and nested struct fields are supported,
including parentheses around a field chain. Stage0 rejects `(values).sort()`
when the receiver is only a parenthesized name; this subset keeps that U0001
boundary and stage0's temporary-receiver restriction. Owned indexed receivers
are additionally outside this subset. Existing loans, iteration locks and
reservations block mutation. Read-only receivers are E0014, moved roots E0402,
earlier call borrows and iteration locks E0102, and reservations E0403;
bound-view and access-lock restrictions retain their U0001 boundary. Wrong
arity is E0012 and unordered bool/Named elements are E0501. Byte and str
vector sorting remain U0001 (`sortBy` is described under Closures). `let _ = values.sort()`
is allowed; a normal binding or return cannot use its no-value result.

### Optionals, pop and matching

Optional payloads may be int, byte, bool, String, named structs/enums or
supported flat tuples, including tuples with String elements. Named payloads
may be Copy or owned within the supported aggregate field layouts. `some(value)` infers its actual payload type; `none` needs
an Optional context. Bindings, assignments, arguments and returns can wrap a
matching supported payload implicitly. Owned payloads transfer and drop their
active storage; both tag methods take zero arguments.

`Vec.pop()` evaluates a writable place once, checks its existing move/borrow/
reservation permissions, then returns `none` for an empty vector or removes
and transfers the last element into `some`. Capacity is retained. The returned
Optional has no borrow back to the vector. Vec pop supports int/byte/bool,
String and named enum/struct elements, including owned named values. A writable
inner Vec[int] place of Vec[Vec[int]] may also pop an int; popping an entire
inner Vec is outside the separately documented Optional payload shapes.
Heap.pop and Deque.popFront/popBack return the Optional of their supported
element type. Collection methods accept the indexed collection and returned
exclusive-reference receivers described in collections73; other temporary
owned receivers retain their existing boundaries.

`lhs ?? rhs` is right associative, binds more tightly than comparisons and
less tightly than bitwise OR, and evaluates the RHS only when the LHS is none.
Its branch temporaries are cleaned inside that branch and conditional moves
are merged into the following ownership state. The RHS must have the exact
payload type; it does not receive implicit wrapping. Context is also distinct
from wrapping for literals: `?byte = some(1)` is valid, while `?byte = 1` is
E0001; use `byte(1)`, a byte literal or an existing byte for implicit wrapping.
The same rule holds for tuples: `?(byte, byte) = some((1, 2))` supplies element
context, while implicit wrapping of `(1, 2)` yields an int pair and is E0001.
The same raw-context rule applies to Result success values: `return ok(1)`
can provide byte context, but `return 1` in a `byte ! E` function is E0001.

`if let name = optional { ... }` evaluates the condition once and accepts
else/else-if-let. Copy payloads are copied; an owning payload of a temporary
Optional moves into the then arm and its source Optional is cleared. An
existing owning Optional lends a read-only payload instead. A named
binding of an existing Optional keeps a scoped loan: modifying that source
inside the then arm is U0001 even after the binding's last use, because this
subset has no liveness analysis. Copy payloads may be copied or returned;
views of a borrowed String field retain the Optional owner's required `of`
source. A further inferred named alias of that owning payload is U0001;
`let _ = payload` reads without transfer, and an explicit owned annotation
cannot take its ownership (E0404). `_` has no source loan. Read-only binding
writes are E0101; writes to a Copy
binding from a mutable source or temporary are U0001, matching stage0.
Branch move/source joins and loop replays preserve these rules.

`while let` supports Copy Optionals and temporary owning Optionals, including
String/named values from `Vec.pop()` and supported element values from
`Heap.pop()` and Deque pops. Each iteration creates a fresh payload binding. The failed
match releases header temporaries; normal completion, continue, break and return
release the current payload. Moving that payload clears its old owner, and
replay creates a new binding rather than carrying the prior iteration's moved
state. Matching an existing owning Optional with while-let remains U0001.

Jumping `?? return/break/continue` is accepted for a whole binding initializer
or assignment RHS. Coalescing an owning Optional consumes the owned
container and transfers either its payload or the lazily evaluated fallback.
Vec/Map/Set/borrowed-str/unit payloads and other Optional compositions retain
their separately documented boundaries; Heap/Deque payload ownership follows
the shared collection rules in collections73.
Optional comparison and direct printing remain outside the subset. Recursive
`some(...)`/`none` patterns use the shared matcher described below.

### Results and error propagation

`T ! E` is supported in function signatures and local annotations. Its success
payload may use an existing supported non-Result, non-Optional, non-tuple type, including `String`,
`Vec[Token]` and owned structs. The error payload may be an owned struct or
another supported non-Result value; unit errors are rejected with E0001 and
borrowed errors with E0301. Local results can carry static `str`; borrowed
`str` function returns remain U0001. Wrapping a view into an owned String in
a Result is also U0001, preserving the existing persistent-view boundary.

Annotations, parameters, assignments and returns supply the expected Result
type for `ok`/`err` and implicit success wrapping. An unannotated `err(...)`
has no inferable success type and is E0001. A `() ! E` function accepts
`return`, `return ()`, `return ok(())` and falling through as success.
`try` requires an enclosing Result-returning function with the same error type.
`catch name { ... }` transfers the error into its binding; `catch _` discards
it. Both handlers must terminate with return, loop control or an accepted
process exit; reaching the closing brace is E0601. Arrow catch is U0001.

An owned Result moves when consumed by `try`, `catch`, assignment or return.
Its active payload is transferred before the Result is cleared, and only the
active branch is destroyed. Moving from a borrowed Result parameter is E0401;
using a consumed owner again is E0402. Early propagation cleans live locals,
statement temporaries and initialized prefixes of aggregate/vector values.
Result fields, `Vec[Result]`, nested Results and public Result member/method
operations remain outside this subset; Result comparisons are E0501.

### Shared enum patterns and standard errors

| Nominal type | Variants / fields |
| --- | --- |
| `fs.Error` | `Utf8(offset: int)`, `Io(code: int)`, `InvalidPath` |
| `io.Error` | `Utf8(offset: int)`, `Io(code: int)` |
| `os.Error` | `Utf8(offset: int)`, `Io(code: int)`, `InvalidArgument` |
| `process.Error` | `Utf8(offset: int)`, `Io(code: int)`, `InvalidArgument` |
| `Utf8Error` | Prelude Copy struct with `offset: int` |

These values are Copy and may be locals, parameters, return values, ordinary
struct fields and supported Result payloads. Each standard Error requires its
module import in the current source file; standard imports do **not** introduce
the short type name `Error`. User-defined or imported user-module types named
Error retain their normal identity. Identical tag/payload layouts do not make
different modules' errors interchangeable.

Contextual `.Utf8(5)` / `.Utf8(offset: 5)` and `.Io(-7)` / `.Io(code: -7)`
construct real payloads under an expected error type. Field names, arity and
types are checked. Qualified zero-payload `fs.Error.InvalidPath` is accepted.
Qualified payload construction such as `fs.Error.Utf8(5)` remains U0001 in both
the current stage0 and this subset. `Utf8Error { offset: 5 }` exposes `.offset`;
mutation follows the existing place/borrow rules.

Error display is exactly `Utf8(offset: 5)`, `Io(code: -7)`, `InvalidPath` or
`InvalidArgument`, without a module prefix, through direct output, interpolation
and format. Display does not consume these Copy values. Error comparisons reject
with E0501. Direct output/interpolation of the Utf8Error struct rejects with E0001;
display its offset explicitly.

User enums, standard Error enums, Optional and Result use one recursive matcher.
Patterns include contextual/qualified enum cases, nested payload patterns,
`some`/`none`, `ok`/`err`, wildcard and whole-value bindings; scalar values also
accept wildcard/bind patterns. User enum payloads use the supported aggregate
field types, with positional, named or mixed arguments evaluated in source order.
Payload enums print their cases and fields and reject comparison; zero-payload
user enums retain their existing equality/inequality behavior.

The scrutinee evaluates once. Arms may be expressions, statements or blocks;
owned expression results and return/break/continue use shared branch-state
merging and cleanup. Matches must be exhaustive (E0602), including nested
multi-field cases. Nominal types and payload arity must agree, and arm bindings
cannot escape or shadow existing locals. Stage0-accepted duplicate/covered arms
remain accepted. Pattern-matrix recursion has an explicit U0001 capacity limit.

An existing place lends non-Copy bindings read-only; a named binding retains the
source loan through the arm scope. An owned temporary transfers bound payloads,
clears their former slots and drops unbound fields before entering the arm body.
Views returned through match may retain an immutable parameter's declared `of`
source. Matching transient owned views, escaping local/temporary owners, general
references and mutable pattern bindings retain conservative U0001 boundaries;
an unlisted parameter source is rejected. The known stage0 Match-result loan
omissions and corresponding preserved examples are recorded in the
[pattern contract](tests/patterns53/CONTRACT.md).

Direct Error/Utf8Error vector, Optional and tuple storage, aggregate fields with
Optional/Tuple/Result/Heap payloads, arrow catch, `io.readLine` and `fs.writeText`
remain outside this scope. The complete ten-call list and original standard-error
I/O oracle are in the [frozen contract](tests/errors51/CONTRACT.md). The batch51
literal [amendment](tests/errors51/semantic-amendment.json) is historical evidence;
the original hexadecimal fixture was restored in batch52.

### Byte values and text reads

`byte` is a Copy unsigned 8-bit value. A single-quoted literal has a fixed
byte type; it is one ASCII character or one of `\n`, `\t`, `\r`, `\0`,
`\\`, `\'` and `\"`. Raw TAB, CR, NUL and DEL are accepted; raw newline,
non-ASCII characters, empty/multiple characters and other escapes are E0020.
Byte output is the decimal numeric value.

Integer literals and supported literal arithmetic expressions take byte
context from annotations, parameters, returns, fields, vector elements or
a typed comparison/arithmetic operand. Ordinary int variables and byte
literals do not implicitly change type. Type inference can inspect a typed
right operand without moving its runtime effects before the left operand.
A byte-context literal outside 0..255 is E0003. Constant field declarations
defer numeric range checks and fixed byte-to-int fitting until constructor
instantiation, matching stage0.

`int(byte)` widens explicitly; `byte(int)` checks its value and panics
P-CONVERT outside 0..255. Identity `int(int)` and `byte(byte)` conversions
are supported. Arithmetic uses the existing checked/wrapping u8 runtime
operations; overflow, division by zero and invalid shift width retain the
stage0 panic categories in both modes.

String/str indexing checks bounds and copies one UTF-8 **byte**, including
a continuation byte or NUL. It does not decode a Unicode scalar. Index
arguments accept int or byte, while `Vec.reserve` still requires int.
The receiver remains protected during index evaluation. The materialized
byte immediately detaches from its owner and can survive later movement or
replacement of that owner. Temporary String receivers live through the
access. Text indexing is read-only. Text slices may be bound locally; views
into an owned value keep that owner unchanged while the binding is in scope.

### Sink parameters

`name: sink T` uses the existing supported type shapes, including String,
vectors (also Vec[Vec[int]]), structs, flat String tuples, supported Optional
and Result values, Maps, Sets, Deque[T] and Heap[T]. It adds an ownership
mode, not new payload or container forms. Owning arguments move; Copy arguments
remain copies and may be reused. A sink parameter is still a read-only binding.

Calls evaluate arguments left to right. A consumed local is marked moved
immediately, while its owning staging temporary survives until the call runs;
the caller clears that temporary after transfer. If a later argument returns
or propagates an error before the call, ordinary temporary cleanup releases
the staged owners. Callees release sink parameters on normal fallthrough and
early returns, or transfer a returned owner and clear the parameter.

An earlier borrowed argument blocks a later conflicting sink move (E0102);
an earlier sink move blocks a later read (E0402). An indexed modifying receiver
also blocks a conflicting consuming call (E0403). A returned-borrow clause
cannot name a sink parameter (E0304). Existing restrictions on references,
inout arguments, type shapes and borrow lifetimes continue to apply.

### Ownership boundaries

Ordinary string literals are `str`. Binding, assigning, returning or explicitly
initializing a String field from a literal requires `.toString()`; only a
String field's constant default has a special literal conversion. String
arguments may borrow a str view for a call. Local view bindings keep the owner
unchanged in their scope; borrowed returns must carry permitted `of` sources.

Owned locals move into bindings, assignments, constructors, returns and sink calls.
Ordinary parameters, output, comparison, len and clone borrow. Moving out of
a field or a read-only parameter is E0401; moved-value reuse is E0402.
Modification through a read-only place is E0014; a conflicting push receiver
is E0403, including sibling fields of the same root. Earlier call arguments
retain their borrows until the call and conflicting later moves are E0102.
String temporaries remain alive through the statement; short-circuit branch
temporaries are cleaned inside their branch. Locals are cleaned on return,
break/continue and scope exit; moved sources are zeroed before later cleanup.

Loop move checks reproduce stage0's conservative second body pass, including
moves before a syntactic break/return. Reinitialization restores availability.

Vectors accept `int`, `byte`, `bool`, `str`, `String`, user enums, named structs
and the single nested form Vec[Vec[int]], including owned enums/structs with String or
supported Vec fields. Nominal enum/struct
identity is preserved in the element type. A vector owns its buffer even
when its elements are Copy; a struct containing a vector is therefore owned.
Whole vectors move into bindings, assignments, fields and returns, while
ordinary vector parameters borrow read-only.

Owned elements move into vector literals and push; the transferred source is
cleared and later reuse is rejected. A `Vec[String]` element must already be a
`String`; no `str`-to-`String` conversion is implicit. Drop recursively releases
initialized elements before the buffer, and clone creates independent element storage
through String, Vec and struct fields. Indirect recursive types such as
`Node { children: Vec[Node] = [] }` are supported; direct by-value cycles
remain E0017. Internal struct clone helpers do not add a public built-in
`struct.clone()` method.

Reading a Copy element returns an independent value. Copy-element writes,
including nested struct-field and arithmetic compound assignments, require
a mutable place and check bounds.

Reading an owned element produces expression-local read-only access. It can
be projected through fields, read by output/comparison/len, passed to an
ordinary read-only parameter, or explicitly cloned when the selected value
is String or Vec. The borrowed slot is not an owning temporary and is never
independently dropped or cleared. Indexing never implicitly clones its
element. Its original root remains protected while
the borrow is needed; a temporary owning receiver remains alive through the
statement. Copy field reads, len and completed clone results detach from the
root, allowing later mutation such as `v.push(v[0].clone())`.

For a direct immutable read-only `[]OwnedStruct` parameter, `items[i]` may
initialize an inferred read-only alias; its foreach element can supply the
same alias. `let` and `var` aliases and further inferred alias chains retain
the slice parameter as their owner. Reads, ordinary borrowed calls and permitted
borrowed returns preserve that source. `var` does not grant mutable access:
field writes are E0101, supplying an owned inout argument is E0404, and whole
reference rebinding is U0001. An explicit owned annotation cannot take the
aliased element's ownership (E0404).

Persistent aliases of local owning Vec elements, temporary collection elements,
Map keys and other iterated owned elements remain U0001. Using a borrowed slot
as an owned return, push argument or typed vector element is E0404; moving an
owned field out of it is E0401. An arbitrary user struct still has no built-in
clone method (E0010). Owned-element replacement and mutation remain unsupported
except for writable inner Vec[int] places of Vec[Vec[int]]. Taking from an
owned indexed element, explicit general references and broader borrowed-element
returns remain separate boundaries.

Out-of-range index operations raise P-INDEX. `reserve` requests a minimum
total capacity without changing length; negative or overflowing capacities
raise P-CAPACITY. Copy reads materialize a value before later operations,
so `v.push(v[0])` does not retain an element borrow across the push.

`Vec[T]{}` supplies the element type explicitly. Empty `[]` requires type
context; a nonempty literal uses context or its first element. Enum cases
receive vector-element context in literals and push arguments. A vector field
may default to `[]` or `([])`; nonempty literals and typed constructors are not
constant field defaults. Literal storage is allocated before evaluating its
elements, and indexed assignment evaluates the RHS before the target, matching
stage0's evaluation order. Receiver/argument checks preserve root ownership
during calls and assignments.

Four accepted stage0 boundaries remain explicitly U0001 here:

| Manifest case | Unresolved stage0 behavior |
| --- | --- |
| `unsupported_loop_condition_move` | A repeated while condition consumes an outer owner; a later evaluation can read the cleared owner. |
| `unsupported_comparison_borrow_move` | The right comparison operand consumes the owner borrowed by the left operand. |
| `unsupported_vec_index_receiver_move` | Evaluating an index consumes its vector; bounds checking can then observe the moved-from descriptor. |
| `unsupported_vec_reserve_receiver_move` | Evaluating a reserve argument consumes its vector; reserve then operates on the moved-from descriptor. |

The manifest and summary retain all four minimal sources and reasons.
Stage0's observed results at these boundaries are not correctness oracles.

Three additional conservative U0001 fixtures protect an outer owner while
an indexed borrow is used in a comparison, a nested index is evaluated, or
a text index expression consumes its receiver. Stage0 accepts those inputs;
the fixtures do not execute these programs or add new known_gap records.

The principal remaining U0001 boundaries are:

| Area | Remaining boundary |
| --- | --- |
| Nested collections | Vector element shapes outside the admitted recursive type rules, unit elements, and pop whose element lies outside the admitted Optional payload types; supported tuple vectors and their read-only ranges are available |
| Aliases and places | Persistent aliases outside the admitted readonly slice paths, rebinding supported read-only aliases, explicit ordinary-function indexed inout arguments such as f(&v[i]), indexed take, and other explicit-reference/mutable-pattern limits. Indexed collection mutators and returned exclusive-reference receivers are supported by collections73; concrete indexed user inout methods are supported by mapviews75; dynamic indexed inout is E0014 |
| Tuples and aggregate layout | Nested or borrowed/container/Optional tuple elements, owned named tuple elements, tuple fields/Result combinations and destructuring outside their admitted shapes; aggregate fields with Optional/Tuple/Result payloads retain their separate limits; Deque/Heap element and field ownership is supported |
| Owning Optionals | Vec/Map/Set/borrowed-str/unit payloads and other compositions retain their separately documented boundaries; inferred named aliases of an existing owning payload and while-let over an existing owning Optional; Deque/Heap payload ownership follows collections73 |
| Collections and callbacks | Deque/Heap APIs not provided by stage0, Heap clone/default and Deque default; first-class stored/returned/passed-by-name closure values, closures as arguments of anything but `sortBy`/`Map.update`/`Heap.by`, redeclaring an outer captured name inside a closure, and separately documented Map.update limits; saved Heap captures carrying borrows are E0307 |
| Broader language | Other collection APIs, imports after other items, Result fields/nesting, direct standard Error/Utf8Error Vec/Optional/tuple storage, qualified standard-error payload construction, arrow catch, method-owned type parameters and static calls on generic owners, generic structs declaring protocols and payload-less enum Drop; scope/spawn/inferred Join, bounded Channel and dynamic Send/Sync capabilities are supported with the boundaries above |
| Text and numerics | Interpolation outside direct output/format arguments and format specifiers other than `:.N` on floats; integers, floats, radix literals, supported separators and Ordering/totalCmp are implemented; Ordering Ord retains the frozen-reference discrepancy described above |
| Maps and Sets | Bool keys, Map values that carry borrows, `Map.update` on owned or float values, and inserting borrowed keys through stored exclusive-reference collection descriptors. String/str/integer/Id keys, generic key substitution, nonempty Map literals and mutable Map value iteration are supported; mutable Set iteration is E0103 |

Other invalid operations retain their stage0 error categories rather than
being classified as unsupported. String temporary receivers cannot be modified.
The frontend remains a subset of the Rust implementation.

## Implementation

| File | Responsibility |
| --- | --- |
| `digest.yv` | Pure Yavo SHA256 over the original UTF-8 bytes; independently frozen vectors |
| `support.yv` | Owned diagnostics, source identities, byte/scalar coordinates and text/JSON rendering |
| `lexer.yv` | UTF-8-aware tokens, escapes, source spans, newline termination; returns `Vec[Token] ! Diagnostic`; precise lexical ends and JSON-only source snapshots on file EOF |
| `model.yv` | Copy AST nodes; child lists are ranges in shared Program pools |
| `parser.yv` | Aggregate/function/statement/expression grammar, imports, slices, borrows, catch, contextual payload construction and recursive pattern nodes, unsupported boundaries |
| `types.yv` | Resolved nominal, shared unary vector/Deque/Heap, Optional and tuple types within the stated shape limits, shared enum/Optional/Result variant descriptors, nominal standard errors and Utf8Error, bounded tuple signatures, Result pool, field/default checks, cycles/layout order and transitive ownership |
| `codegen.yv` | Places, borrowed/consuming values, Optional/Result wrapping and standard-call Results, user/error payload construction/display, recursive patterns and exhaustiveness matrices, lazy coalesce, propagation, inout/take/pop/sort, move-state joins, cleanup, loop replay and ordered C |
| `driver.yv` | Native build/run options, pinned backend resolution, source-identity protection, explicit argv, stream/exit forwarding and temporary-file cleanup |
| `runtime_source.yv` | Generated runtime-header bytes and pinned backend version for standalone native compilation |
| `main.yv` | Source loading and identities, JSON/text check/build/run frontend dispatch, emit-c and command lifetime |
| `embed_runtime.py` | Deterministic generation and read-only freshness check of runtime_source.yv from the production header and toolchain lock |
| `lexer_test.yv` | Lexer boundary assertions, including owned error propagation and cleanup on normal test returns |
| `tests/` and `bootstrap.py` | Independent behavior/rejection oracles, fixed point and reproducible execution |

Inside the compiler, parsing, checking and lowering still call `fail`, which
renders the first diagnostic in the selected text/JSON mode and exits 1. Lexing
returns an owned `Diagnostic` with code, message and byte start/end; `compile`
uses `try`, and the command entry catches and reports it. All frontend work
precedes creation of backend temporary files. Ordinary driver success and
handled errors return through `command`, dropping owned source/options/C
before `main` forwards a nonzero status. Lexer tests catch failures
and return normally so allocation checks can observe cleanup. Copy metadata
stacks retain capacity and pop only their discarded suffix. Loop exit states
remain in one flat `Vec[bool]` pool.

The [token metadata](examples/token_metadata.yv), [token table](examples/token_table.yv),
[owned token store](examples/owned_token_store.yv), [borrowed token scan](examples/borrowed_token_scan.yv)
and [lexer byte helpers](examples/lexer_byte_helpers.yv) examples remain
executable fixtures from earlier increments.

## Next steps

SH-4's three formal CLI applications were accepted in batch48. Native ordinary
build/run, first-error check JSON, standard error values and shared enum patterns
provide separate SH-3 capabilities. The error test driver is not a new formal
application.

Deque operations, generic Heap element types and saved comparison environments
are delivered in collections73; ordinary methods of generic structs are delivered
in genericmethods74. mapviews75 adds borrowed text keys, nonempty Map literals,
owned tuple slices and indexed user inout methods. arenaid76 adds Arena lifecycle,
generational Ids and complete Map/Set key identity. shared77 adds Rc/Arc ownership,
Mutex/Guard operations and lexical lock cleanup. threads78 adds scope/spawn,
inferred linear Join, structural Send/Sync and whole output statement locking.
channels79 adds bounded Channel, inferred SendError and queue/result ownership.
dyncaps80 adds complete dynamic Send/Sync identity, concrete capability proofs,
one-way erasure and interface/thread/container combinations. Driverjson81 adds
frontend JSON diagnostics to native build/run while retaining opaque run arguments,
source snapshots, output protection and the existing process/cleanup rules.
Driveremit82 adds optional C export to check. Buildemit83 extends native build
with two persistent outputs. Buildtarget84 supports six explicit build targets.
Runtarget85 runs host-matching explicit targets. Cliinfo86 adds help, version
and toolchain status. Process87 moves stage1 onto the C seed and adds
`process.runWith`. The next increment proposes
[`verify`](../docs/process87-next-verify.md).
Remaining work includes
payload-less enum Drop and the separately documented container,
Map/Set and reference boundaries. Method-owned
type parameters, static calls on generic owners, generic type protocol
declarations and generic Send/Sync bounds remain U0001. Prioritize subsequent
increments by Rust-free agent usage and separately frozen contracts; unchanged
original-program coverage remains a measurement alongside those requirements.

String, owned named and container-valued Optionals are delivered. The unchanged
r5/yavo-b/T02 CSV original using `?Vec[String]` is accepted; the final original
corpus sweep remains the source of current complete-program coverage.

The historical batch53 planning snapshot (2026-11-28) recorded 259 remaining
stage0-accepted paths / 156 complete module graphs. Its complete-tuple candidate
bundle covered 9 paths / 5 graphs, Copy tuple Vec covered 6 / 2, and the
generics/interfaces/methods bundle covered 14 / 8. These counts describe that
snapshot and retain its unresolved conditions; actual implementation gains are
measured on the unchanged originals. See the
[historical selection evidence](../docs/subset-planning.md). The preserved
stage0 Match-result escaping/local-owner/wrong-parameter-source examples remain
reference-side loan-propagation issues.

Broader semantics, richer diagnostics, cache/PCH, toolchain
installation and remaining fix/verify/tool entrypoints must satisfy
[their exit criteria](../docs/sh3-roadmap.md) before selfhost becomes the daily
default. Routine batches use Core; Full escalation follows the
[validation-tier policy](../docs/validation-tiers.md). Performance P50 and measured
agent delivery cost remain independent acceptance requirements.

## Historical snapshots

### Historical byte and text-index snapshot (2026-11-23)

The [byte and text-index summary](../compiler/validation/selfhost-byte-2026-11-23.json)
binds source `aecdfe58e6f81b794c48827fa2e49905a59331e5` to baseline
`190f04a` and records **321/321 cases, 119 executable inputs and 10/10
auxiliary checks**, with no skipped checks:

| Case category | Passed |
| --- | ---: |
| Normal programs | 93 |
| Panic programs | 26 |
| Rejected programs | 167 |
| Inputs accepted by stage0 but outside this subset | 28 |
| Boundaries unsupported by both frontends | 7 |

All 119 executable inputs pass Debug and Release fixed output/exit/panic
oracles, separate Rust reference execution and repeated-C byte comparisons.
The summary rehashes all **476 candidate/reference mode binaries** and
binds final source, generated C, commands, toolchain and observed outputs.
Normal exits retain allocation checking. Supplementary development evidence
has separate identities: all 321 checks and 17 new/promoted programs across
both frontends and modes (68 executions), plus 51 independent contract
checks and four review programs across both frontends and modes (16 executions).

All **286 preceding fixture sources are retained byte-for-byte**:
285 manifest entries are unchanged, `unsupported_byte` is promoted to
`byte_literal_basic` with unchanged source, and 35 cases are new.
The original four `known_gap` records are unchanged. The new conservative
text-receiver U0001 case is recorded separately.

There are still **two complete original source files and three source-prefix
workloads**, plus **seven original function fragments**:

| Original input | Bytes / functions | Workload |
| --- | ---: | --- |
| `diagnostic.yv` | 438 bytes | Diagnostic execution |
| Current `model.yv` | 1,599 bytes | Owned AST storage and lifetime |
| Current `model.yv` | 1,599 bytes | Read-only AST content traversal |
| `lexer.yv` function fragments | 7 functions | Classification, UTF-8 leading-byte width and exponent lookahead |

The model grew from 1,581 to 1,599 bytes solely by appending `Byte` to
`BasicType` and `ExprKind`. Existing variants and all payload fields are
unchanged. Each model workload uses the complete current file bytes,
without source rewriting. The existing traversal oracle remains **18594**
for the Program and **20410** for six clones surviving original-owner
replacement; the full gate executes that same fixed oracle against the
current model.

The [lexer helper example](examples/lexer_byte_helpers.yv) extracts
`wordStart`, `digit`, `exponentAhead`, `scalarWidth`, `hexDigit`,
`twoSymbol` and `oneSymbol` byte-for-byte from the production lexer.
All seven also match their baseline function bytes. The receipt binds the
complete lexer hash, each original range/hash, concatenation order,
independent harness and assembled input. Its fixed oracle checks all
**256 byte values**, all **65,536 byte pairs** and **15 exponent contexts**;
the aggregate output is `53, 10, 22, 7066600, 20, 272301, 8` on separate
lines. These are seven accepted function fragments; the complete lexer
still does not belong to the input subset. The four existing data examples
and this helper example make **five published examples**, each
byte-identical to its executable fixture.

Five production frontend sources changed: lexer, parser, model, types and
codegen. `lexer_test.yv` was also updated to replace the old unsupported-byte
assertion while preserving all other old assertions. Its Debug and Release
runs cover ASCII/raw control bytes, seven escapes, positions and malformed
literals. Stage0, shared runtime, toolchain locks, language contract, frozen
specification, bootstrap harness and CI workflow are unchanged.

Complete local Rust suites were rerun: Debug and Release each pass
**145 tests, 0 failures and 1 existing ignored test**, with no filtered tests.
The frozen gate retains **124 passes, 3 unsupported and 2 superseded cases**,
with no wrong or unrun cases. The receipt remains `self_hosted: false`.

[CI run 45126097965](https://github.com/msly/yavo/actions/runs/45126097965) passed **six of six jobs** at
`aecdfe5`. The selfhost gate succeeded on Linux x86-64, Windows x86-64
and macOS arm64. The native Linux job passed **119/119 Yavo-generated C
programs and 3/3 capability probes** with independent GCC ASan/UBSan.
The native Linux archive matched GitHub's size/SHA-256; its actual source,
C, frontend/program binaries and outputs were independently verified,
including all 476 bootstrap mode execution records and the three
original-source workloads. The other five archives have metadata checks only.
LSan is disabled; normal exits use YV_ALLOC_CHECK.

Native Linux artifact **14795972640** contains
**318,163,047 bytes**, SHA-256
`2498ed6dd31fd6b26d68f799a8b584ff569015d6d912c7df6210af50da71ee77`. The verification reads archive bytes and
original receipts without re-executing the archived programs; stage0,
Zig and GCC retain receipt identity checks.

### Historical borrowed-index snapshot (2026-11-23)

The [borrowed-index summary](../compiler/validation/selfhost-borrow-index-2026-11-23.json)
binds source `b5dfe9f` to baseline `2604318` and records **286/286 cases,
102 executable inputs and 10/10 auxiliary checks**, with no skipped checks:

| Case category | Passed |
| --- | ---: |
| Normal programs | 84 |
| Panic programs | 18 |
| Rejected programs | 150 |
| Inputs accepted by stage0 but outside this subset | 27 |
| Boundaries unsupported by both frontends | 7 |

All 102 executable inputs pass Debug and Release fixed oracles, Rust
differential checks and repeated-C byte comparisons. The summary rehashes
all **408 candidate/reference mode binaries** and binds the final source,
generated C, commands, toolchain and observed outputs. Normal exits retain
allocation checking. The fresh complete bootstrap receipt supplies the
current-source result; development candidates and their historical draft
outcomes retain separate identities.

All 263 preceding fixture sources are retained byte-for-byte. There are
261 unchanged manifest entries, two unchanged-source promotions and 23 new
cases. The promotions are `unsupported_vec_string_element` to
`borrowed_index_string_storage` and `unsupported_owned_vec_index_copy_field`
to `borrowed_index_token_copy_field`.

There are **two original source files and three source-prefix workloads**:

| Original source | Original bytes | Appended workload |
| --- | ---: | --- |
| `diagnostic.yv` | 438 | Diagnostic execution |
| `model.yv` | 1,581 | Owned AST storage and lifetime |
| `model.yv` | 1,581 | Read-only AST content traversal |

The traversal workload appends 6,769 bytes of helpers/main to the unchanged
model, producing an 8,350-byte input. It reads four Expressions, three
Statements, two Functions and two TypeDecls, including all eight internal
Vec fields. Its complete Program content score is **18594**; six explicitly
cloned vectors retain score **20410** after replacing the original Program.
Those values were calculated independently before stage0 Debug/Release
execution, and the final candidate matches the same fixed output. The model
contains no String data field; the new
[borrowed token scan](examples/borrowed_token_scan.yv) separately exercises
String-bearing Token-shaped elements. All **four published data examples**
are byte-identical to their executable fixtures.

Only `selfhost/codegen.yv` changed among the Yavo frontend sources. The types
and model sources, stage0, shared runtime, locks, language contract and frozen
specification are unchanged. Complete local Rust suites were rerun: Debug
and Release each pass **145 tests, 0 failures and 1 existing ignored test**,
with no filtered tests. The frozen gate retains 124 passes, 3 unsupported
cases and 2 superseded cases, with no wrong or unrun cases.
The receipt records `self_hosted: false`.

[CI run 45121072503](https://github.com/msly/yavo/actions/runs/45121072503)
uses source `b5dfe9feb5c48bd22defd73b01f0b917dfbc2baf`.

**Six of six CI jobs passed.** The frontend gate succeeded on Linux x86-64,
Windows x86-64 and macOS arm64. The native Linux job passed
**102/102 generated-C programs and 3/3 capability probes** with independent
GCC 13.3 ASan/UBSan, with zero failed or unrun programs.

The native Linux archive (ID **14793164785**, **268,118,936 bytes**)
was downloaded and its size/SHA-256 matched GitHub. Its three original receipts,
102 actual source/C/program/output sets, all three original-source workloads,
and frontend/runtime bytes were independently checked. The 408 bootstrap mode
execution records also match the fixed oracles. Stage0, Zig and GCC retain
receipt identity checks; the other five archives have metadata checks only.
LSan is disabled; normal exits use YV_ALLOC_CHECK. TSan was not run.

### Historical owned Vec snapshot (2026-11-23)

The [owned-vector summary](../compiler/validation/selfhost-owned-vec-2026-11-23.json)
binds source `c7be682` to baseline `5f3c2f0` and records **263/263 cases,
90 executable inputs and 10/10 auxiliary checks**, with no skipped checks:

| Case category | Passed |
| --- | ---: |
| Normal programs | 74 |
| Panic programs | 16 |
| Rejected programs | 143 |
| Inputs accepted by stage0 but outside this subset | 23 |
| Boundaries unsupported by both frontends | 7 |

All 90 executable inputs pass Debug and Release fixed oracles, Rust
differential checks and repeated-C byte comparisons. The summary rehashes all
360 candidate/reference mode binaries and binds the final source, generated
C, toolchain, commands and observed results. Normal exits retain allocation
checking. The fresh full bootstrap receipt is the final evidence; development
checks and the two-case fixture refinement retain their separate identities.

All 242 preceding fixture sources are retained byte-for-byte. There are
241 unchanged manifest entries, one unchanged-source promotion from
`unsupported_vec_owned_struct_element` to `owned_vec_struct_declaration`,
and 21 new cases. The old `unsupported_vec_string_element` source remained
unsupported in that batch because it also reads a non-Copy element through an index.

Both original components have byte-preservation proofs: `diagnostic.yv` is
438 bytes and `model.yv` is 1,581 bytes. Only test helpers and an entry point
are appended. The model test populates all four `Program` vectors, including
their internal buffers, and exercises field push, whole-value moves,
returns, reassignment, recursive clone and cleanup. The three published
examples are byte-identical to executable fixtures; the new
[owned token store](examples/owned_token_store.yv) stores String-bearing
Token-shaped values without compiling the original lexer.

Only `selfhost/types.yv` and `selfhost/codegen.yv` changed among the Yavo
frontend sources. Stage0, the shared runtime, locks, language contract and
frozen specification are unchanged from the baseline. Complete local Rust
suites were rerun: Debug and Release each pass **145 tests, 0 failures and
1 existing ignored test**, with no filtered tests. The frozen gate retains
124 passes, 3 unsupported cases and 2 superseded cases, with no wrong or
unrun cases. The receipt still records `self_hosted: false`.

[CI run 45116399319](https://github.com/msly/yavo/actions/runs/45116399319) completed successfully:
**six of six jobs passed** at `c7be68216129dc9f1dad5aad668e2f1382142c1d`.
The Yavo-written frontend gate passed on Linux x86-64, Windows x86-64 and
macOS arm64. The native Linux job passed **90/90 generated-C programs and
3/3 capability probes** with independent GCC 13.3 ASan/UBSan; its failure and
not-run counts are zero.

The native Linux archive (ID **14792570849**, **243,500,405 bytes**)
was downloaded and its size/SHA-256 matched GitHub. Its three original receipts,
90 actual source/C/program/output sets, both original-component inputs, and
frontend/runtime bytes were independently checked. The 360 bootstrap mode
execution records also match their fixed oracles. Stage0, Zig and GCC retain
receipt identity checks; the other five archives have metadata checks only.
LSan is disabled; normal exits use YV_ALLOC_CHECK. TSan was not run.

### Historical Copy Vec snapshot (2026-11-23)

The [Copy-element Vec summary](../compiler/validation/selfhost-vec-2026-11-23.json)
binds source `7881db94` to baseline `ec1d3b7` and records **242/242 cases,
78 executable inputs and 10/10 auxiliary checks**, with no skipped checks:

| Case category | Passed |
| --- | ---: |
| Normal programs | 63 |
| Panic programs | 15 |
| Rejected programs | 136 |
| Inputs accepted by stage0 but outside this subset | 21 |
| Boundaries unsupported by both frontends | 7 |

All 78 executable inputs pass Debug and Release fixed oracles, Rust
differential checks and repeated-C byte comparisons. Normal exits use
allocation checking. The receipt binds the current sources, stage0, fresh
Yavo frontend, toolchain, generated C, executable bytes and observed results;
development candidates are not substituted for this complete run.

All 181 preceding fixture sources are retained byte-for-byte. Of their
manifest entries, 180 are unchanged and `unsupported_vector` is promoted to
`vector_basic` without a source change; 61 cases are new. The original 438-byte
`diagnostic.yv` prefix proof remains in the receipt. The new
[token-table example](examples/token_table.yv) is byte-identical to its fixture;
it exercises Copy token metadata and does not compile the original lexer.

That Copy Vec increment implemented the existing `Vec[T]{}` empty-constructor
contract in stage0, which previously produced E0001. The fix and its regression were confined to
`compiler/src/check.rs` and `compiler/tests/selfhost_blockers.rs`; the shared
runtime, locks, language contract and frozen specification are unchanged.
The summary retains the old constructor probe and the completed suite logs.
Empty vector field defaults still use `[]`; a `Vec[T]{}` field default remains
E0001. Complete local Rust suites pass **145 tests in Debug and 145 in Release**,
with no failures and one existing ignored test per mode. The frozen gate
retains 124 passes, 3 unsupported cases and 2 superseded cases.

[CI run 45103511821](https://github.com/msly/yavo/actions/runs/45103511821)
passed **six of six jobs** at `7881db94`. The selfhost gate succeeded on
Linux x86-64, Windows x86-64 and macOS arm64. The native Linux step passed
**78/78 Yavo-generated C programs and 3/3 GCC 13.3 ASan/UBSan capability probes**,
with zero failed or unrun programs. Its downloaded archive matches GitHub's
size/SHA-256. Actual source/C/frontend/program/output bytes, fixed oracles
and bootstrap-to-sanitizer identities were independently verified. The other
five archives were checked as metadata only. LSan is disabled; normal exits
use YV_ALLOC_CHECK. All source and verification identities are in the Vec summary.

### Historical String snapshot (2026-11-22)

The [String ownership summary](../compiler/validation/selfhost-string-2026-11-22.json)
records **181/181 cases and 10/10 auxiliary checks**, with no skipped checks:
45 normal programs, 10 panic programs, 105 rejected programs, 14 inputs accepted
by stage0 but outside this subset, and 7 boundaries unsupported by both
frontends. All 55 executable inputs pass Debug and Release fixed oracles,
Rust differential checks and repeated-C byte comparisons, with allocation
checking enabled.

All 138 preceding fixture sources are retained byte-for-byte. Two owned-value
declarations moved from unsupported to run without changing their source;
43 cases were added. The original 438 bytes of `diagnostic.yv` are a verified
prefix of a fresh test source with only a standalone main appended. The receipt
binds the original, suffix and assembled source separately; the component
executes correctly in both modes.

In that String increment, Rust language semantics, the C runtime, locked
toolchain and frozen specification were unchanged. The first CI run exposed
a concurrent PCH cache publication bug: rewriting identical runtime-header bytes changed their
mtime and invalidated another producer's PCH. The cache fix publishes the
header once, preserves its identity, and versions the PCH cache namespace.
Complete local Rust suites were rerun after this fix: Debug and Release each
passed 144 tests, with no failures and one existing ignored test. Rebuilding
stage0 and rerunning the selfhost gate again passed all 181 cases and 10 checks.
Three native CI jobs execute the new selfhost gate. A separate Linux step
recompiles the actual Yavo frontend's generated C with GCC ASan/UBSan; source
and capability checks are required.
[CI run 45044246299](https://github.com/msly/yavo/actions/runs/45044246299)
passed all six jobs at `81614a9`; the selfhost gate succeeded on all three
platforms. The new Linux sanitizer step passed 55/55 programs and all three
capability probes. Its native archive's size and SHA-256, actual source/C
identities, and program output bytes were independently checked. LSan is
disabled; normal exits retain allocation checks. Other artifact checks cover
metadata only. The String summary retains both CI attempts and all source
identities, including the first failed run and the cache fix.

The [Copy aggregate summary](../compiler/validation/selfhost-aggregates-2026-11-22.json)
retains its 138-case baseline and
[CI run 45025445954](https://github.com/msly/yavo/actions/runs/45025445954).
The earlier [SH-1 summary](../compiler/validation/selfhost-sh1-2026-11-22.json)
retains the 72-case baseline. These counts are tested behaviors, not a
self-hosting completion percentage.


## Verify

`yavo verify main.yv --stdin input.bin --expect-stdout expected.bin --json`
checks the source, runs the pinned Zig version probe, builds the requested
target and runs it on a matching host. Assertions compare raw stdout and
stderr, including embedded NUL bytes. Each invocation creates a fresh directory
under `target/yavo-verify` or `--output-dir DIR` and publishes `report.json`
by rename. Relative report and artifact paths resolve from the invocation working directory.
With `--json` or `--json-diagnostics`, stdout contains that report.
The program's own output is recorded inside the report.

| Option | Effect |
| --- | --- |
| `--target NAME` | Builds the named target. The ordinary tests require a matching host OS and CPU. |
| `--stdin FILE`, `--expect-stdout FILE`, `--expect-stderr FILE` | Snapshot the supplied bytes before execution. |
| `--no-run` | Builds the program and skips target execution and sanitizer probes. |
| `--timeout-ms N`, `--build-timeout-ms N` | Bound individual executions and compiler invocations. Defaults are 5,000 and 120,000 ms respectively. Each accepts 1 through 3,600,000. |
| `--sanitize` | Qualifies address/undefined and thread instrumentation on the host. Each profile must execute a clean binary and detect every injected defect before it can test the application. |
| `--reproducible` | Starts two frontend processes on the source snapshot and rebuilds with independent, initially empty local and global Zig caches. Compares artifact bytes by SHA-256. |

A failed or timed-out required check sets exit 1. Missing audit evidence, absent
toolchains or unavailable runners yield exit 5 when the other required checks
have no failures. Progress and the scope of each result are recorded per check.
The streams are redirected to files. The JSON text preview retains up to 4 MiB
per stream, while hashing currently reads each entire file into memory.
Temporary disk and peak memory usage therefore depend on the full output size.

## Fix

`yavo fix main.yv [--dry-run] [--json | --json-diagnostics]` uses the current
compiler executable for every trial. It needs a writable temporary directory.
Checks use the original UTF-8 bytes and require no Zig installation. If the checker subprocess cannot start,
`fix` exits 4 and includes the `process.Error` value in stderr. An I/O error
includes the numeric error code returned by the operating system.

| Repair | Publication rule |
| --- | --- |
| Unused bindings, unused standard imports, missing explicitly named standard modules | Recheck the combined edits. If that leaves an error, hold back the entire group. |
| Ownership of a field, the source of a returned borrow, a conflicting receiver argument | Recheck each candidate separately. The caller chooses among the surviving alternatives. |
| User-module import | Emit `U0001` and leave all project files in place. |

The `yavo-fix/1` report binds source, preview and actual result by SHA-256. Each
patch has its own hash over its ordered UTF-8 byte edits. `check --json`
exposes verified edits on their single-file diagnostics. The frontend retains
its first-hard-error semantics. A second error elsewhere can withhold a candidate.
Dry runs keep the original diagnostics and exit 1 if the input still has an
error. Applying an automatic repair returns 0 when the edited file checks.
Invalid UTF-8 returns 1 with hashes of the original bytes. File inspection
errors return 2 and publication failures return 4.

Before replacing the file, the driver rechecks the preview and verifies
the file identity, metadata and original bytes. It preserves POSIX permission
bits, refuses read-only files, symlinks and multiple hard links, and commits by
renaming a flushed sibling file. The platform limits of checked replacement
are documented in the [filesystem contract](../docs/stdlib_contract.md).

## Allocations

`yavo allocations FUNCTION --file main.yv [--json | --json-diagnostics]`
checks the project and reports the allocation effect of the selected function.
Use a function name, a method such as `Item.drop`, or a module-qualified name
such as `util/maths.double`. An instantiated generic can be queried by its
specialization name from the call evidence. The query requires only the compiler
and source files.

| Status | Meaning |
| --- | --- |
| `no_alloc` | All checked operations and reachable callees have a known nonallocating effect under the standard-library contracts. |
| `may_alloc` | At least one checked path may allocate. `has_unknown` indicates whether an opaque path is also reachable. |
| `unknown` | At least one effect is opaque and no checked path has a known possible allocation. |

The query joins both sides of branches and follows recursion to a fixed point.
It includes argument evaluation, callbacks, spawned work and potential cleanup.
Template queries and dynamically selected interface methods stay opaque.
The result applies to the function, excluding process startup and allocator internals.

A successful JSON report uses `yavo-allocations/1`. Each operation identifies its
source location, separates argument effects from the callee's effects, and lists
resolved target functions. Function IDs and generated closure names are local
to each compiler report. Compare callbacks across compilers by their source
locations. Multi-file reports include the entry hash, each
source file's hash and a project hash in depth-first import order. Locations
refer to the same bytes the compiler checked. Successful queries exit 0, rejected
sources exit 1, and usage errors, unreadable entry files and missing subjects exit 2.
