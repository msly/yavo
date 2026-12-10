# Complete original specification retirement (spec104)

`tools/ci/spec_retirement.py` consumes the unchanged 129-entry
`yavo-tests/MANIFEST.json` with two independently qualified self-hosted frontends.
`tools/ci/spec_retirement_receipt.py` repeats the same judgments from retained raw
evidence without executing a recorded program. This gate preserves the original
124-entry baseline; it does not regenerate the manifest or its expectations.

## Frozen authority

The authority is commit `82ed3252026e240abb584697727308b5bb95c954`.
`tools/ci/spec104/freeze.json` records 140 original input files: the manifest,
every source and report input, expected fixed programs, the binary fixture,
`conformance_baseline.txt`, `conformance_superseded.txt`, and the original
`compiler/tests/common/fault_alloc.h`. Each retained file was compared with that
commit's original bytes before recording size and SHA-256. The original
conformance and lexer implementation identities are retained as provenance.

`tools/ci/spec104/probes.json` independently extracts the clean sanitizer control
and the address, undefined-behavior and thread defect-injection C programs from
that commit's `compiler/src/verify.rs`. A successful defect control must execute
the original C program, terminate unsuccessfully and identify its expected defect.
The producer and reader bind their complete local Python import closure, runtime
header, toolchain lock, compiler executables and actual Zig/GCC identities.

| Original kind | Entries | Preserved judgment |
| --- | ---: | --- |
| check-pass | 34 | No ERROR diagnostic; check process exit 0 |
| check-fail | 52 | Exact original set of ERROR code/line pairs; exit 1 |
| run-pass | 20 | Exit 0, exact normalized UTF-8 stdout, empty stderr |
| run-panic | 10 | Exit 101, original panic category, any explicitly required stdout/stderr, no sanitizer error |
| run-allowed | 1 | Only the original stdout or single-line panic alternatives; wrong exits, extra output and sanitizer diagnostics rejected |
| run-exit | 1 | Original native argument bytes, nonzero normal process exit and one startup diagnostic; signals do not count as a normal exit |
| fix-auto | 4 | Original full diagnostic identity, actual file hashes, independently applied byte edits, expected lexical tokens, recheck and idempotence; two entries are superseded below |
| fix-candidate | 3 | Unmodified original file, exact candidate inventory, valid nonoverlapping UTF-8 byte edits and an independent check for every candidate |
| report | 4 | Original allocation distinction or actual Windows build/native sanitizer/absent Windows runner evidence |

Every runnable entry executes in both Debug and Release for both frontends. This
extends the entries whose original `modes` defaulted to Debug, while retaining
their declared original modes in each product record. Corresponding generated C
files from the two frontends must be byte-identical. `T-GR8` retains the original
runner-owned C allocation wrapper; the failure is armed only after startup.
`T-S2` materializes and hashes the exact `66ff6f` file in an isolated directory.
`T-S3` preserves `66ff` as native argument bytes on its original POSIX platforms.

Ordinary execution has the original independent 10-second deadline, or the
manifest's 3-second deadline for `T-GR9` and `T-GP5`. Ordinary builds retain a
separate 120-second deadline. The original sanitizer runtime path passes the
manifest's deadline to `verify`; report fixtures retain `verify`'s original
5-second default. Outer report deadlines are 120/360 seconds and the original
sanitizer verification deadline is 600 seconds.

## Baseline and platform classification

The two superseded entries retain the exact dated explanations from
`conformance_superseded.txt`: `T-V1` and `T-GF2` concern two-phase receivers accepted
by the 2026-11-21 decision. The gate still checks their original source. A case
which again satisfies its obsolete expectation is an error, preventing stale
exemptions.

The historical whole-manifest ratchet was limited to Linux x86_64. Other hosts
retain all 129 classifications and explicitly record the original platform
restrictions. They cannot claim that the restricted scenario executed.

| Host | Applicable original baseline per frontend | Explicitly deferred baseline | Ordinary native runs, two frontends | Expected outer commands without external GCC |
| --- | ---: | --- | ---: | ---: |
| Linux x86_64 | 124 | None | 128 | 550 |
| macOS | 123 | `T-R1` requires an actual Linux-only runner configuration | 128 | 542 |
| Windows | 122 | `T-R1`; `T-S3` requires POSIX native byte arguments | 124 | 534 |

`T-GR9`, `T-P3` and `T-R2` were outside the original 124-entry passing baseline.
On Linux, their classification follows actual pinned-toolchain capabilities.
On macOS/Windows the original Linux-specific sanitizer/report requirements are
`not_run`. These cases remain in the inventory and their ordinary runtime
programs still execute where applicable. No original baseline file is rewritten.

## Sanitizer evidence

For each requested pinned-toolchain profile the reader validates the actual
clean-control build and run, original defect C bytes, exact backend flags, binary
hashes, complete stream hashes/lengths, exit/signal and defect marker. A profile
reported as unsupported must retain an actual failed control and must not claim
an application artifact. A successful profile needs every requested defect
control and an independently built and executed application artifact. Missing
ASan does not turn a demonstrated TSan run into an ASan result.

