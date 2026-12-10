"""Independent process fixtures for the file-capture executor contract."""
from pathlib import Path
import os
import subprocess
import sys
import time


def emit(fd, payload):
    while payload:
        payload = payload[os.write(fd, payload):]


def main():
    mode = sys.argv[1]
    if mode == "large":
        emit(1, b"O" * (2 * 1024 * 1024))
        emit(2, b"E" * (2 * 1024 * 1024))
    elif mode == "sleep":
        time.sleep(5)
    elif mode == "exit":
        return 17
    elif mode == "input":
        emit(1, b"received:" + sys.stdin.buffer.read() + b"\n")
        emit(2, b"input-received\n")
    elif mode == "finite-parent":
        emit(1, b"parent-exit\n")
        subprocess.Popen([sys.executable, __file__, "finite-child"])
    elif mode == "finite-child":
        time.sleep(0.05)
        emit(1, b"child-complete\n")
        emit(2, b"child-error-stream\n")
    elif mode == "unrelated":
        time.sleep(1.7)
        emit(1, b"unrelated-alive\n")
    elif mode in ("orphan-parent", "branch", "leaf"):
        root = Path(sys.argv[2])
        (root / (mode + ".pid")).write_text(str(os.getpid()) + "\n", encoding="ascii")
        if mode != "leaf":
            next_mode = "branch" if mode == "orphan-parent" else "leaf"
            subprocess.Popen([sys.executable, __file__, next_mode, str(root)])
        if mode == "orphan-parent":
            deadline = time.monotonic() + 4
            while not (root / "leaf.pid").is_file():
                if time.monotonic() >= deadline:
                    return 91
                time.sleep(0.01)
            emit(1, b"parent-exit\n")
        else:
            while True:
                emit(1, (mode + "-stdout\n").encode())
                emit(2, (mode + "-stderr\n").encode())
                time.sleep(0.02)
    else:
        raise ValueError("unknown fixture mode: " + mode)
    return 0


if __name__ == "__main__":
    sys.exit(main())
