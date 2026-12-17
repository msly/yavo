"""Local child for process-batch/check.py. No subprocesses, shell or network."""
import json
import os
from pathlib import Path
import signal
import sys
import threading
import time


def write(stream, data):
    stream.buffer.write(data)
    stream.buffer.flush()


def main(mode, *args):
    if mode == "argv":
        write(sys.stdout, json.dumps(args, ensure_ascii=False).encode("utf-8"))
    elif mode == "state":
        assert sys.stdin.buffer.read() == b""
        assert "BATCH_SENTINEL" not in os.environ
        write(sys.stdout, b"clean")
    elif mode == "streams":
        # A reader that drains stdout to EOF before stderr (or vice versa)
        # will deadlock: neither stream closes until BOTH writers finish.
        a = threading.Thread(target=write, args=(sys.stdout, b"o" * int(args[0])))
        a.start()
        write(sys.stderr, b"e" * int(args[1]))
        a.join()
        return int(args[2])
    elif mode == "bytes":
        write(sys.stdout, "雨\r\n\t\0\"\\".encode("utf-8"))
        write(sys.stderr, b"\xff\0z\n")
    elif mode == "signal":
        os.kill(os.getpid(), signal.SIGTERM)
    elif mode == "mark":
        Path(args[0]).write_text(str(os.getpid()), encoding="ascii")
    elif mode == "timeout":
        Path("timeout.pid").write_text(str(os.getpid()), encoding="ascii")
        write(sys.stdout, b"started\n")
        write(sys.stderr, b"waiting\n")
        time.sleep(15)
        return 11
    elif mode == "reaped":
        # Run in the *next window*, before process-batch can itself exit.
        # POSIX kill(pid, 0) also detects an unreaped direct child.
        for name in args:
            pid = int(Path(name).read_text(encoding="ascii"))
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                continue
            return 12
        write(sys.stdout, b"reaped")
    elif mode == "pair":
        # A rendezvous requires real overlap. Reverse completion order.
        Path("ready-" + args[0]).touch()
        end = time.monotonic() + 5
        while not Path("ready-" + args[1]).exists():
            if time.monotonic() > end:
                return 13
            time.sleep(0.01)
        if args[0] == "first":
            time.sleep(0.2)
        write(sys.stdout, args[0].encode("ascii"))
        Path("done-" + args[0]).touch()
    elif mode == "after":
        if not all(Path("done-" + name).exists() for name in args):
            return 14
        write(sys.stdout, b"after")
    else:
        return 15
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
