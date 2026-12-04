# Ordinary build/run JSON contract, batch 81

The expectations in `cases.json` are frozen from source bytes, the unchanged
diagnostics50 oracle and the existing driver49 process contract before any batch81
candidate output is inspected. `freeze.json` binds this contract, the source
catalog, source-only prefix oracle and all referenced fixture bytes. Probe and
runner implementation identities are recorded separately in each receipt.

## CLI and first-error prefix

`build` and `run` accept one `--json` or `--json-diagnostics` before or after the
input. Repeated or mixed diagnostic flags before `--` are usage errors (exit 2,
empty stdout, usage diagnostic ending in LF). `-o` consumes its following string
literally, including `--json`. Run's existing `--` separator makes every following
argument opaque. This separator is a selfhost contract, not a Rust CLI claim.

After a readable UTF-8 source is compiled, stdout begins with exactly one compact
UTF-8 `yavo-diagnostics/p0` document and LF. Its field types, source order, hashes,
UTF-8 byte ranges and scalar columns are those of the frozen independent
diagnostics50 oracle. Frontend errors exit 1 with no stderr, backend call,
temporary artifact, cache entry or output replacement. Missing/invalid-UTF-8 root
input exits 3 with `cannot read input\n` on stderr and no JSON. Lexical, parser,
type, ownership, module-read and module-frontend failures retain their first-error
identity. POSIX FIFO rendezvous changes root/module bytes after loading and proves
that diagnostics use the captured bytes rather than a later filesystem read.

Success JSON is a frontend result. It is emitted and flushed before the backend
starts. Output guards, toolchain failures, child exit and cleanup failure retain
their existing driver statuses and stderr. A native backend rendezvous waits for
the harness to validate the live stdout prefix before permitting child execution.
This establishes ordering independently of the final concatenated stream.

## Native effects

Real locked-Zig cases cover Debug/Release, default/explicit output, Unicode and
spaces in paths, replacement of ordinary output, both flag spellings, opaque
arguments, stdin, stderr, application output that itself looks like JSON, and
exit 7. Three exact-source replays explicitly replace the earlier JSON CLI
rejections while their historical frozen files remain unchanged.

A small isolated native probe records backend/child argv as length-prefixed UTF-8.
It supplies controlled raw backend bytes, nonzero exits, missing child output,
POSIX signals, and unexpected temporary residue. Its raw child records stdin
unchanged, writes stdout bytes `7b226368696c64223a747275657d0a524157ff000a`, writes
stderr bytes `455252fe000a`, and returns 7. JSON parsing applies only to the first
document plus LF; every subsequent byte is application output and must match the
authored raw tail exactly. Backend stdout/stderr are routed to driver stderr as
in driver49. Failed cleanup returns 4 and preserves unknown residue.

Every case protects an unrelated temporary-root neighbor and isolated program
cache. Guard cases preserve exact source bytes for root/module output aliases,
dot aliases, hardlinks, and POSIX symlinks, with no backend invocation. Read,
usage and frontend failure cases preseed output so accidental replacement is
observable. Actual backend argv must contain the existing Debug/Release flags
and must not receive diagnostic CLI options.

## Evidence boundary

The formal gate accepts the actual stage1 and final stage2 identities from a
successful bootstrap receipt with C and binary fixed points and unchanged bound
inputs. A Core receipt suffices; this gate does not claim full language inventory
coverage. `--candidate` and optional case selection are always preliminary.
Real Zig builds and controlled native backend cases are counted separately.
Windows excludes the two FIFO snapshots, source symlink case and two POSIX signal
cases; other cases are mandatory. Frozen expectations are never regenerated from
compiler output. Independent negative controls must reject damaged JSON, source
identity, raw tails, stderr and status before compiler acceptance begins.
