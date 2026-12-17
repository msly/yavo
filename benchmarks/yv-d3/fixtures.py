"""Independent byte oracle. No search executable or Yavo runtime is consulted."""
from hashlib import sha256
import io
import json
import os

MIB = 1024**2
LIMIT = 8 * MIB
NEEDLE = "雨.*[9]"
USAGE = b"usage: yv-search [--count] [--jobs N] [--] PATTERN PATH\n"
SHAPES = ("large.log", "tree")


def output(argv, stdout=b"", stderr=b"", code=0):
    return dict(args=list(argv), stdout=sha256(stdout).hexdigest(), stdout_bytes=len(stdout),
                stderr=stderr.decode(), exit=code)


def oracle(files, needle):
    """files is in expected traversal order, deliberately independent of readdir."""
    rows, counts = bytearray(), bytearray()
    for path, data in files:
        hits = 0
        for number, line in enumerate(io.BytesIO(data), 1):
            if line.endswith(b"\r\n"):
                line = line[:-2]
            elif line.endswith(b"\n"):
                line = line[:-1]
            if len(line) > LIMIT or b"\0" in line:
                raise ValueError(path)
            if needle in line.decode("utf-8", "strict"):
                hits += 1
                rows.extend(f"{path}:{number}:".encode() + line + b"\n")
        counts.extend(f"{path}:{hits}\n".encode())
    return bytes(rows), bytes(counts)


def block(i):
    # Both shapes search the exact same 32 MiB byte stream, re-chunked at
    # record boundaries. Exactly one EOF without newline (last record).
    lines = []
    for n in range(i * 32, (i + 1) * 32):
        eol = b"" if n == 131071 else b"\r\n" if n % 3 == 0 else b"\n"
        msg = NEEDLE if n % 73 == 0 else ("雨xxx9" if n % 4 == 0 else "normal")
        prefix = f"{n:08d} service={n % 23} status={msg} ".encode()
        lines.append(prefix.ljust(256 - len(eol), b"x") + eol)
    return b"".join(lines)


def many():
    for i in range(4096):
        yield f"tree/{i // 32:03d}/{i % 32:02d}.log", block(i)


def shape(name):
    if name == "large.log":
        yield name, b"".join(data for _, data in many())
    elif name == "tree":
        yield from many()
    else:
        raise ValueError(name)


def save(folder, path, data):
    if folder is not None:
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as f:
            f.write(data)


def describe(name, folder=None):
    stream, tree = sha256(), sha256()
    stats = {"files": 0, "bytes": 0}

    def inputs():
        for path, data in shape(name):
            save(folder, path, data)
            stats["files"] += 1
            stats["bytes"] += len(data)
            stream.update(data)
            tree.update(f"{path}\0{len(data)}\0{sha256(data).hexdigest()}\n".encode())
            yield path, data

    rows, counts = oracle(inputs(), NEEDLE)
    return dict(**stats, bytes_sha256=stream.hexdigest(), tree_sha256=tree.hexdigest(),
                matches=rows.count(b"\n"), rows=output([NEEDLE, name], rows),
                count=output(["--count", NEEDLE, name], counts))


