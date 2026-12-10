"""Independent lexical comparison for the frozen v0.5 automatic-fix fixtures.

Ported from 82ed325 lexer/token_signature rules: comments and horizontal space
are ignored; statement newlines, decoded strings, interpolation tokens and the
exact format suffix are retained. No candidate compiler supplies the oracle.
"""
import re


PUNCTUATION = ("+%", "-%", "*%", "<<", ">>", "==", "!=", "<=", ">=", "&&", "||",
               "+=", "-=", "*=", "/=", "%=", "->", "=>", "..", "??")
ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "0": "\0", "\\": "\\", '"': '"', "'": "'", "$": "$"}


def signature(source, newlines=True):
    source = source.decode("utf-8") if isinstance(source, bytes) else source
    tokens, delimiters = [], []
    position, ends_statement = 0, False

    def escape(i):
        if i >= len(source):
            raise ValueError("unterminated escape")
        ch = source[i]
        if ch in ESCAPES:
            return ESCAPES[ch], i + 1
        if ch == "u":
            match = re.match(r"u\{([0-9a-fA-F]{1,6})\}", source[i:])
            if match:
                scalar = int(match[1], 16)
                if scalar <= 0x10ffff and not 0xd800 <= scalar <= 0xdfff:
                    return chr(scalar), i + len(match[0])
        raise ValueError("invalid string escape")

    def string(i):
        pieces, text = [], ""
        i += 1
        while i < len(source):
            ch = source[i]
            if ch == '"':
                if text or not pieces:
                    pieces.append(("text", text))
                return ("string", tuple(pieces)), i + 1
            if ch == "\n":
                raise ValueError("newline in string")
            if ch == "\\":
                value, i = escape(i + 1)
                text += value
                continue
            if source.startswith("${", i):
                start, i = i + 2, i + 2
                depth, colon, quoted = 0, None, False
                while i < len(source) and source[i] != "\n":
                    ch = source[i]
                    if ch == '"':
                        quoted = not quoted
                    elif quoted:
                        if ch == "\\":
                            i += 1
                    elif ch == "{":
                        depth += 1
                    elif ch == "}":
                        if depth == 0:
                            break
                        depth -= 1
                    elif ch == ":" and depth == 0 and colon is None:
                        colon = i
                    i += 1
                if i == len(source) or source[i] != "}":
                    raise ValueError("unterminated interpolation")
                if text:
                    pieces.append(("text", text))
                    text = ""
                end = i if colon is None else colon
                pieces.append(("interpolation", signature(source[start:end], False),
                               None if colon is None else source[colon + 1:i]))
                i += 1
                continue
            text += ch
            i += 1
        raise ValueError("unterminated string")

    while position < len(source):
        ch = source[position]
        if ch in " \t\r":
            position += 1
            continue
        if ch == "\n":
            if newlines and (not delimiters or delimiters[-1] == "{") and ends_statement:
                tokens.append(("newline",))
                ends_statement = False
            position += 1
            continue
        if source.startswith("//", position):
            end = source.find("\n", position)
            position = len(source) if end < 0 else end
            continue
        if source.startswith("/*", position):
            raise ValueError("block comments are not v0.5 syntax")
        if ch == '"':
            token, position = string(position)
        elif ch == "'":
            position += 1
            if position < len(source) and source[position] == "\\":
                value, position = escape(position + 1)
            else:
                value, position = source[position:position + 1], position + 1
            if len(value.encode("utf-8")) != 1 or source[position:position + 1] != "'":
                raise ValueError("invalid byte literal")
            token, position = ("byte", ord(value)), position + 1
        elif ch.isascii() and (ch.isalpha() or ch == "_"):
            match = re.match(r"[A-Za-z_][A-Za-z_0-9]*", source[position:])
            token, position = ("ident", match[0]), position + len(match[0])
        elif ch.isascii() and ch.isdigit():
            match = re.match(r"(?:0[xX][0-9a-fA-F_]+|0[bB][01_]+|[0-9][0-9_]*(?:\.[0-9][0-9_]*(?:[eE][+-]?[0-9][0-9_]*)?)?)", source[position:])
            value = match[0].replace("_", "")
            token = ("float", float(value)) if "." in value else ("int", int(value, 0 if value.startswith(("0x", "0X", "0b", "0B")) else 10))
            position += len(match[0])
        else:
            symbol = next((p for p in PUNCTUATION if source.startswith(p, position)), ch)
            if len(symbol) == 1 and symbol not in "+-*/%&|^!<>=(){}[],:.?":
                raise ValueError("invalid lexical character " + repr(ch))
            token, position = ("punct", symbol), position + len(symbol)
            if symbol in ("(", "["):
                delimiters.append("(")
            elif symbol == "{":
                delimiters.append("{")
            elif symbol in (")", "]", "}") and delimiters:
                delimiters.pop()
        ends_statement = token[0] in ("ident", "int", "float", "byte", "string") or token == ("punct", ")") or token == ("punct", "]") or token == ("punct", "}")
        tokens.append(token)
    if newlines and ends_statement:
        tokens.append(("newline",))
    tokens.append(("eof",))
    return tuple(tokens)
