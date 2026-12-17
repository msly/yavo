"""Independent, deterministic byte fixtures for ndjson-to-csv. No Yavo imports."""
import csv
from dataclasses import dataclass
import hashlib
import io
import json

USAGE = b"usage: ndjson-to-csv [--skip-invalid] --fields NAME[,NAME...] -\n"
HEADER = b"id,level,msg,missing\n"
SIZES = {"1MiB": 16, "8MiB": 128, "64MiB": 1024}
LONG = 4 * 1024**2 + 17


def args(names="id", skip=False):
    return ("--skip-invalid",) * skip + ("--fields", names, "-")


@dataclass(frozen=True)
class Case:
    name: str
    data: bytes
    stdout: bytes
    argv: tuple = args()
    code: int = 0
    stderr: bytes = b""
    stream: str = "pipe"


def checks():
    yield Case("help", b"", USAGE, ("--help",))
    for i, argv in enumerate([(), ("-",), ("--fields", "id"), args(""), args(",id"),
                              args("x,,id"), args("id,"), args() + ("more",),
                              ("--fields", "id", "file"), ("--unknown",) + args()]):
        yield Case(f"usage-{i}", b"", b"", argv, 2, USAGE)
    yield Case("empty", b"", b"id\n")
    yield Case("crlf-and-final", b'{"id":1}\r\n{"id":2}\n{"id":3}', b"id\n1\n2\n3\n")
    yield Case("bare-cr", b'{"id":0}\r', b"id\n0\n")
    yield Case("null-or-absent", b'{}\n{"id":null}\n{"id":""}', b'id\n""\nnull\n""\n')
    yield Case("many", b'{"id":123}\n{"a":true,"b":false}\n{}',
               b'b,id,a\n,123,\nfalse,,true\n,,\n', args("b,id,a"))
    yield Case("last-and-duplicates", b'{"id":"discarded","i\\u0064":-0," id":2}',
               b'id, id,id\n-0,2,-0\n', args("id, id,id"))
    yield Case("header", '{"a\\"b":4,"山":5}'.encode(),
               '"a""b",山\n4,5\n'.encode(), args('a"b,山'))
    yield Case("string", b'{"id":"\\ud834\\udd1e \\u0000 \\b\\f\\t \\\\ \\/"}\n',
               'id\n𝄞 \0 \b\f\t \\ /\n'.encode())
    yield Case("csv", b'{"id":"a,\\\"b\\\"\\r\\nend"}\n{"id":"\\r"}\n{"id":"\\n"}',
               b'id\n"a,""b""\r\nend"\n"\r"\n"\n"\n')
    yield Case("raw-nested", b'{"id":  [  3 , true, {"x":"x\\u0061"} ]  }\n{"id": { }}',
               b'id\n"[  3 , true, {""x"":""x\\u0061""} ]"\n{ }\n')
    yield Case("raw-numbers", b'{"id":-1.2500E+07}\n{"id":1e-999}\n'
               b'{"id":18446744073709551616795247}', b'id\n-1.2500E+07\n1e-999\n18446744073709551616795247\n')
    prefix = b'{"id":0}\r\n'
    for i, (bad, offset) in enumerate([
            (b'{"id":}', 6), ('{"ñ":}'.encode(), 6), (b'{} []', 3),
            (b'{"x":01}', 6), (b'   42', 3), (b'{"x":', 5), (b'', 0),
            (b'{"id":1,"drop":[0,]}', 18), (b'{"id":' + b'[' * 64 + b'0' + b']' * 64 + b'}', 69)]):
        yield Case(f"malformed-{i}", prefix + bad + b'\r\n{"id":2}', b'id\n0\n',
                   args(), 3, f"error: line 2 byte {offset}\n".encode())
    arrays = b"[" * 63 + b"0" + b"]" * 63
    yield Case("depth-64", b'{"id":' + arrays + b'}', b'id\n' + arrays + b'\n')
    yield Case("skip", b'\n{"id":"ok"}\n[]\r\n{"id":false}\n{"id":1,"x":"\\udfff"}\n'
               b'{"id":"\\uD800"}\n{"id":"\\q"}\n{"id": NaN}\n{"id":Infinity}\n'
               b'{"id":1.}\n{"id":1e}\n{"id":2}', b'id\nok\nfalse\n2\n',
               args(skip=True), 0, b'skipped=9\n')
    yield Case("skip-ok", prefix, b'id\n0\n', args(skip=True))
    yield Case("bad-utf8", prefix + b'{"id":"\xff"}\n', b'id\n0\n', args(), 1, b'error: read\n')
    yield Case("truncated-utf8", prefix + b'{\n\xe3\x81', b'id\n0\n', args(skip=True), 1, b'error: read\n')
    yield Case("read-error", b'', b'id\n', args(), 1, b'error: read\n', "directory")
    yield Case("write-error", prefix, b'', args(), 1, b'error: write\n', "full")
    yield Case("boundary", b'{"id":2}' + b' ' * (4095 - 8) + b'\r\n' +
               b'{"id":"' + b'x' * (65535 - 4097 - 7) + '🍎"}'.encode(),
               b'id\n2\n' + b'x' * (65535 - 4097 - 7) + '🍎\n'.encode())
    yield Case("live", prefix + b'{"id":1}', b'id\n0\n1\n', args(), stream="before-eof")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def describe(case):
    return {"args": list(case.argv), "stdin": sha(case.data), "stdout": sha(case.stdout),
            "stderr": case.stderr.decode(), "exit": case.code, "stream": case.stream}


