"""From the repository root, run this script with the compiler path (see README).
Requires D7 in local git. Work on copies, bind only to fresh 127.0.0.1 ports.
The "close" fault is injected AFTER a real successful close. "token" faults
the otherwise validated token to exercise the defensive offset conversion.
"""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

BASE = "258ca3fdc0f1bfa85c6516d5d349c0cae7653f92"
MAIN = Path("examples/loopback-json/main.yv")
GOLD = MAIN.with_name("check.py")
DIGESTS = {
    "before": "0e7036d74b41890854878ddb36dfc9c6904405df8c292c83ec91d5b5a72f3c6d",
    "after": "800113b5952b715c6cffac4ad842134f4b2c94a335e3be911d095a19c5370700",
}
TRACE = b"trace: served\ntrace: closed\n"
INVALID = b"error: http InvalidTarget (offset=0 os=0)\n"
CASES = {
    "normal": (0, '你好，"Yavo" 👋\n'.encode(), b""),
    "404": (1, b"", b"error: HTTP status 404\n"),
    "primary": (1, b"", INVALID),
    "close": (1, b"", b"error: http CloseFailed (offset=4 os=7)\n"),
    "both": (1, b"", INVALID),
    "body": (1, b"", b"error: JSON value at byte 19\n"),
    "token": (1, b"", b"error: JSON escape at byte 28\n"),
}


def inject(text):
    text = text.replace("http.close(listener)", "tracedClose(listener)")
    text = text.replace("fn serve(", '''fn test(mode: str) -> bool {
    let argv = os.args()
    return argv.len() == 2 && argv[1] == mode
}

fn tracedClose(listener: int) -> () ! HttpError {
    try http.close(listener)
    eprintln("trace: closed")
    if test("close") || test("both") {
        return err(HttpError{code: "CloseFailed".toString(), offset: 4, osCode: 7})
    }
}

fn serve(listener: int, timeoutMs: int) -> () ! HttpError {
    let served = actual(listener, timeoutMs)
    eprintln("trace: served")
    return served
}

fn actual(''', 1)
    text = text.replace('let timeoutMs = 3000', '''var timeoutMs = 3000
    var target = "/v1/info"
    if test("404") { target = "/other" }
    if test("primary") || test("both") {
        target = "invalid"
        timeoutMs = 30
    }''').replace('http.get(port, "/v1/info", timeoutMs)', 'http.get(port, target, timeoutMs)')
    text = text.replace("return query(args[1])", 'return query("message")')
    text = text.replace('let response = fetch()', 'var response = fetch()')
    text = text.replace('    let fields:', r'''    if test("body") { response.body = "{\"é\":42,\"message\":]}".toString() }
    let fields:''')
    return text.replace('    let token = response.body[span.start..span.end]', r'''    var token = response.body[span.start..span.end]
    if test("token") { token = "\"z\\x\"" }''')


def build(yavo, binary, code):
    if shutil.disk_usage(binary.parent).free < 3 * 1024**3 + 128 * 1024**2:
        raise SystemExit("Need 128 MiB above 3 GiB free-space floor")
    y = binary.with_suffix(".yv")
    c = binary.with_suffix(".c")
    y.write_text(code, encoding="utf-8")
    sp.run([yavo, "check", y], check=True, timeout=30)
    sp.run([yavo, "emit-c", y, "-o", c], check=True, timeout=30)
    sp.run(["gcc", "-std=c17", "-pthread", "-O1", "-g", "-fno-omit-frame-pointer",
            "-fno-pie", "-no-pie", "-fsanitize=address,undefined", "-DYV_ALLOC_CHECK",
            "-Icompiler/runtime", c, "-o", binary, "-lm"], check=True, timeout=120)


def main(yavo):
    os.environ.update(YAVO_ALLOC_CHECK="1", ASAN_OPTIONS="detect_leaks=0:halt_on_error=1",
                      UBSAN_OPTIONS="halt_on_error=1")
    print("GCC ASan/UBSan, YAVO_ALLOC_CHECK=1, LSan disabled", flush=True)
    for name in (yavo, GOLD, Path("compiler/runtime/yavo_rt.h")):
        print(hashlib.sha256(name.read_bytes()).hexdigest(), name.name, flush=True)
    if GOLD.read_bytes() != sp.check_output(["git", "show", f"{BASE}:{GOLD}"]):
        raise SystemExit("The original loopback-json checks have changed")
    with tempfile.TemporaryDirectory(prefix="yv-d8-loop-probe-") as tmp:
        for side, source in (("before", sp.check_output(["git", "show", f"{BASE}:{MAIN}"])),
                             ("after", MAIN.read_bytes())):
            digest = hashlib.sha256(source).hexdigest()
            if digest != DIGESTS[side]:
                raise SystemExit(f"Unfrozen {side}: {digest}")
            print(side, digest, flush=True)
            binary = Path(tmp) / side
            build(yavo, binary, source.decode())
            sp.run([sys.executable, "-B", GOLD, binary], timeout=200, check=True)
            probe = Path(tmp) / (side + "-probe")
            build(yavo, probe, inject(source.decode()))
            for mode, (status, out, diagnostic) in CASES.items():
                p = sp.run([probe, mode], input=b"", capture_output=True, timeout=10)
                actual = p.returncode, p.stdout, p.stderr
                if actual != (status, out, TRACE + diagnostic):
                    raise SystemExit(f"{side} {mode}: {actual}")
                print(side, mode, status, repr(p.stdout.decode()), repr(p.stderr.decode()), flush=True)
    print("PASS: 12 original checks + 7 traced fixtures per version")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True))
