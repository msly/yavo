# Experimental trusted owned native resource (Linux)

NET11 is a local experimental branch on NET10, **not** a stable language FFI,
TLS package, public ABI, sandbox or released product. It adds a narrow owned
resource to the existing explicit `native-build` mechanism. There is no global
mutable resource table, source-supplied linker configuration or arbitrary raw
pointer. Ordinary commands still grant no native bindings.

## Minimal contract

```text
native.openResource(group: str, input: []byte, slot: inout ?native.Resource) -> () ! native.ResourceError
native.applyResource(group: str, owner: inout native.Resource, input: []byte,
                     output: inout Vec[byte], limit: int) -> int ! native.ResourceError
```

Both group arguments must be exact literals allowed by the trusted invocation
`--resource yavo_native_group` (a distinct grant from NET10 `--bind`).
Groups have the original identifier grammar and at most 90 bytes, leaving room
for the derived suffixes. There are at most 16 total grants, no duplicate or
overlapping derived C names, and the original explicit local object/archive
bounds are unchanged. For each allowed group the generator declares three C
functions and creates **one immutable descriptor** containing their identities.
The private two-pointer resource value owns the foreign state and its original
descriptor. No symbol is looked up at runtime. A wrong explicit group at apply
returns InvalidResource without calling either group's adapter; the stored
drop identity cannot be selected by a caller.

```c
#include <stdint.h>
int32_t yavo_native_group_open(const uint8_t *input, uint64_t len, void **state);
int32_t yavo_native_group_apply(void *state, const uint8_t *input, uint64_t len,
                                uint8_t *output, uint64_t capacity, uint64_t *written);
void yavo_native_group_drop(void *state);
```

Open requires an exclusive mutable optional slot that is initially none.
A nonempty slot is not replaced or dropped. The adapter receives a local
null state output; zero status must produce a non-null owned state. On error,
any non-null state provided by the adapter is destroyed exactly once by the
same group's drop, and the Yavo slot remains empty. The adapter must itself
clean any resources that are not reachable from a valid destroyable partial
state; there is no generic rollback of external side effects. A successful
null state is InvalidResource. A successful slot can be moved via the existing
`take(&slot)`/Optional operation, normal moves or owning containers. Automatic
Drop invokes the stored destructor once on actual normal/early/error exits;
dropping a moved-from zero descriptor does nothing. This does not make a
foreign stale alias safe.

Apply uses ordinary mutable-place checking (variables or their fields),
preserves exclusive access during later arguments, and takes no ownership of
input or foreign state. No clone, direct construction, Copy or Send/Sync;
these restrictions also propagate through containers/aggregates. A resource
cannot be hidden behind a dynamic box or a stored comparator environment.
There are no persistent borrowed native views. Output bound and overlap checks,
initialization of all potentially published bytes and error length-zero behavior
use the same runtime helper as NET10. The adapter may change **its own**
state despite an apply error; retry policy is the adapter's responsibility.
No unpublished output becomes visible. No C function is allowed to retain,
modify, release or reallocate the borrowed caller pointers. C must obey the
exact fixed-width ABI, bounds and synchronous ownership contract; the compiler
cannot establish the ABI, memory safety, external effect or termination of
arbitrary explicitly trusted object files. Foreign abort/longjmp, panic, OOM,
threads and process termination do not become recoverable by this Result.

The new, separate `native.ResourceError` variants are InvalidBuffer,
External(code), InvalidLength and InvalidResource. NET10's existing three-case
`native.Error` is unchanged, including exhaustive matches. Foreign allocations
are unknown; only the already-bounded output initialization/growth is visible
to the Yavo allocator. The experimental profile is serial and only implements
the Linux host builder; cross-target ABI object/link probes do not claim native
execution.

## Real resource verification

```sh
python3 -B examples/native-resource/check.py \
  --compiler /path/to/net11/yavo --zig /path/to/locked/zig \
  --work /path/to/new-private-output
```

