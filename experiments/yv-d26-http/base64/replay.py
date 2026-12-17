"""Linux: reproduce the D25 fragment race on a real pipe, not a mocked ioctl."""
import argparse
import array
import fcntl
import hashlib
import json
import os
from pathlib import Path
import runpy
import signal
import termios
import time

experiments = Path(__file__).resolve().parents[2]
oracle = runpy.run_path(str(experiments / 'yv-d16-base64/verify/check.py'))
# The original D16 verifier pins and loads the unchanged D14 pipe helpers.
child, fragment, check = (oracle[name] for name in ('child', 'fragment', 'check'))
cases = [(b'Zg=!', 7, 'invalid-padding', b'foo'),
         (b'Zh==', 5, 'noncanonical-tail', b'foo'),
         (b'Zg==!', 8, 'trailing-data', b'foof'),
         (b'Zg\0', 6, 'invalid-byte', b'foo')]


def pending(fd):
    n = array.array('i', [0])
    fcntl.ioctl(fd, termios.FIONREAD, n, True)
    return n[0]


class ScheduledPoll:
    """Hold the consumer until the fixture has sampled the final byte."""
    def __init__(self, proc):
        self.proc, self.stdin = proc, proc.stdin
        os.kill(proc.pid, signal.SIGSTOP)
        limit = time.monotonic() + 2
        while time.monotonic() < limit:
            pid, status = os.waitpid(proc.pid, os.WNOHANG | os.WUNTRACED)
            if pid and os.WIFSTOPPED(status):
                return
            if pid:
                raise AssertionError(('premature exit', status))
            time.sleep(0.0005)
        raise TimeoutError('no stop acknowledgement')

    @property
    def returncode(self):
        return self.proc.returncode

    def poll(self):
        # Entered AFTER the original ioctl, BEFORE its first actual poll.
        check('pending before resume', pending(self.stdin), 1)
        os.kill(self.proc.pid, signal.SIGCONT)
        self.proc.wait(timeout=2)
        return self.proc.poll()


def replay(binary, case, force):
    tail, offset, code, expected = case
    with child([binary, 'decode', '-'], Path.cwd()) as proc:
        for part in [b'Zm9v', *(bytes([b]) for b in tail[:-1])]:
            fragment(proc, part)
        receiver = ScheduledPoll(proc) if force else proc
        fault = None
        try:
            fragment(receiver, tail[-1:])
        except TimeoutError as exc:
            if not force:
                raise  # Never turn a failed unscheduled test into a pass.
            # Only this exact historical signature is evidence for the race.
            check('fixture exception', exc.args, (('producer blocked', tail[-1:], 1, 3),))
            fault = str(exc)
        if force and fault is None:
            raise AssertionError('expected original fixture failure')
        # Producer still open. Re-sample instead of trusting the stale integer.
        status = proc.wait(timeout=2)
        after = pending(proc.stdin)
        out, err = proc.stdout.read(), proc.stderr.read()
        check('result before EOF', (after, status, out, err),
              (0, 3, expected, f'error: byte {offset} {code}\n'.encode()))
        return dict(input_hex=(b'Zm9v' + tail).hex(), fixture_exception=fault,
                    pending_after_exit=after, exit=status, stdout=out.decode(),
                    stderr=err.decode())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('d24', type=Path)
    ap.add_argument('d25', type=Path)
    args = ap.parse_args()
    # Negative control: close a reader with a byte outstanding. Kernel EOF
    # alone does not make the pipe's unread byte disappear at the writer.
    rd, wr = os.pipe()
    try:
        os.write(wr, b'!')
        os.close(rd)
        negative = pending(wr)
        check('unread control', negative, 1)
    finally:
        os.close(wr)
    result = {'negative_control_unread': negative, 'pinned_fixture': oracle['PIN']}
    for name, binary in vars(args).items():
        digest = hashlib.sha256(binary.read_bytes()).hexdigest()
        forced = [replay(binary.resolve(), case, True) for case in cases]
        normal = [replay(binary.resolve(), case, False) for case in cases]
        result[name] = dict(sha256=digest, scheduled=forced, unscheduled=normal)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
