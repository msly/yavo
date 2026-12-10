# Runtime and ordinary P0 retirement contracts

These gates replace runtime assertions formerly owned by the Rust integration
test harness. Their original source revision is
`82ed3252026e240abb584697727308b5bb95c954`. They require a complete
`full-fixtures` bootstrap in a source-free environment, with both stage1 and
stage2 independently qualified by the existing Full receipt reader.

## Runtime I/O, fatal writes and Arena

`selfhost/tests/runtime104/freeze.json` binds 15 C/Yavo source inputs and the
scenario manifest. Its SHA-256 is
`023d7001d5d63c37a5877eaa0f62bcffa08cac0ee029a5a2ad2a6248a1fda2d2`.
The original Rust source byte identities and each extraction rule are retained
in this manifest. Candidate C, binaries and output never determine expectations.

| Original contract | Preserved assertion |
| --- | --- |
| `runtime_io_concurrency.rs` C probe | Eight lock/fatal/input modes; exact exit, stdout and stderr; native Debug/Release |
| Concurrent Yavo I/O | Four `readLine` consumers, optional `readAll`, four writers; 2048 UTF-8 records with alternating CRLF/LF, a 70,000-byte long field, an empty record and 800 output records; exact 2850-record multiset |
| `p0_regressions.rs` output failures | Read-only stdout, direct/buffered writes, flush-before-stderr, read-only stderr, both streams failing, Linux `/dev/full`, POSIX EINTR/partial-write retry and zero-write rejection |
| `arena.rs` foreign IDs | `get`, `getCopy`, `getMut`, `remove`, `has`; exact `P-ARENA-ID` exit/output/location, including original column `5:13` |
| `arena_runtime.c` | Concurrent identity uniqueness, slot bounds, identity/capacity/generation exhaustion; original C bytes and exact assertions |

Every Yavo program is independently emitted by stage1 and stage2. Their C bytes
must match. Locked Zig compiles Debug and Release binaries with allocation checks.
Linux additionally compiles every applicable source with external GCC ASan/UBSan
and runs clean, heap-use-after-free and signed-overflow capability controls.

| Platform | Native executions | GCC ASan/UBSan executions | Capability controls |
| --- | ---: | ---: | ---: |
| Linux | 82 | 41 | 3 |
| macOS | 78 | Not applicable | Not applicable |
| Windows | 74 | Not applicable | Not applicable |

The runtime gate makes no ThreadSanitizer, LeakSanitizer or non-Linux sanitizer
claim. POSIX write interception is absent on Windows; `/dev/full` is Linux-only.
The old `YAVO_CC` mock-compiler diagnostic override belongs to the separately
reviewed ordinary-driver contract, not this runtime matrix.

The record comparator uses Rust `str::lines` LF/CRLF semantics, including a final
bare CR. Python's broader Unicode `splitlines` interpretation is not used.
Output-failure commands preserve the original regular capture files, plus the
actual redirection fixture and failed `os.write` precondition. `/dev/full` is
never read. The reader checks each raw command, stdin, stream, exit, redirection,
generated C, executable, tool identity and complete execution inventory.

```sh
python tools/ci/runtime_retirement.py --bootstrap-output FULL --output RUNTIME --sanitizers required
python tools/ci/package_test_summary.py --input RUNTIME --output RUNTIME.tar.gz --prefix runtime-retirement
python tools/ci/runtime_retirement_receipt.py --bootstrap-output FULL --output RUNTIME --archive RUNTIME.tar.gz
```

Use `--sanitizers off` on macOS and Windows.

### Windows source path spelling

The original `compiler/tests/arena.rs:282` normalizes its expected source path
with `path.to_string_lossy().replace('\\', "/")`. The source-free runtime gate
must therefore pass the same absolute source file to `emit-c` with forward
slashes. The compiler embeds the received argument in single-file panic
locations. `source_argument` performs only this spelling conversion; the
producer records the actual argument and the reader requires the exact value,
including when a Linux reader replays saved Windows paths.