def checks(folder=None):
    cases = {}

    def case(name, argv, out=b"", err=b"", code=0, *, sink="pipe", jobs=(1, 4)):
        cases[name] = dict(**output(argv, out, err, code), sink=sink, jobs=list(jobs))

    def both(name, path, needle, files):
        rows, counts = oracle(files, needle)
        code = 0 if rows else 1
        case(name, [needle, path], rows, code=code)
        case(name + "-count", ["--count", needle, path], counts, code=code)

    for flag in ("-h", "--help"):
        case(flag, [flag], USAGE, jobs=())
    for i, argv in enumerate([[], ["x"], ["x", "y", "z"], ["", "x"], ["x", ""],
                              ["--unknown", "x", "y"], ["-c", "--count", "x", "y"],
                              ["-j", "2", "--jobs", "3", "x", "y"],
                              *(["-j", n, "x", "y"] for n in ("0", "17", "+1", "1.0", "x", "9"*32))]):
        case(f"usage-{i}", argv, err=USAGE, code=2, jobs=())

    # a/z is visited before a.txt (DFS, not a global sort), uppercase before
    # lowercase, byte-exact match, repeated hits count just once per line.
    ordered = [("scan/.hidden", b"hit\n"), ("scan/A", b"\nHit\nhit hit\n"),
               ("scan/a/z", "é:hit\r\nhi\nt\n".encode()), ("scan/a.txt", b"-o hit\r"),
               ("scan/b", b""), ("scan/bb", b"none\n"),
               ("scan/目录/δ", "e\u0301\né\n🌈 hit".encode())]
    for path, data in reversed(ordered):
        save(folder, path, data)
    if folder is not None:
        (folder / "empty").mkdir()
        (folder / "link").symlink_to("scan")
        (folder / "scan/cycle").symlink_to(".")
        (folder / "scan/link").symlink_to("A")
        (folder / "scan/broken").symlink_to("missing")
        os.mkfifo(folder / "scan/fifo")
    both("dfs", "scan", "hit", ordered)
    both("slash", "scan/", "hit", ordered)
    both("unicode", "scan", "é", ordered)
    both("miss", "scan", "h.t", ordered)
    both("link", "link", "hit", [])
    both("link-slash", "link/", "hit", [])
    both("empty", "empty", "hit", [])
    both("empty-file", "scan/b", "hit", [("scan/b", b"")])
    case("separator", ["--", "-o", "scan/a.txt"], b"scan/a.txt:1:-o hit\r\n")
    case("short", ["-c", "-j", "04", "hit", "scan"], oracle(ordered, "hit")[1], jobs=())
    case("default", ["hit", "scan"], oracle(ordered, "hit")[0], jobs=())

    save(folder, "line\nbreak", b"hit\n")
    case("newline-path", ["hit", "line\nbreak"], err=b"error: path contains newline\n", code=2)

    for name, data in [("split", b"x"*65535 + "🌈hit\n".encode()),
                       ("exact", b"x"*(LIMIT-3) + b"hit\r\nhit")]:
        save(folder, name, data)
        both(name, name, "hit", [(name, data)])

    errors = {"missing": "walk", "invalid": "utf8", "truncated": "utf8",
              "nul": "binary", "over": "line-too-long", "locked": "walk", "denied": "read"}
    for path, data in [("invalid", b"hit\xc0\x80"), ("truncated", b"\xf0\x9f"),
                       ("nul", b"hit\0x\n"), ("over", b"x"*LIMIT+b"\r"), ("denied", b"hit\n")]:
        save(folder, path, data)
    if folder is not None:
        (folder / "locked").mkdir()
        for name in ("locked", "denied"):
            (folder / name).chmod(0)
    for path, kind in errors.items():
        for flag in ([], ["-c"]):
            case(path + ("-count" if flag else ""), [*flag, "hit", path],
                 err=f"error: {kind}: {path}\n".encode(), code=2)

    # A slow head, many fast successors and an error in the middle create
    # backpressure on the coordinator. Output exceeds a typical pipe by >30x.
    valid = [("stress/000", b"x"*MIB+b"\n")]
    valid += [(f"stress/{i:03d}", (b"hit" + b"a"*252 + b"\n")*128) for i in range(1, 66)]
    for path, data in reversed(valid):
        save(folder, path, data)
    save(folder, "stress/010a", b"hit\0")
    rows, counts = oracle(valid, "hit")
    err = b"error: binary: stress/010a\n"
    case("slow-consumer", ["hit", "stress"], rows, err, 2, sink="delay", jobs=(1, 2, 4, 16))
    case("continue-count", ["-c", "hit", "stress"], counts, err, 2, jobs=(1, 2, 4, 16))
    for sink in ("epipe", "full"):
        case(sink, ["hit", "scan"], err=b"error: write\n", code=2, sink=sink)
    # A write failure after part of a match was read must also release
    # workers blocked on full result queues. Check the visible prefix.
    dense = [(p.replace("stress/", "dense/"), data) for p, data in valid]
    for path, data in dense:
        save(folder, path, data)
    expected = oracle(dense, "hit")[0]
    case("partial", ["hit", "dense"], expected[:4096], b"error: write\n", 2,
         sink="partial", jobs=(1, 4, 16))
    return cases


def manifest(folder=None):
    workloads = {name: describe(name, folder) for name in SHAPES}
    if len({w["bytes_sha256"] for w in workloads.values()}) != 1:
        raise ValueError("unequal byte streams")
    return dict(workloads=workloads, checks=checks(folder))


if __name__ == "__main__":
    print(json.dumps(manifest(), sort_keys=True, indent=2))
