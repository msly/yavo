# YV-D3: deterministic, resumable file walks

```yv
use std/walk

fn main() {
    var files = walk.start("src")
    while let entry = walk.next(&files) {
        if entry.failed {
            println("cannot walk ${entry.path}: ${entry.code}")
            continue
        }
        println(entry.path)
    }
}
```

* `walk.start(root: str) -> Walker` owns the root and defers I/O until
  `walk.next(state: inout Walker) -> ?WalkEntry`. The root may itself be a
  regular file. Only regular files and errors yield entries. A returned
  `path: String` belongs to the caller and remains valid after the next call.
  `none` stays exhausted. Drop the cursor to stop early.
* `failed == true` carries an OS error number in `code` (e.g. EACCES), -1
  for malformed UTF-8 in a POSIX directory, or -2 for an invalid path
  (including empty or embedded NUL). Continue to process later siblings.
  A failed listing discards the current page and skips the remainder of
  that directory; it does not yield a lossy replacement name. On Windows
  an unconvertible UTF-16 name is an OS conversion error. File **contents**
  and opening a yielded path are the consumer's responsibility.
* Depth first, comparing **siblings** in UTF-8 byte order, not globally
  sorting concatenated paths. Dot files are included; `.` and `..` entries
  are excluded. The supplied root is retained; child names are joined with
  `/` unless the parent already ends in `/`. Names are not escaped or
  normalized. Escape or reject line breaks before writing a line protocol.
* Skip links (all Windows reparse points), FIFOs and special files. Check
  explicit path prefixes too: `link/`, `link/.` and `link/child` do not follow
  a symlink on a static tree. On macOS that includes symlink aliases such
  as `/tmp`; pass a trusted, resolved directory when appropriate. Use normal
  relative or absolute paths, not drive-relative/device/wildcard names on
  Windows. This is **not** a sandbox or snapshot: another process may change
  names, parent components or files between lookup, enumeration and opening.
  POSIX directory opens also use `O_NOFOLLOW`.

## Lower-level operations

`fs.pathKind(path: str) -> int ! fs.Error` returns 1 for a regular file,
2 for a directory, 0 for a skipped object. `fs.dirPage(path: str, after: str)
-> Vec[String] ! fs.Error` returns up to 1,024 sorted **names**, including
links and other special entries; classification is separate. Start with
`""`, then use the previous page's last name as the exclusive cursor.
A short page, possibly empty, ends enumeration on an unchanged directory.

The runtime scans a directory into a max-heap of at most 1,024 candidate
names and closes the native handle before returning. The Yavo walker keeps
one page and one directory path per active DFS level (plus a replacement
page during refill); no global tree list or recursive calls. The tradeoff
is a rescan per page for unusually wide directories. Sorted output assumes
an unchanged tree.

## Reproduce from the repository root with a D3 compiler

```sh
YAVO=build/d3-seed/yavo
W=experiments/yv-d3-walk
B=build/d3-walk
mkdir -p "$B"
YAVO_ALLOC_CHECK=1 "$YAVO" build "$W/probe.yv" -o "$B/debug"
YAVO_ALLOC_CHECK=1 "$YAVO" build "$W/probe.yv" -o "$B/release" --release
python3 "$W/check.py" --compiler "$YAVO" "$B/debug" "$B/release"
"$YAVO" emit-c "$W/probe.yv" -o "$B/probe.c"
gcc -std=c17 -O1 -g -fno-strict-aliasing -fno-omit-frame-pointer -no-pie \
    -DYV_ALLOC_CHECK -fsanitize=address,undefined -Icompiler/runtime \
    "$B/probe.c" -lm -pthread -o "$B/san"
ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 \
    python3 "$W/check.py" "$B/san"
```

Linux non-root: 7 rejected calls and 30 checks per binary. Includes shuffled
2,067 names, exact two-page end, independent path ownership, repeated EOF,
early drop, permission failure with later sibling, a 121-directory descent
under a 24-descriptor limit, link cycles, skipped FIFO and invalid name.
Permission denial is skipped as root. POSIX-specific checks are conditional;
the sanitizer command is for Linux.
