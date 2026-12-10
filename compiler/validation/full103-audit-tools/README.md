# Full103 evidence audit tools

These readers audit run `48527428018`, producer commit
`415faae8a563affb0be0e222987b5d691c2e36bd`. They read archived evidence and never
execute downloaded binaries or scripts. Python 3.11+ and Git are required; no
third-party Python packages or Rust/Zig/GCC execution is needed.

| Entry | Scope |
|---|---|
| `audit.py` | One platform's `full-fixtures` and `full-native` ZIPs: official digest/size, CRC, complete member indexes, nine inner tar packages, frozen semantics, bootstrap, CLI streams, original programs and destructor observers |
| `frozen_archive.py` | Imported independent checker for all 2,241 semantic cases; not a standalone entry |
| `finalize_linux.py` | Optional cross-binding of the Linux Full report with an already audited sanitizer report and identical final environment bytes |
| `prepare_delivery.py` | Delivery-index assembler: reads final official metadata, the three platform audit reports and the Linux sanitizer report; performs no network access |
| `dependency-contract.json` | Exact source revision, hashes of the 14 actually imported repository Python modules and required data roots |

`reader-provenance.json` and `reader-versions/*.py.txt` preserve the sources used
for each unchanged platform report, including the original Linux finalizer.
They are provenance snapshots; use the top-level scripts as portable entries.
The manifest records their lineage and exact byte hashes.

## Source and artifact inputs

Run from a repository root whose `tools/ci`, `selfhost`, `compiler/runtime` and
`compiler/toolchain.lock` match the producer commit. The reader refuses changed
oracle source. Git must retain that commit: fixture bytes, documents and the 622
original sources are read from its blobs. If current development changes those
files, use a detached worktree at the producer commit and invoke these readers
by their absolute paths from the later checkout.

Keep the downloaded ZIPs and their official artifact metadata. Offline replay
uses those existing bytes; expired upstream artifacts cannot be recreated from
their digests. The retained combined metadata is
`compiler/validation/full103-ci-metadata-2026-12-10.json`. `audit.py` accepts this
bundle or a raw GitHub artifacts API response.

```sh
python3 compiler/validation/full103-audit-tools/audit.py \
  --platform ubuntu-24.04 \
  --metadata compiler/validation/full103-ci-metadata-2026-12-10.json \
  --output-dir build/full103-current-full-audit
```

Use `windows-2025` or `macos-15` for the other platforms. `--prepare-only` loads
the trusted contracts without accessing the network. Explicit `--download`
fetches missing ZIPs through nightly.link and accepts them only when the separate
official GitHub digest and size match; it fetches the public artifacts API once
only when the selected metadata file is absent. Generated reports and member
indexes remain in `--output-dir`, never in this tool directory.
The fixed producer check-suite is `131182461953`. If a run-name download returns
404, the reader uses the service's public suite/artifact-ID GET route and records
both responses in `download-transfers.json`; signed redirect query parameters
are not retained. Download transport failures do not change CI conclusions.

```sh
python3 compiler/validation/full103-audit-tools/finalize_linux.py \
  --output-dir build/full103-current-full-audit \
  --sanitizer-audit compiler/validation/full103-linux-sanitizer-archive-2026-12-10.json
python3 compiler/validation/full103-audit-tools/prepare_delivery.py \
  --metadata compiler/validation/full103-ci-metadata-2026-12-10.json \
  --output-dir build/full103-delivery
```

## Evidence boundary

The complete semantic inventory, available raw commands/streams, C and binary
identities, five original-program groups and two destructor-observer runtimes
are checked against frozen inputs and actual archive bytes. All preserved CLI
command logs are scanned, including records omitted from the top-level receipt.
Windows short paths and macOS path aliases are preserved from original command
environment inputs rather than reconstructed from canonicalized `cwd` alone.

The verify/fix/allocations gates retain summary receipts, not every subprocess
record or temporary product. The process child-build logs were deleted by its
original temporary-directory lifetime. Original-corpus evidence retains
classifications and first diagnostics rather than complete process streams.
External compiler-tool bytes, historical inode/FIFO identities and live timing
are not fabricated. Missing items and these limits remain explicit in reports;
`passed_with_explicit_evidence_limits` denotes a static evidence audit, not a new
execution of the gates. Dedicated application, cache, data-CLI and sanitizer
packages have separate audits.
