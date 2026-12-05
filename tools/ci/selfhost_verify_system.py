#!/usr/bin/env python3
"""Exercise the files and executable-identity interfaces with native Yavo compilers."""
import argparse
from pathlib import Path
import subprocess
import tempfile

SOURCE = Path(__file__).resolve().parents[2] / "selfhost/tests/verify88_system/main.yv"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compilers", nargs="+", type=Path)
    options = parser.parse_args()
    for compiler in options.compilers:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            app = root / ("fixture" + compiler.suffix)
            subprocess.run([compiler.resolve(), "build", SOURCE, "-o", app, "--release"],
                           check=True, cwd=root, timeout=300)
            binary = bytes(range(256)) * 301
            (root / "input.bin").write_bytes(binary)
            (root / "empty.bin").write_bytes(b"truncate")
            subprocess.run([app, app], check=True, cwd=root, timeout=30)
            if (root / "目录/report").read_bytes() != binary or (root / "empty.bin").read_bytes():
                raise SystemExit("file bytes differ after replacement or truncation")
            if (root / "absent").exists() or (root / "目录/other").exists():
                raise SystemExit("invalid or nonrecursive operation created a path")
            print(f"{compiler}: filesystem and executable identity passed")


if __name__ == "__main__":
    main()
