#!/usr/bin/env python3
"""Actual native network regression of the rebuilt seed compiler.

Use the existing ordinary Yavo sources byte-for-byte. No external destinations,
system network changes, new compiler modes or cross-built-as-native evidence.
Store complete command outcomes even on individual failure, in a fresh output.
"""
import argparse
import errno
import hashlib
import json
import os
from pathlib import Path
import platform
import socket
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


def native_udp_control():
    """Only Darwin uses this independent, same-host capability observation.
    Do not modify sysctl or infer an OS cap from a Yavo failure."""
    maximum = bytes(i % 251 for i in range(65507))
    recovery = maximum[:8192]
    result = dict(system=platform.system(), size=len(maximum), status='invalid')
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
            sender.bind(('127.0.0.1', 0))
            receiver.bind(('127.0.0.1', 0))
            receiver.settimeout(1)
            try:
                sent = sender.sendto(maximum, receiver.getsockname())
            except OSError as exc:
                result.update(status='Io', stage='send', errno=exc.errno)
                if exc.errno != errno.EMSGSIZE or exc.errno != 40:
                    return result
                receiver.settimeout(0.05)
                try:
                    data, source = receiver.recvfrom(65536)
                    result.update(no_datagram=False, unexpected_bytes=len(data))
                    return result
                except socket.timeout:
                    result['no_datagram'] = True
                receiver.settimeout(1)
                n = sender.sendto(recovery, receiver.getsockname())
                data, source = receiver.recvfrom(65536)
                result.update(recovery_size=len(recovery), recovery_exact=n == len(recovery) and data == recovery
                              and source == sender.getsockname())
                return result
            data, source = receiver.recvfrom(65536)
            result.update(status='OK', exact=sent == len(maximum) and data == maximum and source == sender.getsockname())
            return result
    except OSError as exc:
        result.update(status='invalid', native_error=exc.errno, detail=str(exc))
        return result


def udp_parameters(observed):
    # Positive permission comes only from exact independently observed native
    # evidence. Never infer it from a failing test binary or a platform name.
    if not isinstance(observed, dict) or observed.get('system') != 'Darwin' or observed.get('size') != 65507:
        raise ValueError('missing native UDP evidence')
    if observed.get('status') == 'OK' and observed.get('exact') is True:
        return []
    if (observed.get('status') == 'Io' and observed.get('stage') == 'send' and observed.get('errno') == 40
            and observed.get('no_datagram') is True and observed.get('recovery_size') == 8192
            and observed.get('recovery_exact') is True):
        return ['--expected-max-send-io', '40']
    raise ValueError('native UDP result cannot authorize the test-only alternate')


def check_udp_parameters():
    # Synthetic predicate controls only: actual capability is checked separately.
    fixture = dict(system='Darwin', size=65507, status='Io', stage='send', errno=40,
                   no_datagram=True, recovery_size=8192, recovery_exact=True)
    if udp_parameters(fixture) != ['--expected-max-send-io', '40']:
        raise ValueError('exact oracle control')
    if udp_parameters(dict(system='Darwin', size=65507, status='OK', exact=True)) != []:
        raise ValueError('native success must not select alternate')
    negative = [None, {}, {**fixture, 'system':'Linux'}, {**fixture, 'size':65508},
                {**fixture, 'stage':'receive'}, {**fixture, 'errno':41},
                {**fixture, 'no_datagram':False}, {**fixture, 'recovery_size':128},
                {**fixture, 'recovery_exact':False}, dict(system='Darwin',size=65507,status='OK',exact=False)]
    for row in negative:
        try:
            udp_parameters(row)
        except ValueError:
            continue
        raise ValueError('unsafe UDP oracle control accepted')
    return dict(synthetic_positive=2, synthetic_negative=len(negative))


def main(compiler, output):
    compiler = compiler.resolve(strict=True)
    output = output.absolute()
    output.mkdir(parents=True)
    version, vout, verr = execute([compiler, '--version'], ROOT, 15, output, 'compiler-version')
    receipt = dict(schema='yavo-native-network/1', host=platform.platform(), machine=platform.machine(),
                   compiler_sha256=sha(compiler.read_bytes()), version=version, cases=[],
                   scope='actual native self-owned IPv4/IPv6 loopback and numeric resolver; no external DNS')
    receipt['udp_oracle_checks'] = check_udp_parameters()
    passed = version['exit_code'] == 0 and not verr
    for name, rel, expected in CASES:
        source = ROOT / rel
        suffix = '.exe' if os.name == 'nt' else ''
        program = output / (name + suffix)
        build, bout, berr = execute([compiler, 'build', source, '--release', '-o', program],
                                    ROOT, 600, output, name+'-build')
        entry = dict(name=name, source=rel, source_sha256=sha(source.read_bytes()), build=build,
                     expected_stdout=expected+'\n', passed=False)
        args = []
        control_valid = True
        if name == 'udp' and platform.system() == 'Darwin':
            entry['native_udp_control'] = native_udp_control()
            try:
                args = udp_parameters(entry['native_udp_control'])
            except ValueError as exc:
                # Run the unchanged default requirement too, but do not mark
                # an unsupported/unobserved alternate as a passed test.
                entry['native_udp_control_error'] = str(exc)
                control_valid = False
        entry['test_arguments'] = args
        if build['exit_code'] == 0 and not berr and program.is_file():
            entry['binary_sha256'] = sha(program.read_bytes())
            evidence, out, err = execute([program, *args], ROOT, 180, output, name+'-run')
            entry['run'] = evidence
            entry['passed'] = control_valid and evidence['exit_code'] == 0 and not err and out.replace(b'\r\n',b'\n') == (expected+'\n').encode()
            if name == 'udp':
                negatives = []
                for suffix, bad in [('wrong-errno',['--expected-max-send-io','41']),('missing-errno',['--expected-max-send-io'])]:
                    control, cout, cerr = execute([program, *bad], ROOT, 15, output, 'udp-'+suffix)
                    control['passed'] = control['exit_code'] == 2 and not cout and not cerr
                    negatives.append(control)
                if not args and control_valid:
                    # On systems where 65507 is required, a fabricated
                    # EMSGSIZE expectation must fail on the actual success.
                    control, cout, cerr = execute([program,'--expected-max-send-io','40'], ROOT, 180, output, 'udp-false-oracle')
                    control['passed'] = control['exit_code'] == 101 and not cout and b'[P-ASSERT]' in cerr
                    negatives.append(control)
                entry['negative_controls'] = negatives
                entry['passed'] = entry['passed'] and all(x['passed'] for x in negatives)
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
