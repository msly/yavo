"""Test-only independent CSV -> NDJSON truth. Never calls or reads the converter."""
from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile


MiB = 1 << 20
GOLDEN = Path(__file__).with_name("golden.json")
CASES = ("1MiB", "8MiB", "64MiB", "at-limit", "late-quote", "over-limit", "write-full")


def require(value, note):
    if not value:
        raise AssertionError(note)


def space(path):
    require(shutil.disk_usage(path).free >= 3_000_000_000 + 192 * MiB, "3 GB reserve at risk")


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 17), b""):
            h.update(block)
    return h.hexdigest()


def generate(scale):
    """The first CRLF straddling 65536 B is repeated every full chunk."""
    header = b"id,level,msg,value,extra\r\n"
    yield header
    line = io.StringIO(newline="")
    writer = csv.writer(line, lineterminator="\r\n")
    rows = scale * MiB // 512
    for i in range(rows):
        line.seek(0)
        line.truncate()
        message = ('雪人☃,看"引号"\r\n第二行', 'simple', '🌱\tα\\β,\nend', '', '一"二"三', 'é')[i % 6]
        writer.writerow([f"{i:06}", ("INFO", "WARN", "DEBUG")[i % 3], message,
                         "" if i % 4 == 0 else str(i * 17), "prefix-"])
        first = line.getvalue().encode()[:-2]
        end = b"" if i == rows - 1 else b"\r\n"
        size = 512 + ((1 - len(header)) if not i else (-1 if i == rows - 1 else 0))
        yield first + bytes([97 + i % 26]) * (size - len(first) - len(end)) + end


def oracle(path):
    # The input is parsed *independently* of its generator. Keep only one row.
    csv.field_size_limit(MiB + 1)
    h = hashlib.sha256()
    count = size = 0
    with path.open("r", newline="", encoding="utf-8") as stream:
        reader = csv.reader(stream, strict=True)
        keys = next(reader)
        require(all(keys) and len(set(keys)) == len(keys), "invalid fixture header")
        try:
            for row in reader:
                require(len(row) == len(keys), "invalid fixture width")
                item = json.dumps(dict(zip(keys, row)), ensure_ascii=False, separators=(",", ":"))
                data = (item + "\n").encode()
                size += len(data)
                count += 1
                h.update(data)
        except csv.Error as error:
            require(str(error) == "unexpected end of data", str(error))
            return count, size, h.hexdigest(), True
    return count, size, h.hexdigest(), False


def freeze(name, path):
    space(path.parent)
    got = {"exit": 0, "stderr": ""}
    with path.open("xb") as f:
        if name.endswith("MiB") or name in ("late-quote", "write-full"):
            scale = int(name[:-3]) if name.endswith("MiB") else 1
            for row in generate(scale):
                f.write(row)
            require(f.tell() == scale * MiB, "scale drift")
            if name == "late-quote":
                f.write(b'\r\nodd,"broken')
                got.update(exit=3, stderr=f"error: byte {f.tell()} unclosed-quote\n")
        else:
            f.write(b"id,msg\n7,ok\n")
            start = f.tell()
            if name == "at-limit":
                # Double quotes and interior CRLF count towards the raw byte cap.
                f.write(b'8,"a""\r\n' + b"x" * (MiB - 9) + b'"\r\n')
                require(f.tell() - start == MiB + 2, "limit drift")
            elif name == "over-limit":
                f.write(b"x" * (MiB + 1) + b"\n9,no\n")
                got.update(exit=3, stderr=f"error: byte {start + MiB} record-too-large\n")
            else:
                raise ValueError(name)
    path.chmod(0o400)
    got.update(bytes=path.stat().st_size, input_sha256=sha(path))
    if name == "write-full":
        got.update(exit=1, stderr="error: write\n", stdout_bytes=0,
                   stdout_sha256=hashlib.sha256().hexdigest(), valid_prefix_rows=0)
    elif name == "over-limit":
        # The cap is not a CSV dialect feature. Only the complete previous row survives.
        prior = json.dumps(dict(id="7", msg="ok"), separators=(",", ":")).encode() + b"\n"
        got.update(valid_prefix_rows=1, stdout_sha256=hashlib.sha256(prior).hexdigest(), stdout_bytes=len(prior))
    else:
        rows, size, digest, failed = oracle(path)
        require(failed == (name == "late-quote"), "unexpected syntax result")
        require(rows == (2 if name == "at-limit" else scale * MiB // 512), "row count differs")
        got.update(valid_prefix_rows=rows, stdout_sha256=digest, stdout_bytes=size)
        if name.endswith("MiB"):
            with path.open("rb") as stream:
                for cut in range(65536, got["bytes"], 65536):
                    stream.seek(cut - 1)
                    require(stream.read(2) == b"\r\n", "boundary drift")
    return got


def manifest():
    result = {}
    for case in CASES:
        with tempfile.TemporaryDirectory(prefix="yv-d13-truth-") as tmp:
            result[case] = freeze(case, Path(tmp) / "input.csv")
    return result


if __name__ == "__main__":
    print(json.dumps(manifest(), indent=2))
