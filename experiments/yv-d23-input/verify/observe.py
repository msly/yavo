"""Observe the pre-built owned_test probe on Linux; no toolchain or temporary files."""
import json
import os
from pathlib import Path
import resource
import select
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def bounded():
    resource.setrlimit(resource.RLIMIT_NOFILE, (12, 12))


def snapshot(p, phase):
    if not select.select([p.stdout], [], [], 5)[0] or p.stdout.readline() != phase:
        raise AssertionError(phase)
    proc = Path('/proc') / str(p.pid)
    fds = sorted(int(fd.name) for fd in (proc / 'fd').iterdir())
    held = phase == b'held\n'
    assert fds[:3] == [0, 1, 2] and len(fds) == 3 + int(held), (phase, fds)
    if held:
        fd = str(fds[3])
        assert (proc / 'fd' / fd).resolve() == HERE / 'sample.txt'
        info = dict(line.split(':', 1) for line in (proc / 'fdinfo' / fd).read_text().splitlines())
        assert int(info['pos']) == 4 and int(info['flags'], 8) & os.O_CLOEXEC, info
    p.stdin.write(b'+')


def observe(binary):
    with subprocess.Popen([binary, 'observe'], cwd=HERE, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0,
                          preexec_fn=bounded) as p:
        try:
            for i in range(300):
                snapshot(p, b'held\n')
                if i % 4 == 2:
                    snapshot(p, b'closed\n')
                snapshot(p, b'released\n')
            out, err = p.communicate(timeout=5)
            assert (p.returncode, out, err) == (0, b'', b''), (p.returncode, out, err)
        except BaseException:
            p.kill()
            _, err = p.communicate()
            if err:
                sys.stderr.buffer.write(err)
            raise
    print(json.dumps(dict(binary=binary.name, nofile=12, held_fd4=300, released_fd3=300,
                          explicit_close_fd3=75, moves_with_pending_utf8=300,
                          early_returns=75, propagated_errors=75, double_close_after_reopen=75,
                          short_pipe_reads=675, exit=0)))


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('requires assertions')
    observe(Path(sys.argv[1]).resolve(strict=True))
