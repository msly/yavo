# D36: replay the offline standard-library index

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

This documentation/tooling branch starts at the D31 integration commit
`0fa2b6a44133c0a844387f50ad2f32f76364d67e`. No compiler/stdlib source,
seed, runtime, installer, release or CI behavior is changed. The D32–D35
inference candidates and original evidence stay outside this branch.

The single generated index is in the existing archive root
`AGENTS.md`; the repository API entry links to it. The generator uses
the embedding tool's authoritative ordinary-module inventory and refuses
to operate on stale embedded source. Compiler-provided bindings
are described separately in the guide; named overlapping modules contain
both implementation kinds, but the generated table covers source
declarations only. Visibility is not a stability promise.

## Reproduce locally

From the current public checkout; no D31 branch or private bundle is needed for these checks:

```sh
python3 -B tools/seed/embed_std.py --check
python3 -B tools/seed/agent_api_index.py --check
python3 -B tools/release/test_release.py
```

Before any work, choose a guarded private `OUT` with projected free
space above 3 GB and 150,000 free inodes on every relevant mount. The
maintainer generator is offline. Reading and using the packaged guide
does not require Python.

For archival comparison only (not runnable from this snapshot alone), the historical Linux archive gate used the existing D31 seed build output
directory and the previously installed pinned Zig 0.17.1. Do not run a
new seed build just for this gate. Set `YAVO_HOME` to the pinned local
toolchain's home. Cache and temporary paths must be private and on the
guarded mount.

```sh
export TMPDIR="$OUT/tmp" ZIG_GLOBAL_CACHE_DIR="$OUT/zig-global" \
 ZIG_LOCAL_CACHE_DIR="$OUT/zig-local" LC_ALL=C
mkdir -p "$TMPDIR" "$ZIG_GLOBAL_CACHE_DIR" "$ZIG_LOCAL_CACHE_DIR"
python3 -B experiments/yv-d36-api/package_check.py \
 --existing-seed "$D31_SEED" --scratch "$OUT/packaging"
```

The gate creates a Linux **local trial**, never a release: no tag or
upload is involved and the archive metadata says `unverified`. It
checks the unchanged archive contract and verifies exact guide and
compiler bytes. The existing bundle guide verifier is imported from
its pinned D31 implementation (copied to a private mirror for sparse
checkouts). `--manifest-only` is a lower-cost fallback, and deliberately
does not report guide execution or Hello runtime success.

The independent coverage checker reads the embedded payload literals,
not the generator's module list, and compares the public declarations.
For representative programs and native rejection diagnostics on D31,
pass the original compiler, and use a local C compiler to run code it
emits. This does not warm another Zig cache.

```sh
python3 -B experiments/yv-d36-api/verify.py \
 --compiler "$D31_SEED/yavo" --scratch "$OUT"
```

The checks mutate isolated copies only. A missing module/function or
stale signature must fail read-only verification, and repeated
generation must converge byte-for-byte. The verification report
distinguishes this from the other test that uses the unchanged bundle
pipeline and runs all 12 historical guide cases with Zig.
