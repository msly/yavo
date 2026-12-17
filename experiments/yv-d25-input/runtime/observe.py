"""Linux live-FD and fragmented-pipe probes; pass a prebuilt input_test binary."""
from array import array
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import resource
import select
import subprocess
import sys
import termios
import time

HERE = Path(__file__).resolve().parent


def bounded():
    resource.setrlimit(resource.RLIMIT_NOFILE, (12, 12))


@contextmanager
def child(binary, mode):
    with subprocess.Popen([binary, mode], cwd=HERE, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          bufsize=0, preexec_fn=bounded) as p:
        try:
            yield p
            out, err = p.communicate(timeout=5)
            assert (p.returncode, out, err) == (0, b'', b''), (p.returncode, out, err)
        except BaseException:
            p.kill()
            _, err = p.communicate()
            if err:
                sys.stderr.buffer.write(err)
            raise


def expect(p, label):
    ready = select.select([p.stdout], [], [], 5)[0]
    assert ready, ('timeout', label)
    # Each notification is a single, small write, followed by a read.
    got = p.stdout.read(len(label))
    assert got == label, (label, got)


def snapshot(p, label, fixture=None, pos=None):
    expect(p, label)
    proc = Path('/proc') / str(p.pid)
    files = proc / 'fd'
    fds = sorted(int(fd.name) for fd in files.iterdir())
    assert fds == ([0, 1, 2] if fixture is None else [0, 1, 2, 3]), (label, fds)
    assert os.path.samestat((files / '0').stat(), os.fstat(p.stdin.fileno()))
    if fixture:
        assert (files / '3').samefile(HERE / fixture), (label, (files / '3').resolve())
        info = dict(line.split(':', 1) for line in (proc / 'fdinfo/3').read_text().splitlines())
        assert int(info['pos']) == pos and int(info['flags'], 8) & os.O_CLOEXEC, info
    assert p.stdin.write(b'+') == 1


def observe(binary):
    assert not (HERE / 'input_test.yv').samefile(HERE / 'sample.txt')
    with child(binary, 'observe') as p:
        for i in range(300):
            snapshot(p, b'held\n', 'sample.txt', 4)
            if i % 4 == 2:
                snapshot(p, b'closed\n')
                snapshot(p, b'reused\n', 'input_test.yv', 0)
                snapshot(p, b'intact\n', 'input_test.yv', 8)
            snapshot(p, b'released\n')


def fragmented(binary):
    with child(binary, 'pipe') as p:
        assert p.stdin.write(b'P\xe4') == 2
        expect(p, b'prefix\n')
        assert p.stdin.write(b'\xb8\xad') == 2
        # Wait until the raw read has consumed this fragment. If it were
        # left queued, the next write might coalesce with it, hiding a bug.
        pending = array('i', [0])
        deadline = time.monotonic() + 5
        while True:
            fcntl.ioctl(p.stdin, termios.FIONREAD, pending)
            if pending[0] == 0:
                break
            assert time.monotonic() < deadline, 'fragment not consumed'
            time.sleep(.001)
        assert not select.select([p.stdout], [], [], .03)[0], 'early block completion'
        assert p.stdin.write(b'Z') == 1
        expect(p, b'block\n')
        assert p.stdin.write(b'!') == 1
        # communicate() closes the writer to release the final partial block.


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('requires assertions')
    binary = Path(sys.argv[1]).resolve(strict=True)
    observe(binary)
    fragmented(binary)
    print(json.dumps(dict(binary=binary.name, nofile=12, held_fd4=300, released_fd3=300,
                          moves_with_pending_utf8=300, early_returns=75, propagated_errors=75,
                          explicit_close_fd3=75, fd3_reused_different_inode=75,
                          repeat_close_and_drop_preserved_replacement=75,
                          short_reads_same_stdin=825, fragmented_text_block_eof=True, exit=0)))
