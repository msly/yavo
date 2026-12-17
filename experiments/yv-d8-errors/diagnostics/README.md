# Incompatible Result propagation

Run from the integrated D8 checkout with D7 history present, using the two
native compiler binaries (no Zig invocation, network, or test server):

```sh
python3 -B experiments/yv-d8-errors/diagnostics/check.py "$D7" "$D8" > "$TMPDIR/d8-diagnostics.json"
```

`linux.json` records the compiler hashes and inputs from the Linux replay.
The 43 cases compare plain check, JSON check and its alias. Fifteen successful
programs must emit identical C; the other 28 must leave an existing C output
untouched. Exactly five expect a note: the existing wrong-error-type case,
the two D7 application/library mutations from `survey/audit.py`, two distinct
enums with identical variants, and an imported UTF-8/CRLF source. The note
must target the original three-byte `try` span and be the sole JSON change;
text stays a single primary line. Two isolated fix previews must remain
identical and propose no edits. This gate does not execute generated C.

The non-`try` case `result_error_type.yv` produces exactly the same old
message as `result_try_error_type.yv`, yet gets no hint. Neither a payload
mismatch, a non-Result operand, nor a borrow/move failure is an instruction
to translate the error. Choosing an error mapping and arranging cleanup are
the caller's responsibility.
