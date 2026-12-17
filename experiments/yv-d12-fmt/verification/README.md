# D12: differential verification, separate from performance

Linux x86-64, full checkout (including the D10 Git object and frozen corpus),
Python 3.10+, host cc, and the pinned Zig installation. Set YAVO_HOME to the
parent of the toolchains directory. Run **outside** performance measurement:

```sh
python3 -B experiments/yv-d12-fmt/verification/compare.py \
    "$D11" "$D12" "$D10" --tmpdir "$SCRATCH" > replay.json
```

Use three distinct native compilers in that order. SCRATCH is an existing
directory with at least 3 GB plus 384 MiB free. The D11 CLI gate additionally
requires 3 GiB plus 32 MiB. Only a new temporary directory is used for build
outputs, isolated Zig caches and fixture files. Python, cc and Git are test
tools, not formatter dependencies.

1. Compare D11 and D12 exit status, diagnostic bytes (including locations),
   empty stdout and input snapshots after each failed invocation, both alone
   and after 32 pending changes in a multi-file check followed by another
   error. Includes FIFO, final link, syntax/encoding failures, the lexer,
   layout, input and output budgets and first-error precedence. Independent
   controls cover changes after a NUL byte, a UTF-8 scalar split across
   chunks, and a clean-looking file that must still fail the parser.
2. Check the SHA-256 of the original 622-file manifest and every input.
   Compare status, stdout and stderr of plain check, JSON check and emit-c
   with the original accept/reject classification. For accepted inputs
   compare all emitted bytes; rejected inputs must not create a C file.
   Each ordered digest hashes JSON lines of path, status and three SHA-256
   digests: stdout, stderr and C (empty when absent).
3. Build the real NDJSON converter with each native compiler (Release, no
   Yavo memo), compare emitted C, and exercise both executables against
   the existing 62-case suite. Compare an E0001 build failure including
   absence of output. Binary hashes are recorded, not used as a gate.
4. Replay the original D11 CLI, budget, independent lexical/semantic and
   local-module tests with the candidate. Require the recorded D11 final
   results, including exact output hashes and generated-C observations.
   The binary identities are recorded separately. D10 checks and emits
   the before/after copies; it is not a formatter. These acceptance counts
   measure frozen samples, not line coverage or peak memory.
