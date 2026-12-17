# HTTP ownership: compile-only migration gate

From the checkout root, use the **embedded** D25 and D26 compilers. Keep
private scratch above the disk and inode floors. The runner only performs
`check --json`, never builds the negative cases or opens a socket.

```sh
python3 -B experiments/yv-d26-http/negative/check.py "$D25" "$D26" \
  --scratch "$SCRATCH" > "$SCRATCH/http-negative.json"
```

The result has 115 rows, not 115 distinct old programs:

* **44 migrated**: the [D20 generator](../../yv-d20-http/negative/check.py)
  is hash-pinned. Check every original on D25. For D26 rename only the
  typed entry points. D20's `projection` and `same-kind-swap` change from
  accepted to an unknown field on the `.state` line. Use whole owners and
  `http.respond`, not a separately swappable protocol state. The old
  integer `close` is not public, while `port(l)` now accepts the listener
  itself rather than an integer handle.
* **2 original controls** recheck those two positive programs on *both*
  compilers without any rename. D26 rejects them at the removed
  `listenOwned` factory. This alone wouldn't prove field protection;
  the renamed variants above isolate that check.
* **4 comparison controls**: the [D22 original HTTP probes](../../yv-d22-compare/repro)
  rejected boxed comparisons on D25. After renaming factories they hit
  the absent `.state` first. The two minimal boxed-interface comparisons
  must still report E0501 in both compilers.
* **65 current boundaries** include whole-owner moves and swaps, typed
  ports and client calls, raw/typed mixing, hidden entry points, private
  literals and projections, generics, mutable borrows, `take`, `replace`,
  explicit Drop and direct TCP use. An HTTP owner is not an integer;
  access to its token must fail even as an argument to `tcp.close`.
  Independently created integer tokens remain available via `std/tcp`.

D26 expects 9 accepted and 106 rejected rows. Every check validates
the source digest, exit, stderr, diagnostic count, file, code and line.
Private tests check the nominal field in the message; caret-marked probes
also require the exact byte offset. This does not establish runtime Drop
or FD behavior; those require the separate loopback suite.
