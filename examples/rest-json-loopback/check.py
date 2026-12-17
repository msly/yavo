"""Independent CLI oracle. Only the Yavo example creates sockets."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def compact(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def check(binary):
    passed = 0

    def expect(args, code, out="", err=""):
        nonlocal passed
        p = subprocess.run([binary, *args], input=b"", capture_output=True, timeout=12)
        error_ok = (p.stderr == err.encode() if isinstance(err, str) else err.fullmatch(p.stderr))
        if p.returncode != code or p.stdout != out.encode() or not error_ok:
            raise AssertionError((args, p.returncode, p.stdout, p.stderr, code, out, err))
        passed += 1

    def success(args, key, value, tags):
        expect(args, 0, compact({"key": key, "value": value, "tags": tags}) + "\n")

    def raw(target, body, lookup="k"):
        return ["--raw", target, body, lookup]

    def reject(args, status, reason):
        expect(args, 1, err=f"error: HTTP {status} " + compact({"error": reason}) + "\n")

    success([], "例/+ ?", "你好，Yavo!", ["a+b c", "二&=🚲"])
    success(["k", ""], "k", "", [])
    success(["--", "--raw", "a\nb", ""], "--raw", "a\nb", [""])
    success(["a?b/c%2F+#", 'q"\\\t值', "🌍", "🌍", "&="], "a?b/c%2F+#", 'q"\\\t值', ["🌍", "🌍", "&="])
    body = r'{"value":"\ud83d\udeb2\u0000","key":"\u006b","other":[null]}'
    success(raw("/kv?tag=a+b&tag=%2B&tag&tag=%E4%BA%8C", body), "k", "🚲\0", ["a b", "+", "", "二"])
    success(raw("/kv", '{"key":"k","value":"old","value":"new"}'), "k", "new", [])

    # Only GET receives the lookup key. A real lookup must fail on mismatch.
    reject(raw("/kv", body, "other"), 404, "missing")
    reject(raw("/other", body), 404, "route")
    reject(raw("/kv?tag=%FF", body), 400, "query")
    reject(raw("/kv?x=1", body), 400, "tag")
    for bad in ("", "[]", "{", body + "!", r'{"key":"k","value":"v","bad":"\ud800"}'):
        reject(raw("/kv", bad), 400, "json")
    reject(raw("/kv", '{"value":"v"}'), 400, "fields")
    reject(raw("/kv", '{"key":"k"}'), 400, "fields")
    reject(raw("/kv", '{"key":42,"value":""}'), 400, "key")
    reject(raw("/kv", '{"key":"k","value":true}'), 400, "value")
    reject(["", "v"], 400, "key")

    # The limit counts UTF-8 bytes, not code points. The port width varies.
    def payload(value):
        return compact({"key": "k", "value": value})

    value = "雪" + "a" * (4096 - len(payload("雪").encode()))
    success(raw("/kv", payload(value)), "k", value, [])
    expect(raw("/kv", payload(value + "b")), 1,
           err=re.compile(rb"error: http BodyTooLarge \(offset=[0-9]+ os=0\)\n"))

    for target in ("relative", "/kv?tag=%2G", "/kv?q=a b", "/" + "a" * 8000):
        expect(raw(target, body), 2, err="error: invalid request target\n")
    usage = "usage: rest-json-loopback [--] [KEY VALUE [TAG...]] | --raw TARGET BODY READ_KEY\n"
    expect(["--help"], 0, usage)
    for args in (["k"], ["--raw"], ["--"], ["-bad", "v"]):
        expect(args, 2, err=usage)
    if os.name == "posix":
        r, w = os.pipe()
        os.close(r)
        with os.fdopen(w, "wb") as broken:
            p = subprocess.run([binary], input=b"", stdout=broken, stderr=subprocess.PIPE, timeout=12)
        if (p.returncode, p.stderr) != (1, b"error: write\n"):
            raise AssertionError(("broken pipe", p.returncode, p.stderr))
        passed += 1
    print(f"rest-json-loopback: {passed} passed")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve(strict=True))
