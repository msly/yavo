"""Linux kernel-side bounds for the three limited readers, independent of timings and RSS."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
MODES = ("stdin", "text", "bytes")
TOO_LARGE = b"too-large\n"


def cap_address_space():
    # Restrict only the Release probe. The compiler and ASan need larger mappings.
    import resource
    cap = 64 << 20
    resource.setrlimit(resource.RLIMIT_AS, (cap, cap))


def probe(binary, mode, limit, path, stdin, want):
    command = [binary, mode, str(limit), path]
    result = subprocess.run(command, stdin=stdin, capture_output=True,
                            preexec_fn=cap_address_space, timeout=20)
    actual = result.returncode, result.stdout, result.stderr
    if actual != (0, want, b""):
        raise AssertionError((command, want, actual))


def live_stream(binary, mode, fifo, limit, tail):
    # Keep a writer open through process exit, so EOF cannot release a mistaken
    # read-to-end. Keep a reader too, to inspect what actually left the kernel.
    if mode == "stdin":
        reader, writer = os.pipe()
    else:
        reader = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
        writer = os.open(fifo, os.O_WRONLY)
    try:
        payload = b"x" * (limit + 1) + tail
        if os.write(writer, payload) != len(payload):
            raise RuntimeError("short fixture write")
        probe(binary, mode, limit, fifo, reader if mode == "stdin" else subprocess.DEVNULL, TOO_LARGE)
        os.set_blocking(reader, False)
        try:
            remaining = os.read(reader, len(payload))
        except BlockingIOError:
            remaining = b""
        if remaining != tail:
            raise AssertionError((mode, limit, tail, remaining))
    finally:
        os.close(writer)
        os.close(reader)


def verify(binary, work):
    fifo = work / "source.fifo"
    os.mkfifo(fifo)
    tiny, huge = work / "tiny", work / "sparse"
    tiny.write_bytes(b"abc")
    with huge.open("wb") as f:
        f.truncate(256 << 20)
    for mode in MODES:
        for limit in (0, 17):
            live_stream(binary, mode, fifo, limit, b"")
            live_stream(binary, mode, fifo, limit, b"untouched")
        print(mode, "open writer: TooLarge at 1/18 bytes, queued tail preserved")
        for path, limit, want in ((huge, 17, TOO_LARGE), (tiny, 256 << 20, b"3\n"),
                                  (tiny, (1 << 63) - 1, b"3\n")):
            with path.open("rb") as source:
                probe(binary, mode, limit, path, source if mode == "stdin" else subprocess.DEVNULL, want)
        print(mode, "64 MiB RLIMIT_AS: 256 MiB sparse source rejected, 3 bytes at 256 MiB and INT64_MAX accepted")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    args = parser.parse_args()
    if not sys.platform.startswith("linux"):
        print("skipped: Linux FIFO and RLIMIT_AS checks")
        return
    with tempfile.TemporaryDirectory(prefix="yavo-read-bounds-") as temp:
        work = Path(temp).resolve()
        binary = work / "probe"
        subprocess.run([args.compiler.resolve(), "build", HERE / "resource_probe.yv",
                        "-o", binary, "--release"], cwd=work, check=True, timeout=300)
        verify(binary, work)


if __name__ == "__main__":
    main()
