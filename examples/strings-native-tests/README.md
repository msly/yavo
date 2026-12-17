# Borrowed literal splitting

Run from this directory with its matching compiler: yavo test --json.

    use std/strings
    let (before, after) = strings.splitOnce("name?value?more", "?")

This splits at the first literal bytewise match on UTF-8 text, consuming
the whole delimiter. The example yields before == "name" and a present
after == "value?more". With "name?", after is a present empty view.
With "name" or an empty delimiter, before is the entire input and
after is none. The views borrow only the input and allocate no memory.
nextSplit retains its existing cursor iteration contract.

The [URL query loopback](../url-query-loopback/README.md) and
[REST JSON loopback](../rest-json-loopback/README.md) split raw targets
before decoding, so an encoded %3F is never treated as the separator.

The four programs under reject/ are compile-negative fixtures. Run
yavo check --json on each explicitly. Keeping either view live while
mutating its owner gives E0102; returning a view into a local owner or
declaring the wrong borrow source gives E0303.

In the REST example the query parser returns an owned result. Bind that
result before the error handler tries to write to the connection, so the
borrowed target is no longer live when the mutable response begins.