Run [48574033651](https://github.com/msly/yavo/actions/runs/48574033651), head
`90219f96863bf7380c7b038098112eb8ae2cab6a`, failed
`foreign-get/stage1/debug/foreign` because its input argument used backslashes.
The actual 153-byte stderr had SHA-256
`0e4999c2c7e07860e2bfd9902071fc322bbe1078e6dba213f6c17c53a429fc91`;
the failed receipt had SHA-256
`e7a127e3752b71337a80287511a5077fdabeb52f65cecc104dfa3d8489f9c480`.
[The frozen regression record](../tools/ci/runtime104_windows_path.json)
retains those bytes as a negative control. No source, `5:13` location, message,
or original forward-slash stderr expectation changed. This failed run has no
completed Windows Full environment proof and is not a three-platform pass.

## Original P0 Debug/Release and allocation checking

`tools/sanitizers/oracle/alloc-check-test-source.txt` retains the exact original
`alloc_check.rs` bytes (SHA-256
`3501f19341772816ed722229ba49c96ad290706d7f7a8935fb417edd5e98fb2f`).
`p0_contract.inventory` supplies the 50 original normal-run sources, frozen
stdout/stderr expectations, null stdin and original `compiler` working directory.
All original `.yv` paths are preserved when invoking the ordinary driver.

The normal-run allocation submatrix contains **50 sources × 2 frontends × 2 modes
= 200 ordinary `build` commands and 200 executions**, plus 100 standalone C
emissions. Original build assertions require a successful exit;
compiler warning streams are retained and permitted, including `run_box`'s
existing return-type warning. Run assertions retain the original zero exit and
absence of `alloc-check` diagnostics and additionally compare frozen P0 output.

The complete gate also includes 15 panic sources in both frontends and modes:
60 further builds/executions and 30 C emissions. Its totals are 130 C emissions,
260 builds and 260 executions, plus 226 diagnostic checks over 113 original
sources. The frozen complete diagnostic vectors and explicit per-source
dispositions are documented in [P0_NATIVE_104.md](P0_NATIVE_104.md).

A native transparent wrapper occupies a private locked-toolchain location and
delegates to the separately identified real Zig. Each call exclusively creates
an argument log, cwd log and copies of the actual private C/header before the
real compiler executes. Replay requires the observed `-DYV_ALLOC_CHECK`, correct
`-O0 -g` or `-O2 -s`, original cwd, requested output, private-source containment,
source equality and temporary cleanup. Both driver exports and backend C must
equal the corresponding standalone C. Windows Debug also binds the PDB.

Six additional native controls (clean allocation, retained live block, counter
underflow in both modes) prove that allocation checking can reject failure with
status 102. The underflow control exercises the counter without performing an
invalid native free.

```sh
python tools/ci/p0_native.py --bootstrap-output FULL --output P0_NATIVE
python tools/ci/package_test_summary.py --input P0_NATIVE --output P0_NATIVE.tar.gz --prefix p0-native
python tools/ci/p0_native_receipt.py --bootstrap-output FULL --output P0_NATIVE --archive P0_NATIVE.tar.gz
```

## Qualification and raw archives

Both producers preserve failed attempts and write the current receipt to the
attempt and output directory. Pure readers check current-attempt equality,
complete raw command inventories and package payloads; they do not execute the
compiler or a candidate executable. Verification files bind the upstream Full
receipt SHA-256, producer receipt SHA-256, complete derived counts and package
payload/metadata hashes. Formal readers reject a Core-only or live-Rust receipt.

Development can explicitly use `--selfhost-preflight STAGE1 STAGE2`. Such output
has `formal: false` and `reference_mode: development-preflight`; replay requires
`--allow-preflight`. A subsequent Full receipt cannot upgrade a preflight result.

Focused tests are `tools/ci/runtime_retirement_test.py` and
`tools/ci/p0_native_test.py`. They cover omitted allocation flags, substituted
optimization modes, mismatched compiled C/header, wrong cwd, leftover private
files, lost/duplicated/interleaved records, invalid UTF-8, changed panic spans,
ineffective fault controls and unquiesced process evidence.
