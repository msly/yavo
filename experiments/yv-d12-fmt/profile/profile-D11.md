# D11 attribution probe (not a benchmark)

Run from an empty disposable working directory with Linux/glibc and GCC:

```sh
python3 -B "$PROBE/profile_d11.py" "$TREE_4446805" "$D11_NATIVE"
```

The script checks the exact D11 C seed and executable SHA-256, generates the original
8,192 assertion case with D11's driver, and inserts stage probes only into a temporary
copy of the generated C. It builds that copy with GCC -O0 and the production runtime,
including YV_ALLOC_CHECK. These observations locate live objects and allocator effects;
**only the separate unmodified, matched native executables count for performance**.
It checks successful exit and byte-identical stdout against D11 for the 1,048,590 B
case, selfhost/codegen.yv and four checks of the generated file in one invocation.
The 4-file probe repeats the same path; it is not the independent batch-size benchmark.

`rss_kib` is current resident pages from /proc/self/statm at a stage boundary. This coarse
counter is approximate, not the exact peak. hi_kib is getrusage(RUSAGE_SELF).ru_maxrss;
the pre-exec Python process can contribute to its initial value, so ignore low-end
high-water readings for attribution. mallinfo2's uordblks+hblkhd is a glibc arena/mmap
accounting proxy, not live application bytes. fordblks counts free heap, including
space glibc retains for reuse, not all necessarily resident. Vectors report actual
length x sizeof(element), separate from reserved capacity and text payload.

For the D11 1 MiB input, current RSS (KiB) observed:

| Read | Lex 1 | AST 1 | Drop AST 1 | Atoms | Render | Lex 2 | AST 2 | Drop AST 2 | Exit file |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
|2576|21900|43532|22596|25164|26196|42628|79268|79268|62440|

Each of the two full token vectors contained 106,504 x 152 B = 16,188,608 B of
elements (19,922,944 B reserved) plus 98,311 nonempty token text allocations
(587,641 logical bytes, 2,621,608 B malloc_usable_size, excluding allocator
metadata). Per parse, 90,112 expressions and 8,192 statements at 216 B each
occupy 21,233,664 B combined, before auxiliary pools. The 114,696 x 24 B
atoms take 2,752,704 B and are dropped before the second lex.

The first AST **already dies** before layout. Both full token vectors overlap
with the second AST. Releasing the second AST drops the glibc in-use + mmap
proxy by roughly 30 MB, yet the observed RSS stays level. After releasing both
vectors and source/output that proxy drops to 22,608 B while observed RSS
remains 62,440 KiB. High RSS alone does not prove a leak, nor does lowering a
logical vector size guarantee the same reduction in OS high-water RSS.
