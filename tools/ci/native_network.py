#!/usr/bin/env python3
"""Actual native network regression of the rebuilt seed compiler.

Use the existing ordinary Yavo sources byte-for-byte. No external destinations,
system network changes, new compiler modes or cross-built-as-native evidence.
Store complete command outcomes even on individual failure, in a fresh output.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import time

ROOT = Path(__file__).resolve().parents[2]
CASES = (
    ('legacy', 'experiments/yv-d5-tcp/probe.yv', 'loopback=ok binary=ok timeout=ok eof=ok stale=ok'),
    ('tcp', 'examples/net-loopback/net_test.yv', 'net: IPv4 + IPv6 binary half-close round trips; 300 error drops'),
    ('buffer', 'examples/net-loopback/buffer_test.yv',
     'buffer: IPv4/IPv6 65536 exact bytes per direction; short read, EOF, timeout, precedence, 300 drops'),
    ('endpoint', 'examples/net-loopback/endpoint_test.yv',
     'endpoints: 288 paired snapshots, half-close and closed owners'),
    ('udp', 'examples/net-datagram/udp_test.yv',
     'IPv4 and IPv6 source/length/content, empty, truncated, next datagram, timeout, closure, scoped sharing, 300 errors: passed'),
    ('resolve', 'examples/net-resolve/resolve_test.yv',
     'resolve: numeric v4/v6, service port, rejected inputs passed'),
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def execute(args, cwd, timeout, directory, name):
    args = [str(x) for x in args]
    started = time.monotonic()
    try:
        result = subprocess.run(args, cwd=cwd, env={**os.environ, 'YAVO_NO_CACHE': '1'},
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
        code, out, err, timed_out = result.returncode, result.stdout, result.stderr, False
    except subprocess.TimeoutExpired as exc:
        code, out, err, timed_out = None, exc.stdout or b'', exc.stderr or b'', True
    except OSError as exc:
        code, out, err, timed_out = None, b'', str(exc).encode('utf-8'), False
    (directory / (name + '.stdout')).write_bytes(out)
    (directory / (name + '.stderr')).write_bytes(err)
    return dict(argv=args, cwd=str(cwd), exit_code=code, timed_out=timed_out,
                elapsed_ms=round((time.monotonic()-started)*1000), stdout_sha256=sha(out),
                stderr_sha256=sha(err)), out, err


def main(compiler, output):
    compiler = compiler.resolve(strict=True)
    output = output.absolute()
    output.mkdir(parents=True)
    version, vout, verr = execute([compiler, '--version'], ROOT, 15, output, 'compiler-version')
    receipt = dict(schema='yavo-native-network/1', host=platform.platform(), machine=platform.machine(),
                   compiler_sha256=sha(compiler.read_bytes()), version=version, cases=[],
                   scope='actual native self-owned IPv4/IPv6 loopback and numeric resolver; no external DNS')
    passed = version['exit_code'] == 0 and not verr
    for name, rel, expected in CASES:
        source = ROOT / rel
        suffix = '.exe' if os.name == 'nt' else ''
        program = output / (name + suffix)
        build, bout, berr = execute([compiler, 'build', source, '--release', '-o', program],
                                    ROOT, 600, output, name+'-build')
        entry = dict(name=name, source=rel, source_sha256=sha(source.read_bytes()), build=build,
                     expected_stdout=expected+'\n', passed=False)
        if build['exit_code'] == 0 and not berr and program.is_file():
            entry['binary_sha256'] = sha(program.read_bytes())
            evidence, out, err = execute([program], ROOT, 180, output, name+'-run')
            entry['run'] = evidence
            entry['passed'] = evidence['exit_code'] == 0 and not err and out.replace(b'\r\n',b'\n') == (expected+'\n').encode()
        receipt['cases'].append(entry)
        passed = passed and entry['passed']
        print(f"{name}: {'PASS' if entry['passed'] else 'FAIL'}", flush=True)
        # Persist each independently adjudicated case; don't lose earlier
        # evidence if a later native build or invocation terminates the job.
        receipt['passed'] = False
        (output/'receipt.json').write_text(json.dumps(receipt, indent=2, sort_keys=True)+'\n', encoding='utf-8')
    receipt['passed'] = bool(passed)
    (output/'receipt.json').write_text(json.dumps(receipt, indent=2, sort_keys=True)+'\n', encoding='utf-8')
    return 0 if passed else 1


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--compiler',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path)
    a = p.parse_args()
    raise SystemExit(main(a.compiler,a.output))