def tile():
    """128 different 512-byte records with a mixture of LF and CRLF."""
    chunks = []
    for n in range(128):
        obj = {"level": ["INFO", "WARN", "ERROR"][n % 3],
               "msg": ["界", '"quoted"', ",a,b,", "a\rb\nc"][n % 4] + ("x" * 192),
               "id": n,
               "context": {"tags": [n, True, False, None, {"k": "unused"}]}, "pad": ""}
        line = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode()
        eol = b"\r\n" if n % 3 == 0 else b"\n"
        pad = b"p" * (512 - len(line) - len(eol))
        chunks.append(line[:-2] + pad + b'"}' + eol)
    result = b"".join(chunks)
    if len(result) != 65536:
        raise ValueError("unexpected tile length")
    return result


def project(data):
    """Only for valid scale fixtures: keys flat, integer IDs, string cells."""
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\r\n")
    rows = []
    for line in io.BytesIO(data):
        obj = json.loads(line)
        writer.writerow([obj.get(key, "") for key in ("id", "level", "msg", "missing")])
        rows.append(output.getvalue()[:-2] + "\n")  # retain quoted CR and LF inside cells
        output.seek(0)
        output.truncate()
    return "".join(rows).encode()


def workloads():
    data = tile()
    result = project(data)
    end = b'{"level":"END","id":-1,"msg":"no trailing newline"}'
    for name, count in SIZES.items():
        yield name, count, data, result, end
    for key in (b'msg', b'ignored'):
        line = b'{"id":0,"' + key + b'":"x,' + b'z' * LONG + b'"}\r\n'
        yield f"long-{key.decode()}", 1, line, project(line), data + end


def manifest(folder=None):
    records = {case.name: describe(case) for case in checks()}
    scales = {}
    for name, count, data, result, tail in workloads():
        source = hashlib.sha256()
        expected = hashlib.sha256(HEADER)
        handle = (folder / name).open("xb") if folder else None
        try:
            for _ in range(count):
                source.update(data)
                expected.update(result)
                if handle:
                    handle.write(data)
            source.update(tail)
            suffix = project(tail)
            expected.update(suffix)
            if handle:
                handle.write(tail)
        finally:
            if handle:
                handle.close()
                (folder / name).chmod(0o400)
        scales[name] = {"bytes": len(data) * count + len(tail),
                        "rows": data.count(b"\n") * count + tail.count(b"\n") + 1,
                        "stdin": source.hexdigest(), "stdout": expected.hexdigest(),
                        "stdout_bytes": len(HEADER) + len(result) * count + len(suffix),
                        "args": list(args("id,level,msg,missing")), "exit": 0, "stderr": ""}
    return {"checks": records, "scales": scales}
