# Read-only formatter: independent Linux replay

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

Run from a Git checkout containing the D10 base object and the D11 test
harness. Use the unmodified D10 compiler as the independent observer. Both
executables are local paths. Python, Git and cc are test tools only.

```sh
python3 -B experiments/yv-d11-fmt/verification/check.py \
    /path/to/d11/yavo /path/to/d10/yavo > "$TMPDIR/d11-verify.json"
```

The harness retrieves original blobs with Git, checks the frozen SHA-256
manifest, and passes only temporary copies to the native formatter. The
formatted copies are separate files created by the harness, never edits to
the checkout. The manifest includes the nine positive and nine malformed
byte strings embedded in the test as well as all 88 tracked files matching
`std/*.yv`, `selfhost/*.yv`, and `examples/*/*.yv` on 6d4874b.
Nested historical attempts and selfhost/tests are **not** part of this
denominator. These are corpus acceptance counts, not code coverage.

## Observed on Linux x64

* 17/17 std, 35/35 selfhost (including generated sources), 36/36 example
  files and 9/9 extra inputs accepted and idempotent. Of 97 files, 38
  changed in stdout only. Multi-file checks reported precisely those 38
  in order (3) and subsequently no differences (0). File SHA-256, inode,
  mode and mtime were unchanged. Both forms of the command rejected each
  of nine malformed files (1, E0020, no stdout).
* Independent byte scan: 222,330 non-trivia atoms including 6,724 whole
  string literals and 448 byte literals; 1,159 line comments, 24,238 LF or
  CRLF boundaries in sequence, and 2,294 brace-adjacency decisions
  preserved. Interpolations, quoted expressions, escapes and comment
  trailing spaces are compared as original bytes, not decoded values.
* All 25 valid entry points checked and lowered before and after with
  D10 (16 examples, 2 selfhost, 7 controls). The syntactically valid
  missing-Reader negative still fails type checking with E0001. In the
  25 pairs of generated C, 19 were identical. Six differed only in 153
  runtime source columns: each changed coordinate was checked against
  the same character and non-space prefix on the same source line.
  D10 uses its embedded std when checking programs; this is not a build
  against a newly embedded reformatted std.
* D10 generated C compiled with host cc, -O1, -fno-strict-aliasing and
  -DYV_ALLOC_CHECK ran the original application checks on each side:
  yv-search 67/67 twice (matcher source changed), ndjson-to-csv 62/62
  twice (already formatted). The extra Point and Wrap[Wrap[int]]
  constructors versus spaced Upper and flags[0] control blocks produced
  exactly `7:11` on both runs. Linux permissions affect search case counts.

See linux-x64.json for executable hashes, per-file output hashes, the
changed-file inventory and paired generated-C hashes. Rebuilt binaries may
have different hashes. Scratch directories are scoped to this test run.
