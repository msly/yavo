# A1 experimental named callback parameters

This branch adds **parameter-only** syntax for an ordinary nongeneric function:

```yv
fn even(x: int) -> bool { return x % 2 == 0 }
fn test(x: int, callback: fn(int) -> bool) -> bool {
    return callback(x)
}
fn main() {
    println(test(6, even))
}
```

The argument must be an unqualified, same-module, nongeneric top-level
function with exactly one ordinary `int` (including `i64`) or `bool` parameter
and a matching `int` or `bool` return. It may be invoked more than once.
The current checker rejects anonymous callbacks, aliasing, assignment,
address-taking, boxing, containment, forwarding, returning, methods/generic
receivers, borrow origins and crossing a spawn boundary. As an intentionally
conservative prototype, a function declaring a callback parameter cannot
contain a closure or spawn expression, even if it would not capture it. This
is not a general function type, a public C ABI, a closure implementation or a
release feature.

A1 lowers to one C body with a typed function-pointer parameter. A named
argument is passed as its existing C function symbol; no capture environment
or boxed adapter is created. This avoids adding specialization keys, duplicate
bodies and recursive instantiation to this prototype. The call is indirect
at the language lowering level; actual inlining depends on the backend. The
allocation inspector conservatively reports calls through the parameter as
unknown, since a valid named function may allocate. The C gate checks solely
for no additional allocation in the callback loop; it is not a claim that
all callbacks are allocation-free.

```sh
python3 -B experiments/abstractions-2026-12-14/a1/check.py /path/to/yavo
```

The three first outputs of `callback.yv` match the [A0 predicate object](../probes/predicate_policy.yv).
The additional cases cover early stop before a panicking predicate, empty/no
match, repeated calls, both supported scalar kinds, wrong signatures and
escape paths. Keep the [boundaries observed on the old compiler](../verify.py)
distinct from this prototype's acceptance cases. Do not advertise A1 in the
release guide until native validation and policy review finish.
