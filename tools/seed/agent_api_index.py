#!/usr/bin/env python3
"""Check (default) or refresh the embedded Yavo library reference in the bundled guide.

Maintainer tool only. The compiler and installed packages do not run this script.
"""
import argparse
from pathlib import Path
import re

import embed_std


GUIDE = embed_std.ROOT / "tools/release/AGENTS.md"
BEGIN = "<!-- BEGIN GENERATED STD API -->"
END = "<!-- END GENERATED STD API -->"
WORD = r"[A-Za-z_][A-Za-z_0-9]*"


def literal_end(source, start):
    # Same opaque spans as the D11 fmt observer. In particular an interpolated
    # expression can contain its own quoted string with braces and // inside.
    quote = source[start]
    i, depth = start + 1, 0
    while i < len(source):
        ch = source[i]
        if depth:
            if ch in "\"'":
                i = literal_end(source, i)
                continue
            depth += (ch == "{") - (ch == "}")
        elif ch == "\\":
            i += 1
        elif ch == quote:
            return i + 1
        elif quote == '"' and source.startswith("${", i):
            depth = 1
            i += 1
        i += 1
    raise ValueError(f"unterminated literal at {start}")


def scan(source):
    """Strip line comments, protect literals and pair delimiters in one pass."""
    if "\0" in source:
        raise ValueError("unexpected NUL in source")
    parts, literals, stack, pairs = [], [], [], {}
    close = {"(": ")", "[": "]", "{": "}"}
    atom = re.compile(r"""//[^\n]*|[^/'"()\[\]{}]+|.""")
    pos = length = 0
    while pos < len(source):
        start = pos
        token = atom.match(source, pos)[0]
        pos += len(token)
        if token.startswith("//"):
            continue
        if token in ('"', "'"):
            pos = literal_end(source, start)
            # Restore literal bytes only after whitespace folding, including
            # strings used as field defaults.
            token = f"\0{len(literals)}\0"
            literals.append(source[start:pos])
        elif token in close:
            stack.append((length, close[token]))
        elif token in close.values():
            if not stack or stack[-1][1] != token:
                raise ValueError(f"unmatched {token} at {start}")
            pairs[stack.pop()[0]] = length
        parts.append(token)
        length += len(token)
    if stack:
        raise ValueError(f"expected {stack[-1][1]} at end of module")
    return "".join(parts), pairs, literals


def members(text, pairs, start, end, kind):
    """Only surface members: skip private fields, methods' bodies and Drop code."""
    visible, hidden = [], False
    i = start
    while i <= end:
        if i < end and text[i] in "([":
            i = pairs[i] + 1
            continue
        if i == end or text[i] in ",\n{":
            item = " ".join(text[start:i].split())
            if i < end and text[i] == "\n" and item.endswith(("=", ":", "->", "!")):
                i += 1
                continue
            if i < end and text[i] == "{":
                if not re.match(r"(?:pub )?fn ", item):
                    raise ValueError("unexpected member body")
                i = pairs[i]
            if item:
                if kind == "struct" and re.match(rf"private {WORD}\s*:", item):
                    hidden = True  # 'private: int' is a public field named private.
                elif kind == "interface" or item.startswith("pub fn "):
                    visible.append(item)
                elif item.startswith("fn "):
                    pass
                elif kind == "enum" or re.match(rf"{WORD}\s*:", item):
                    visible.append(item)
                else:
                    raise ValueError("unsupported member in public type")
            start = i + 1
        i += 1
    if hidden:
        visible.append("…")
    return visible


def declarations(source):
    """Extract top-level public headers from valid std source, not function bodies."""
    text, pairs, literals = scan(source)
    items = []
    # All current top-level declarations have a body. Skip whole non-public
    # bodies and grouped imports. Fail closed for new public declaration kinds.
    boundary = re.compile(r"\bpub\b|\{")
    pos = 0
    while match := boundary.search(text, pos):
        if match[0] == "{":
            pos = pairs[match.start()] + 1
            continue
        start = text.index("{", match.end())
        header = " ".join(text[match.start():start].split())
        decl = re.match(rf"pub (fn|struct|enum|interface) {WORD}\b", header)
        if not decl:
            raise ValueError("unsupported public declaration")
        kind = decl[1]
        if kind != "fn":
            fields = members(text, pairs, start + 1, pairs[start], kind)
            header += " { " + ", ".join(fields) + " }"
        items.append(re.sub(r"\0(\d+)\0", lambda m: literals[int(m[1])], header))
        pos = pairs[start] + 1
    return items


def reference():
    if embed_std.DESTINATION.read_bytes() != embed_std.render():
        raise ValueError("stale embedded std: run tools/seed/embed_std.py first")
    modules = embed_std.MODULES
    if not modules or len(set(modules)) != len(modules):
        raise ValueError("empty or duplicate embedded module list")
    lines = ["## Embedded std API", "", "<!-- Generated by tools/seed/agent_api_index.py. -->"]
    functions = types = 0
    for name in sorted(modules):
        path = embed_std.ROOT / "std" / f"{name}.yv"
        try:
            items = declarations(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise ValueError(f"std/{name}: {exc}") from exc
        functions += sum(s.startswith("pub fn ") for s in items)
        types += sum(not s.startswith("pub fn ") for s in items)
        lines.extend(["", f"### std/{name}", "", "```text", *items, "```"])
    return "\n".join(lines), f"{len(modules)} modules, {functions} functions, {types} types"


def update(path, write):
    original = path.read_bytes()
    lines = original.decode("utf-8").splitlines(keepends=True)
    starts = [i for i, s in enumerate(lines) if s.rstrip("\r\n") == BEGIN]
    ends = [i for i, s in enumerate(lines) if s.rstrip("\r\n") == END]
    if len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0]:
        raise ValueError("stale API index: expected one ordered pair of markers")
    block, counts = reference()
    newline = "\r\n" if lines[starts[0]].endswith("\r\n") else "\n"
    lines[starts[0] + 1:ends[0]] = [(block + "\n").replace("\n", newline)]
    expected = "".join(lines).encode("utf-8")
    if expected != original:
        if not write:
            raise ValueError(f"stale API index: {path}; run tools/seed/agent_api_index.py --write")
        path.write_bytes(expected)
    print(f"embedded std API: {counts}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="check only (default)")
    mode.add_argument("--write", action="store_true", help="refresh only the marked section")
    parser.add_argument("--index", type=Path, default=GUIDE, help="override the bundled guide path")
    args = parser.parse_args()
    try:
        update(args.index, args.write)
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc))