The program imports an ordinary user module and uses two independent native
implementations, one heap-owned buffer and one file/descriptor owner. Exact
normal, partial-construction and early/error destructor traces verify actual
resource ownership; the six-FD path attempts 64 partial EMFILE failures,
continues using the first owner and reacquires in the same process.
Negative fixtures check no forgery, no comparison/clone/Send/Sync, aliases,
active resource and optional borrows, moved/read-only places, bounded output,
group identity, real missing-object/symbol link and no-clobber. This is not
a proof of arbitrary third-party C correctness.

## Installed mature TLS feasibility probe (not production TLS)

`tls_client.c` uses the installed OpenSSL library, not custom cryptography:
one SSL_CTX+SSL owned resource, exclusive memory BIO handshake/apply calls.
The caller supplies explicit CA PEM bytes and a DNS hostname; no system trust
fallback, no DNS or wildcard endpoint. Verification requires normal chain
validation and DNS SAN matching (subject CN fallback disabled). The ordinary
Yavo `tls.yv` only connects to 127.0.0.1 and passes encrypted bytes between its
bounded socket and the resource; it performs one real TLS1.2 handshake plus
one binary ping/pong containing NUL/0xff. It does not implement a general TLS
transport, TLS1.3, renegotiation, close_notify, certificates/storage policy,
timeouts with hard cancellation, concurrent TLS or a server. The independent
server uses Python's mature TLS library on owned local loopback, temporary CA
and certificate. Wrong CA, wrong SAN, CN-only identity and malformed CA fail;
malformed CA fails before connecting. After failures a later independent
session succeeds; no external network or production TLS policy claimed.

On Debian x86-64 with the existing OpenSSL 3.5.10 development archives:

```sh
python3 -B examples/native-resource/tls_check.py \
  --compiler /path/to/net11/yavo --zig /path/to/locked/zig \
  --work /path/to/new-tls-output \
  --ssl-archive /usr/lib/x86_64-linux-gnu/libssl.a \
  --crypto-archive /usr/lib/x86_64-linux-gnu/libcrypto.a \
  --zlib-archive /usr/lib/x86_64-linux-gnu/libz.a \
  --zstd-archive /usr/lib/x86_64-linux-gnu/libzstd.a \
  --include /usr/include --arch-include /usr/include/x86_64-linux-gnu
```

This exact preinstalled library requires its explicit compression link
dependencies even when TLS compression is disabled; the negative link
without them is kept as evidence. Nothing is downloaded or installed and no
toolchain is silently switched. The archive inputs are user-trusted; they can
load libraries or execute code according to their own native semantics.
No compiled library, private key or generated fixture certificate is committed.

Independent sanitizer: copy the authoritative COMPILER_PARTS except main.yv
and emit_driver.yv into a new private directory and build the test-only
emitter with the matching compiler. From a separate directory holding the
unchanged fixture source and api.yv for resource tests, invoke
`emitter main.yv > main.c`, `emitter lowfd.yv > lowfd.c`, or
`emitter tls.yv > tls.c`. It uses the same checked generator and only the
two explicitly known fixture source layouts; production native-build uses its
actual BFS. Compile emitted C unchanged with GCC ASan/UBSan and matching
runtime header using `-std=c17 -fno-strict-aliasing -DYV_ALLOC_CHECK -O1 -g
-fsanitize=address,undefined -fno-omit-frame-pointer -fno-pie -no-pie -pthread`,
plus buffer.c/file.c or tls_client.c and the explicit installed archives.
For TLS, run tls_check.py with `--sanitized-binary /path/to/tls-san` as a
separate profile. The installed precompiled libraries themselves are not
instrumented. LSan unavailable under ptrace is not a pass. The direct
audit_abi.c includes compile-time LP64/LLP64 checks and actual Linux runtime
checks; foreign targets are compile/link only.
