"""Force D26's actual Linux pipe schedule before/after the D27 fixture change."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time

BASE = '444fba6acbbbcc8fd159d158e644d52ce2de876e'
ROOT = Path(__file__).resolve().parents[3]
REPLAY = Path('experiments/yv-d26-http/base64/replay.py')
FROZEN = {
    REPLAY: '331b3d403e63d7576ad886322e34ea1537e2502fc66cdd103a6deac171a0ec52',
    Path('experiments/yv-d16-base64/verify/check.py'): 'a81c18b7809f1e84d231314ead6297c6a9c350e963a975cdd9af72756961c40c',
    Path('experiments/yv-d14-stream/verify/streams.py'): '5129f788a94ca54abde723501308cde2737db0a7874dfa30471296864d59d430',
}


def frozen(scratch):
    # D26's script imports the D16 driver, which pins D14. Run the exact
    # archived trio in isolation without editing it or using stale bytecode.
    with tempfile.TemporaryDirectory(dir=scratch) as tmp:
        for path, digest in FROZEN.items():
            content = subprocess.check_output(['git', 'show', f'{BASE}:{path}'], cwd=ROOT)
            if hashlib.sha256(content).hexdigest() != digest:
                raise AssertionError(('invalid D26 snapshot', path))
            dest = Path(tmp) / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)
        return runpy.run_path(str(Path(tmp) / REPLAY))


def repaired(d26, binary, case, force):
    tail, offset, reason, prefix = case
    with d26['child']([binary, 'decode', '-'], ROOT) as proc:
        for part in [b'Zm9v', *(bytes([b]) for b in tail[:-1])]:
            d26['fragment'](proc, part)
        receiver = d26['ScheduledPoll'](proc) if force else proc
        d26['fragment'](receiver, tail[-1:], final_exit=3)
        status = proc.wait(timeout=2)  # writer stays open
        n = d26['pending'](proc.stdin)
        out, err = proc.stdout.read(), proc.stderr.read()
        d26['check']('D27 early reject', (n, status, out, err),
                     (0, 3, prefix, f'error: byte {offset} {reason}\n'.encode()))
        return dict(input_hex=(b'Zm9v' + tail).hex(), pending_after_exit=n, exit=status,
                    stdout=out.decode(), stderr=err.decode())


def controls(d26):
    # SIGSTOP before writing, SIGCONT only after pending==1. A consumer
    # that never reads must fail, even with the expected error status.
    for source, expected, failure, details in [
        ('import select; select.select([0],[],[]); raise SystemExit(3)', 3, TimeoutError, ('producer blocked', b'!', 1, 3)),
        ('import os; os.read(0,1); raise SystemExit(7)', 3, AssertionError, ('unexpected fragment exit', 7, 3)),
        ('import os; os.read(0,1); raise SystemExit(3)', None, AssertionError, ('unexpected fragment exit', 3, None)),
    ]:
        with d26['child']([sys.executable, '-B', '-c', source], ROOT) as proc:
            try:
                d26['fragment'](d26['ScheduledPoll'](proc), b'!', final_exit=expected)
            except failure as exc:
                d26['check']('reject reason', exc.args, (details,))
            else:
                raise AssertionError(('unexpected fragment acceptance', details))

    d26['check']('fixed deadline', d26['oracle']['helpers']['TIMEOUT'], 10)
    with d26['child']([sys.executable, '-B', '-c', 'import time; time.sleep(60)'], ROOT) as proc:
        start = time.monotonic()
        try:
            d26['fragment'](proc, b'!', final_exit=3)
        except TimeoutError as exc:
            d26['check']('live nonreader', exc.args, (('producer blocked', b'!', 1, None),))
            elapsed = time.monotonic() - start
            if elapsed < 10 or proc.poll() is not None:
                raise AssertionError(('early timeout or child exit', elapsed))
            return elapsed
        raise AssertionError('live nonreader went undetected')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('base64', type=Path)
    ap.add_argument('--scratch', type=Path, required=True)
    args = ap.parse_args()
    binary = args.base64.resolve(strict=True)
    old = frozen(args.scratch.resolve(strict=True))
    new = runpy.run_path(str(ROOT / REPLAY))
    tests = old['cases']
    old['check']('vectors', new['cases'], tests)
    before = [old['replay'](binary, case, True) for case in tests]
    scheduled = [repaired(new, binary, case, True) for case in tests]
    normal = [repaired(new, binary, case, False) for case in tests]
    old['check']('forced vs normal', scheduled, normal)
    old['check']('old vs new wire bytes', scheduled,
                 [{k: v for k, v in row.items() if k != 'fixture_exception'} for row in before])
    print(json.dumps(dict(executable=hashlib.sha256(binary.read_bytes()).hexdigest(),
                          old_pin=old['oracle']['PIN'], new_pin=new['oracle']['PIN'],
                          before=before, forced=scheduled, normal=normal,
                          controls=['unread', 'wrong-status', 'nonfinal', 'live-nonreader'],
                          live_timeout_seconds=controls(new)), indent=2))