`T-R1` and `T-R2` require an actual PE executable built on Linux. Its Windows tests
remain `not_run` with no `ran_on`, and the overall report remains `not_verified`.
Native sanitizer artifacts must be different from that Windows artifact.

`--sanitizers` adds an independent Linux GCC ASan/UBSan profile. It performs a clean
control, an address defect and an undefined-behavior defect, then compiles and
runs each frontend's original `T-GR9`, `T-P3` and `T-N2` translation units. The last
is the original runtime input to `T-R2`. This adds 17 outer commands and six
native application executions (567 outer commands in the complete Linux gate).
The external profile is recorded separately; it never changes an original
pinned-toolchain `unsupported` classification or supplies missing TSan evidence.

## Production and archive replay

```sh
python tools/ci/spec_retirement.py \
  --bootstrap-output compiler/target/ci/selfhost \
  --output compiler/target/ci/spec-retirement

# Linux external GCC extension:
python tools/ci/spec_retirement.py \
  --bootstrap-output compiler/target/ci/selfhost \
  --output compiler/target/ci/spec-retirement --sanitizers

python tools/ci/package_test_summary.py \
  --input compiler/target/ci/spec-retirement \
  --output compiler/target/ci/spec-retirement.tar.gz --prefix spec-retirement

python tools/ci/spec_retirement_receipt.py \
  --bootstrap-output compiler/target/ci/selfhost \
  --output compiler/target/ci/spec-retirement \
  --archive compiler/target/ci/spec-retirement.tar.gz
```

Producer schema: `yavo-spec-retirement/1`. Reader schema:
`yavo-spec-retirement-verification/1`. Formal execution requires a complete,
current `full-fixtures`/`frozen-fixtures` bootstrap and an actual source-free,
Rust-tool-free environment before and after execution. Development uses
`--selfhost-preflight STAGE1 STAGE2`; its report is permanently `formal: false`,
and the reader accepts it only with explicit `--allow-development`.

Every outer command retains argv (including raw native argument bytes), cwd,
environment overrides, deadline, both raw streams and exact identities. Replays
require integer exits rather than JSON booleans, `timed_out: false`, no launch
failure, a completed owned process tree with no active members, and exact stdin
identity. Work must be a real attempt directory beneath the selected output;
its receipt must be byte-identical to the top-level receipt. All commands,
products, repair snapshots and probe artifacts are inventoried and the portable
archive is rehashed independently.

Each current attempt also carries `work/inputs`: all 140 original frozen files,
plus the freeze inventory, original sanitizer-control inventory and independent
lexical oracle (143 files). The reader compares every copied byte with its bound
input and rejects missing, changed, extra or symbolic-link entries, including
unexpected directories. Unsupported sanitizer reports cannot claim a clean
probe execution after its build failed; any reported demonstrated-tool list must
equal the tools whose actual defect controls succeeded.

The local Python controls preserve the original timeout/mode/native-argument and
fault metadata rejection rules; allowed-outcome and sanitizer exclusion rules;
string/interpolation/newline lexical distinctions; UTF-8 patch boundaries and
overlap rules; and a baseline regression which cannot be erased. Receipt controls
reject forged completion, live process trees, changed native argv, truncated or
rehash-inconsistent inner streams, incomplete command inventories, altered
sanitizer controls and development-to-formal upgrades. The original actual
deadline, post-startup Nth-allocation and invalid-argv programs also remain in
the separate `execution104` gate.

## Retained development evidence

The actual `qualified-seed-fix5-work/run/s1` and `s2` binaries completed the Linux
development matrix in an isolated copy, using real `/usr/bin/x86_64-linux-gnu-gcc-12`
for the external profile. Both frontends retained all 124 baseline passes, with
two superseded and three capability-limited cases each. The run executed 567
outer commands, 128 ordinary native runs and six external instrumented native
runs, and retained 544 artifact identities. All three external capability
controls passed. The independent archive reader reproduced these judgments.

The artifact directory is
`build/spec104-sourcefree/compiler/target/ci/spec-retirement-complete`, with work
attempt `attempt-30a1_znb`. The receipt SHA-256 is
`5b07bab5d87ef932fa4e1ff6ec43a300d0bb3a5c483faf02dbb8672c707f1d84`.
The 105,969,649-byte archive contains 2,247 files and 809 directories; its SHA-256
is `c559e7050aed1809d8eb9ad0b84e8cd11b732fb29c4f7c5c21acbf5ecc8ba66f`.

These receipts remain `development-passed`, `formal: false`. They precede the
uniform proof-envelope update binding `reference_mode`, the producer's actual
formal boolean and the verified bootstrap identity. Their hashes were not rewritten. Formal acceptance must
execute again with the current readers and a current complete Full bootstrap.
The current Python controls pass 17 tests, including the later complete-input
archive and contradictory-capability-report controls.
