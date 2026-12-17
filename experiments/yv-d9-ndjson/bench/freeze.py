"""Build D9 inputs without consulting either executable; verify D8's actual bytes."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT / "benchmarks/yv-d2"),
                str(ROOT / "experiments/yv-d8-errors/verification")]
import verify as d2
import measure as d8

digest = d2.digest
require = d2.require
GOLDEN = HERE / "golden.json"
BASE = "be4898cb4f00de0db3414e79dd03f6e134b4bd23"
FIELDS = d2.fx.args("id,level,msg,missing")


def space(path):
    require(shutil.disk_usage(path).free > 3 * 1024**3 + 192 * 1024**2, "3 GiB reserve")


def extras():
    # D8 byte-for-byte, including CRLF and duplicate shape. The I/O device
    # here, like D2, is a redirected file rather than a Python pipe.
    yield "d8", d8.DATA, d8.CSV, d2.fx.args("s,x")
    # Mix escaped keys, Unicode scalars and surrogate pairs with raw UTF-8,
    # CSV quoting, embedded CR/LF, ignored escapes, and missing fields.
    unicode = (b'{"id":1,"level":"WARN","m\\u0073g":"\\uD83D\\uDE03,\\\"!\\\"\\r\\n\\t\\\\","x":"\\u263A"}\n'
               + '{"msg":"你好🚀,世界","level":"日志","id":2}\r\n'.encode()
               + b'{"id":3,"msg":"\\u03bb\\u96ea\\u0000\\b\\f","x":["\\/",{}]}\n')
    # 128 ignored properties surround three selected ones, including a late
    # duplicate ID. Use the standard library json+csv oracle for all new rows.
    junk = [b'"attr%03d":[%d,{"s":"x\\u002cy","f":false}]' % (i, i) for i in range(128)]
    wide = (b'{"id":-1,' + b','.join(junk[:64]) + b',"msg":"selected",'
            + b','.join(junk[64:]) + b',"level":"INFO","id":12}\n')
    for name, block in [("unicode", unicode), ("wide", wide)]:
        count = (8 * 1024**2) // len(block)
        yield name, block * count, d2.fx.HEADER + d2.fx.project(block) * count, FIELDS


def generate(folder):
    space(folder.parent)
    folder.mkdir()
    cases = d2.verify(folder)  # Verifies pinned golden.json, offsets and scale oracle.
    for name, data, out, args in extras():
        with (folder / name).open("xb") as f:
            f.write(data)
        (folder / name).chmod(0o400)
        cases[name] = dict(bytes=len(data), rows=data.count(b"\n"), stdin=d2.fx.sha(data),
                           stdout=d2.fx.sha(out), stdout_bytes=len(out), args=list(args),
                           exit=0, stderr="")
    return dict(d2_truth=d2.DIGEST, scales=cases)


def validate(folder):
    manifest = json.loads(GOLDEN.read_text())
    require(digest(d2.GOLDEN) == manifest["d2_truth"] == d2.DIGEST, "D2 truth differs")
    for name, case in manifest["scales"].items():
        path = folder / name
        require(path.stat().st_size == case["bytes"] and digest(path) == case["stdin"],
                f"input changed: {name}")
    return manifest["scales"]


def accept(binary, folder):
    space(folder.parent)
    passed = d2.check(binary, folder)  # actual D2 stderr, byte offsets, status, output
    observations = {}
    with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
        for name, expected in validate(folder).items():
            (Path(temp) / name).hardlink_to(folder / name)
            d2.run_once(binary, Path(temp), name, expected)
            observations[name] = digest(Path(temp) / "stdout")
    return dict(executable=digest(binary), checks=passed, stdout=observations)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path, help="new directory under a scratch path")
    parser.add_argument("baseline", type=Path)
    parser.add_argument("--freeze", action="store_true", help="one-time initial lock only")
    args = parser.parse_args()
    manifest = generate(args.inputs)
    if args.freeze:
        with GOLDEN.open("x") as f:
            json.dump(manifest, f, indent=2)
            f.write("\n")
    require(manifest == json.loads(GOLDEN.read_text()), "regenerated oracle differs")
    result = accept(args.baseline.resolve(strict=True), args.inputs)
    print(json.dumps(dict(base=BASE, golden=digest(GOLDEN), **result), indent=2))


if __name__ == "__main__":
    main()
