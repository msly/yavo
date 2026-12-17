"""Black-box UTF-8 and JSON checks; only the Yavo fixture opens sockets."""
import json
import os
from pathlib import Path
import subprocess
import sys


def check(binary):
    passed = 0

    def expect(args, code, out="", err=""):
        nonlocal passed
        proc = subprocess.run([binary, *args], input=b"", capture_output=True, timeout=15)
        result = (proc.returncode, proc.stdout, proc.stderr)
        expected = (code, out.encode(), err.encode())
        if result != expected:
            raise AssertionError((args, result, expected))
        if code == 0 and out.startswith("{"):
            json.loads(proc.stdout)
        passed += 1

    # Independent, literal expected response (no use of the Yavo encoder).
    expect([], 0, '{"segment":"例/+ ?","pairs":[["tag","a+b c"],["tag","二&=🚲"],["",""]]}\n')

    def echo(args, segment, pairs):
        body = json.dumps({"segment": segment, "pairs": pairs}, ensure_ascii=False, separators=(",", ":"))
        expect(args, 0, body + "\n")

    echo(["x"], "x", [])
    echo([""], "", [])
    echo(["--", "--raw", "flag", "-h"], "--raw", [["flag", "-h"]])
    echo(["a?b/c+#&", "q", "a b+c", "q", "", "", "值"], "a?b/c+#&",
         [["q", "a b+c"], ["q", ""], ["", "值"]])
    echo(["城市", "k&=", 'a"b\\c\n\t', "👍", "%2B"], "城市",
         [["k&=", 'a"b\\c\n\t'], ["👍", "%2B"]])
    echo(["--raw", "/echo/a+b%2Fc%3Fd?tag=a+b&tag=%2B&=z&x=&y&&="], "a+b/c?d",
         [["tag", "a b"], ["tag", "+"], ["", "z"], ["x", ""], ["y", ""], ["", ""]])
    echo(["--raw", "/echo/%25%32%46?q=%00&x=%26%3D&a=b=c"], "%2F",
         [["q", "\x00"], ["x", "&="], ["a", "b=c"]])
    echo(["--raw", "/echo/%F0%9F%9A%B2?"], "🚲", [])
    for target in ("/echo/%FF?q=ok", "/echo/x?x=1&tag=%41%FF", "/echo/a?%FF=v"):
        offset = target.index("%FF")
        expect(["--raw", target], 1, err='error: HTTP 400 {"error":"utf8","offset":%d}\n' % offset)
    for target in ("/echo/a/b?q=x", "/other"):
        expect(["--raw", target], 1, err='error: HTTP 404 {"error":"route"}\n')
    for target in ("/echo/%", "/echo/ok?q=%2G", "/echo/#", "/echo/a b", "relative", "/echo/" + "x" * 7995):
        expect(["--raw", target], 2, err="error: invalid request target\n")

    usage = "usage: url-query-loopback [--] [SEGMENT [KEY VALUE]...] | --raw TARGET\n"
    expect(["--help"], 0, usage)
    for args in (["--raw"], ["--"], ["arg", "lonely-key"]):
        expect(args, 2, err=usage)

    if os.name == "posix":
        read, write = os.pipe()
        os.close(read)
        with os.fdopen(write, "wb") as broken:
            proc = subprocess.run([binary], stdout=broken, stderr=subprocess.PIPE, input=b"", timeout=15)
        if (proc.returncode, proc.stderr) != (1, b"error: write\n"):
            raise AssertionError(("broken pipe", proc.returncode, proc.stderr))
        passed += 1
    print(f"url-query-loopback: {passed} passed")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve(strict=True))
