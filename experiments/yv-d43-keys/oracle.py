#!/usr/bin/env python3
"""Independent D43 byte-level CLI checks and a bounded synthetic CSV benchmark."""
import argparse
import collections
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import random
import statistics
import subprocess
import tempfile

MIB = 1024 ** 2
COLUMNS = ("a", "b")
csv.field_size_limit(2 * MIB)


def encode(rows):
    f = io.StringIO(newline="")
    csv.writer(f, lineterminator="\r\n").writerows(rows)
    return f.getvalue().encode("utf-8")


def decode(data):
    return list(csv.reader(io.StringIO(data.decode("utf-8"), newline=""), strict=True))


def truth(rows, columns=COLUMNS):
    indexes = [rows[0].index(c) for c in columns]
    counts = collections.Counter(tuple(row[i] for i in indexes) for row in rows[1:])
    return [list(columns) + ["count"]] + [[*k, str(v)] for k, v in counts.items()]


def guard(work, need=0):
    for path, extra in [(work, need), ("/tmp", 0)]:
        disk = os.statvfs(path)
        if disk.f_bavail * disk.f_frsize < 3_005_000_000 + extra or disk.f_favail < 150_128:
            raise RuntimeError(f"space guard at {path}: need {extra} bytes of growth")


def report(**data):
    print(json.dumps(data, ensure_ascii=True, sort_keys=True), flush=True)


