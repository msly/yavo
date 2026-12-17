# D21 boxed-interface comparisons

Compile only. The two `compare-*.yv` files are the unedited D21 HTTP probes
from integration `8874d59` (not the inline HTTP experiment). Their SHA-256:

```text
e5fb918435b00a31c3f0b17be9ca992ceba7e454437d76538eb9d432e82fbc13  compare-eq.yv
ecc7963df6e411c3cbc2f5378748ddef51dfa39aae36f5066c35d8bb7a43a075  compare-ne.yv
```

The `minimal-*.yv` pair removes imports, fields, capabilities, calls and
networking. A non-generic function taking a borrowed `Box[I]` is enough:
D21 checks and emits even uncalled functions. The old `check --json` returns
zero errors and `emit-c` succeeds on all four, but the generated code compares
two `sh_dyn_N` structs with a C scalar operator.

| Cases | Operator | Zero-based source bytes (end exclusive) | Line:column (one-based) |
| --- | --- | --- | --- |
| compare-eq / compare-ne | == / != | [145, 147) | 6:17 |
| minimal-eq / minimal-ne | == / != | [75, 77) | 2:42 |

Under [P2 and K1–K2](../../../docs/semantics.md), a concrete type's
comparison protocol is not a capability of an erased interface box.
Neither pointer identity nor byte comparison is specified. Expect E0501
at the operator before C emission for each of these four inputs.
