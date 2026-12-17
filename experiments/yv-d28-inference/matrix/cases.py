ID = "fn id[T](x: T) -> T { return x }\n"
PICK = "fn pick[T](x: T, y: T) -> T { return x }\n"
RELAY = "fn relay[T](x: sink T) -> T { return x }\n"
PAIR = "fn pair[A: Copy, B: Copy](x: A, y: B) -> (A, B) { return (x, y) }\n"
IGNORE = "fn ignore[T](x: T) { }\n"


def cases():
    # Each tuple specifies name, source, old diagnostic (empty for pass),
    # new diagnostic, and exact runtime stdout for every accepted program.
    def row(label, body, old="", new="", out="", defs=ID, uses=("foo",)):
        prefix = "".join("use " + module + "\n" for module in uses) + defs
        source = prefix + "fn main() {\n" + body + "\n}\n"
        return label, source, old, new, out

    yield row("len", "let _ = id(foo.len())", "E0001")
    yield row("explicit", "let _ = id[bool](foo.len())")
    yield row("intermediate", "let a = foo.len()\nlet _ = id(a)")
    yield row("ordinary", "let _ = id(foo.answer())", "E0001")
    yield row("optional", "let z: ?int = none\nlet _ = pick(z, foo.number())", defs=PICK)
    yield row("known-conflict", "let z: ?int = none\nlet a = foo.number()\nlet _ = pick(z, a)",
              "E0001", "E0001", defs=PICK)
    yield row("trim", "println(id(foo.trim()))", "E0302", out="false\n")
    yield row("upper", "println(id(foo.toUpper()))", "E0001", out="step 41\n42\n")
    yield row("answer", "println(id(foo.answer()))", "E0001", out="true\n")
    yield row("len-value", "println(id(foo.len()))", "E0001", out="true\n")
    yield row("both", "println(pick(foo.number(), foo.number()))", "E0001", out="3\n", defs=PICK)
    yield row("conflicting", "let _ = pick(foo.answer(), foo.number())", "E0001", "E0001", defs=PICK)
    yield row("left-optional", "let z: ?int = none\nprintln(pick(z, foo.number()) ?? 99)",
              out="99\n", defs=PICK)
    yield row("right-optional", "let z: ?int = none\nprintln(pick(foo.number(), z) ?? 99)",
              out="3\n", defs=PICK)
    yield row("explicit-optional", "let z: ?int = none\nprintln(pick[?int](foo.number(), z) ?? 99)",
              out="3\n", defs=PICK)
    yield row("explicit-wrong", "println(id[int](foo.len()))", "E0001", "E0001")
    yield row("already-int", "println(id(peer.len()))", out="73\n", uses=("peer",))
    yield row("already-string", "println(relay(peer.toUpper()))", out="HELLO\n", defs=RELAY, uses=("peer",))
    yield row("preserve-borrow", "ignore(peer.trim())", defs=IGNORE, uses=("peer",))
    yield row("preserve-borrow-copy", "ignore(peer.trim())", defs="fn ignore[T: Copy](x: T) {}\n", uses=("peer",))
    yield row("missing-first", "let _ = pick(missing(), foo.len())", "E0010", "E0010", defs=PICK)
    yield row("missing-second", "let _ = pick(foo.len(), missing())", "E0001", "E0001", defs=PICK)
    yield row("mixed-guesses", "let _ = pick(foo.len(), foo.answer())", "E0001", "E0001", defs=PICK)
    yield row("mixed-known", "let _ = pick(foo.len(), true)", "E0001", "E0001", defs=PICK)
    yield row("private-method", "let _ = id(effects.toLower())", "E0010", "E0010", uses=("effects",))
    yield row("private-explicit", "let _ = id[bool](foo.hidden())", "E0010", "E0010")
    yield row("invalid-inner", "let _ = id(effects.len(unknown, 1))", "E0010", "E0010", uses=("effects",))
    yield row("invalid-inner-type", "let _ = id(effects.len(true, 2))", "E0001", "E0001", uses=("effects",))
    yield row("value-shadow", 'let foo = "hello"\nprintln(id(foo.len()))', out="5\n")
    yield row("bad-shadow", 'let foo = 42\nprintln(id(foo.len()))', "U0001", "U0001")
    yield row("wrong-arity", "let _ = id(foo.len(1))", "E0012", "E0012")
    yield row("wrong-ordinary-arity", "let _ = id(foo.answer(1))", "E0001", "E0001")
    yield row("private", "let _ = id(foo.hidden())", "E0001", "E0001")
    yield row("unknown", "let _ = id(foo.unknown())", "E0001", "E0001")
    yield row("unknown-module", "let _ = id(nothing.len())", "E0010", "E0010")
    yield row("unknown-local", "let _ = id(nothing())", "E0001", "E0001")
    yield row("generic-inner", "let _ = id(foo.relay(true))", "E0001", "E0001")
    yield row("unknown-with-args", "var n = 0\nprintln(id(foo.tick(&n)))\nprintln(n)", "E0001", "E0001")
    yield row("priority", "let _ = id(diag.len(missing()))", "E0010", "E0010", uses=("diag",))
    yield row("borrowed-result", "let _ = id(diag.answer())", "E0001", "E0001", uses=("diag",))
    yield row("ordered", "println(pick(foo.ping(), foo.pong()))", "E0001", out="left\nright\n7\n", defs=PICK)
    yield row("ordered-explicit", "println(pick[int](foo.ping(), foo.pong()))", out="left\nright\n7\n", defs=PICK)
    yield row("side-effect", "var n = 0\nprintln(id(effects.trim(&n)))\nprintln(n)", "E0302", "E0302", uses=("effects",))
    for call, suffix, code in (("id", "", "E0001"), ("id[bool]", "-explicit", "")):
        yield row("with-args"+suffix, "var n = 0\nprintln("+call+"(effects.len(foo.tick(&n), foo.tick(&n))))\nprintln(n)",
                  code, code, out="tick 1\ntick 2\nlen 1 2\ntrue\n2\n", uses=("foo", "effects"))
    yield row("nested-effects", "var n = 0\nlet value = pair(foo.step(foo.tick(&n)), foo.tick(&n))\n"
              "println(value.0)\nprintln(value.1)\nprintln(n)",
              "E0001", "E0001", defs=PAIR)
    yield row("nested-explicit", "var n = 0\nlet value = pair[int, int](foo.step(foo.tick(&n)), foo.tick(&n))\n"
              "println(value.0)\nprintln(value.1)\nprintln(n)",
              out="tick 1\nstep 1\ntick 2\n2\n2\n2\n", defs=PAIR)
    yield row("move", "let a = relay(foo.ownerZero())\nprintln(a.n)", "E0001", out="8\ndrop 8\n", defs=RELAY)
    yield row("move-explicit", "let a = relay[foo.Owner](foo.ownerZero())\nprintln(a.n)",
              out="8\ndrop 8\n", defs=RELAY)
    yield row("move-old", "let a = foo.owner(3)\nlet b = relay(a)\nprintln(b.n)\nprintln(a.n)",
              "E0402", "E0402", defs=RELAY)
    yield row("move-new", "let a = relay(foo.ownerZero())\nlet b = relay(a)\nprintln(a.n)", "E0001", "E0402", defs=RELAY)
    yield row("move-control", "let a = relay[foo.Owner](foo.ownerZero())\nlet b = relay(a)\nprintln(a.n)",
              "E0402", "E0402", defs=RELAY)
    yield row("move-with-args", "let a = foo.owner(7)\nprintln(id(foo.toLower(a)))\nprintln(a.n)",
              "E0001", "E0001")
    yield row("move-with-args-control", "let a = foo.owner(7)\nprintln(id[int](foo.toLower(a)))\nprintln(a.n)",
              "E0402", "E0402")
    yield row("borrow-new", "let n = id(foo.number())\nprintln(effects.toUpper(&n))", "E0001", "E0014", uses=("foo", "effects"))
    yield row("borrow-control", "let n = id[int](foo.number())\nprintln(effects.toUpper(&n))", "E0014", "E0014", uses=("foo", "effects"))
    yield row("borrow-with-args", "let n = 1\nprintln(id(effects.toUpper(&n)))", "E0014", "E0014", uses=("effects",))
    yield row("borrow-with-args-control", "let n = 1\nprintln(id[int](effects.toUpper(&n)))", "E0014", "E0014", uses=("effects",))
    yield row("unrelated", "let _ = id(some(4))", "E0001", "E0001")
    for modules in (("foo","peer"), ("peer","foo")):
        yield row("same-len-"+modules[0], "println(id(foo.len()))\nprintln(id(peer.len()))",
                  "E0001", out="true\n73\n", uses=modules)
        yield row("same-answer-"+modules[0], "println(id(foo.answer()))\nprintln(id(peer.answer()))",
                  "E0001", out="true\n11\n", uses=modules)
    for modules in (("foo","std/math"), ("std/math","foo")):
        yield row("same-gcd-"+modules[0], "println(id(foo.gcd(8, 6)))\nprintln(id(math.gcd(8, 6)) ?? 0)",
                  "E0001", "E0001", uses=modules)
    for modules in (("foo", "std/input"), ("std/input", "foo")):
        yield row("same-stdin-"+modules[0], "println(id(foo.stdin()))\nignore(input.stdin())",
                  "E0001", out="42\n", defs=ID+IGNORE, uses=modules)
