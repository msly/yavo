# A2 experiment: directly passed, nonescaping closures

This experiment extends the A1 parameter form, not the language's ordinary value types.
A callback parameter still accepts only one `int` or `bool` argument and returns
`int` or `bool`. A caller may pass a named function as before, or write a
literal directly at the call site:

```yv
fn useIt(f: fn(int) -> bool) -> bool { return f(5) }
fn main() {
    println(useIt((n) => n > 4))
    let thresholds = [4, 8]
    println(useIt((n) => n > thresholds[1]))
}
```

Expression and block bodies are supported. Captures are read-only and limited to
ordinary locals or parameters of type `int`, `bool`, `[]int`, or `Vec[int]`.
The caller must keep the captured binding and any borrowed sources valid for
the entire synchronous call, including evaluation of other arguments. Access
after the call follows the normal borrow rules. The experiment does not allow
`inout`/exclusive captures, or moving an owner out of a callback.

A callback cannot be stored, returned, boxed, forwarded, or sent to a thread.
Receivers and user callback bodies cannot directly call another receiver,
create nested closures, or spawn. Repeated calls within the same receiver are
allowed. A built-in callback may still pass an A1 named function, but cannot
contain a directly passed A2 literal. The compiler does not claim a whole-program
call graph with no recursion.

The generated C internally passes a typed function pointer plus an environment
pointer. Capturing literals use only a call-local stack environment. Named
functions and noncapturing literals use a null environment. None of these
adapters needs a heap allocation. The invoked body can still allocate:
`yavo allocations` retains the conservative effect of indirect dispatch.

Run the fixture gate with this branch's compiler and its locked Zig:

```sh
python3 experiments/abstractions-2026-12-14/a1/check.py /path/to/yavo
```

On Linux, add `--sanitize-cc gcc` for generated-C ASan/UBSan and the allocation
counter on prebuilt inputs. The counter also checks a deliberately allocating
body so that a stack-only adapter is not mistaken for an allocation-free callback.
A2 is not part of the released language guide.