def verify(binary, work):
    def test(name, args, data=None, expected=None, rc=0, files=True, error=None):
        modes = ("pipe", "file") if data is not None and files else ("pipe",)
        for mode in modes:
            command = [binary, *args]
            input_data = None
            if data is not None:
                if mode == "file":
                    work.write_bytes(data)
                    command.append(str(work))
                else:
                    input_data = data
                    command.append("-")
            p = subprocess.run(command, input=input_data, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, check=False, timeout=30)
            report(test=name, mode=mode, rc=p.returncode, stdout_sha256=sha(p.stdout),
                   stdout_bytes=len(p.stdout), stderr=p.stderr.decode("utf-8", "replace"))
            assert p.returncode == rc, (name, mode, p.returncode, p.stderr)
            if expected is None:
                assert not p.stdout, (name, mode, p.stdout[:300])
            else:
                actual = decode(p.stdout)
                assert actual == expected, (name, mode, actual[:30], expected[:30])
                assert not p.stderr, (name, mode, p.stderr)
            if error is not None:
                assert error in p.stderr, (name, mode, p.stderr)

    cases = {
        "header-only": [["a", "b"]],
        "order-and-count": [["a", "b"], ["t", "n"], ["a", "b"], ["t", "n"]],
        "concatenation-collisions": [["a", "b"], ["ab", "c"], ["a", "bc"],
            ["a|", "b"], ["a", "|b"], ["", "x"], ["x", ""], ["", ""],
            ["a\tb", "c"], ["a", "b\tc"], ["ab", "c"]],
        "escaped-and-multiline": [["b", "other", "a"], ['白"色', "x", "蓝,绿"],
            ["first\r\nsecond", "y", "🦎"], ["first\nsecond", "z", "🦎"],
            ["first\rsecond", "z", "🦎"], ['白"色', "w", "蓝,绿"],
            ["é", "h", "猫"], ["e\u0301", "h", "猫"]],
        "nul-where-supported": [["a", "b"], ["a\0b", "x"], ["a", "b\0x"], ["a\0b", "x"]],
        "high-cardinality": [["a", "b"]] + [[f"p{i}", f"q{i % 7}"] for i in range(4096)]
            + [[f"p{i}", f"q{i % 7}"] for i in range(0, 4096, 3)],
    }
    for name, rows in cases.items():
        test(name, list(COLUMNS), encode(rows), truth(rows))
    test("final-record-without-eol", list(COLUMNS), b"a,b\r\nx,y", [["a", "b", "count"], ["x", "y", "1"]])
    test("quoted-field-crosses-64KiB", list(COLUMNS), encode([["a", "b", "pad"],
         ["猫\r\n犬", "a,b", "s" * 131069], ["猫\r\n犬", "a,b", "t"]]),
         [["a", "b", "count"], ["猫\r\n犬", "a,b", "2"]])
    # A frozen seed and standard CSV codec serve as independent truth.
    r = random.Random(4648)
    pool = ["", "plain", "a:b", "a,b", 'a"b', "x\r\ny", "β", "🦎", " x ", "x\ny"]
    rows = [["a", "extra", "b"]] + [[r.choice(pool) for _ in range(3)] for _ in range(1000)]
    test("random-1000", list(COLUMNS), encode(rows), truth(rows))
    error_positions = {
        "missing-header": (0, "missing-header"),
        "unclosed-quote-after-good-row": (len(b'a,b\nok,row\n"x,y\n'), "unclosed-quote"),
        "illegal-quote": (6, "quote"),
        "extra-field": (15, "width"),
        "short-field": (12, "width"),
        "invalid-utf8": (4, "utf8"),
        "oversize-record": (4 + MIB, "record-too-large"),
    }
    for name, data in {
        "missing-header": b"",
        "missing-column": b"a,c\r\ny,z\r\n",
        "duplicate-selected-column": b"a,b,a\n3,4,5\n",
        "duplicate-unselected-column": b"a,b,c,c\nx,y,z,w\n",
        "empty-unselected-column-name": b"a,b,\nx,y,z\n",
        "unclosed-quote-after-good-row": b'a,b\nok,row\n"x,y\n',
        "illegal-quote": b'a,b\nwo"rd,x\n',
        "extra-field": b"a,b\nok,row\na,b,c\n",
        "short-field": b"a,b\nok,row\na\n",
        "invalid-utf8": b"a,b\n\xff,b\n",
        "oversize-record": b"a,b\n" + b"x" * MIB + b",y\n",
    }.items():
        position = error_positions.get(name)
        diagnostic = None if position is None else f"error: byte {position[0]} {position[1]}\n".encode()
        test(name, list(COLUMNS), data, rc=3, error=diagnostic)
    groups = [["a", "b"]] + [[str(i), ""] for i in range(65536)]
    test("exact-group-limit", list(COLUMNS), encode(groups), truth(groups), files=False)
    groups.append(["65536", ""])
    test("more-than-group-limit", list(COLUMNS), encode(groups), rc=3, files=False)
    groups = [["a", "b"]] + [["x" * ((MIB // 2) - 2) + f"{i:02}", ""] for i in range(32)]
    # 32 * 524,288 decoded bytes is exactly 16 MiB and record cap is untouched.
    test("exact-key-byte-limit", list(COLUMNS), encode(groups), truth(groups), files=False)
    groups.append(["z", ""])
    test("more-than-key-byte-limit", list(COLUMNS), encode(groups), rc=3, files=False)
    test("duplicate-args", ["a", "a", "-"], rc=2)
    test("empty-arg", ["a", "", "-"], rc=2)
    test("missing-input", [*COLUMNS, str(work) + ".missing"], rc=1)
    test("directory-input", [*COLUMNS, str(work.parent)], rc=1, error=b"error: read byte 0\n")
    rd, wr = os.pipe()
    os.close(rd)  # Have no reader before starting the CLI: no scheduler race.
    try:
        p = subprocess.run([binary, *COLUMNS, "-"], input=b"a,b\nx,y\n",
                           stdout=wr, stderr=subprocess.PIPE, timeout=10)
    finally:
        os.close(wr)
    report(test="closed-stdout-pipe", rc=p.returncode, stderr=p.stderr.decode("utf-8", "replace"))
    assert (p.returncode, p.stderr) == (1, b"error: write\n")
    test("bad-usage", ["a"], rc=2)
    if Path("/dev/full").exists():
        with open("/dev/full", "wb", buffering=0) as sink:
            p = subprocess.run([binary, *COLUMNS, "-"], input=b"a,b\nx,y\n",
                               stdout=sink, stderr=subprocess.PIPE, timeout=10)
        report(test="stdout-dev-full", rc=p.returncode,
               stderr=p.stderr.decode("utf-8", "replace"))
        assert p.returncode == 1, p


def sha(data):
    return hashlib.sha256(data).hexdigest()


def dataset(work, mib, groups):
    # Each CSV row is ~256 bytes, data generated into one
    # on-disk source and counted independently while writing it.
    target = mib * MIB
    keys = [(f"id-{i}:猫", f'area,"{i % 23}"') for i in range(groups)]
    ring = [encode([[a, "p" * 229, b]]) for a, b in keys]
    header = encode([["a", "padding", "b"]])
    need = target - len(header)
    total_cycles, remainder = divmod(need, sum(map(len, ring)))
    counts = [total_cycles] * len(ring)
    source_hash = hashlib.sha256()
    with work.open("wb") as f:
        def put(blob):
            source_hash.update(blob)
            f.write(blob)
        put(header)
        block = b"".join(ring)
        for _ in range(total_cycles):
            put(block)
        for i, row in enumerate(ring):
            if len(row) > remainder:
                break
            put(row)
            counts[i] += 1
            remainder -= len(row)
    assert abs(work.stat().st_size - target) < 300
    result = [["a", "b", "count"]] + [[*key, str(count)] for key, count in zip(keys, counts) if count]
    return source_hash.hexdigest(), result, sum(counts)


def benchmark(binary, work, rounds, sizes, meter, groups):
    for size in sizes:
        guard(work.parent, size * MIB)
        source_hash, expected, rows = dataset(work, size, groups)
        values = collections.defaultdict(list)
        for iteration in range(rounds):
            for mode in (("file", "pipe") if iteration % 2 == 0 else ("pipe", "file")):
                guard(work.parent)
                command = [meter, binary, *COLUMNS,
                           str(work) if mode == "file" else "-"]
                producer = None
                if mode == "pipe":
                    producer = subprocess.Popen(["cat", "--", str(work)], stdout=subprocess.PIPE)
                    stdin = producer.stdout
                else:
                    stdin = subprocess.DEVNULL
                try:
                    p = subprocess.run(command, stdin=stdin, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, timeout=120)
                finally:
                    if producer is not None:
                        producer.stdout.close()
                        producer.wait(timeout=10)
                stdout_hash = sha(p.stdout)
                samples = p.stderr.decode("utf-8").splitlines()
                assert len(samples) == 1 and samples[0].startswith("D43,"), p.stderr
                wall, rss, user, system = map(float, samples[0].split(",")[1:])
                report(mib=size, groups=groups, mode=mode, round=iteration + 1, wall_ms=wall,
                       peak_rss_kib=int(rss), user_s=user, system_s=system, rows=rows,
                       input_bytes=work.stat().st_size, input_sha256=source_hash,
                       stdout_sha256=stdout_hash, exit_code=p.returncode)
                assert p.returncode == 0 and (producer is None or producer.returncode == 0)
                assert decode(p.stdout) == expected
                values[mode].append((wall, rss, stdout_hash))
        for mode, samples in values.items():
            walls = [s[0] for s in samples]
            mid = statistics.median(walls)
            assert len({s[2] for s in samples}) == 1
            report(summary=True, mib=size, groups=groups, mode=mode, rounds=len(samples),
                   median_ms=mid, mad_ms=statistics.median(abs(w-mid) for w in walls),
                   min_ms=min(walls), max_ms=max(walls),
                   max_rss_kib=int(max(s[1] for s in samples)),
                   mib_per_s=work.stat().st_size / MIB / (mid / 1000))


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("binary", type=Path)
    cli.add_argument("mode", choices=("check", "bench"))
    cli.add_argument("--work", type=Path, required=True, help="existing directory on verified work filesystem")
    cli.add_argument("--meter", type=Path, help="compiled rss.c (required for bench)")
    cli.add_argument("--rounds", type=int, default=5)
    cli.add_argument("--groups", type=int, default=128)
    cli.add_argument("--sizes", nargs="+", type=int, default=[1, 8, 64])
    arg = cli.parse_args()
    assert 1 <= arg.groups <= 65536
    assert arg.rounds > 0 and all(0 < x <= 64 for x in arg.sizes)
    binary = str(arg.binary.resolve(strict=True))
    guard(arg.work)
    with tempfile.TemporaryDirectory(prefix="d43-oracle-", dir=arg.work) as tmp:
        input_file = Path(tmp) / "input.csv"
        if arg.mode == "check":
            verify(binary, input_file)
        else:
            assert arg.meter, "--meter is required for benchmark"
            benchmark(binary, input_file, arg.rounds, arg.sizes, str(arg.meter.resolve(strict=True)), arg.groups)
    guard(arg.work)


if __name__ == "__main__":
    main()
