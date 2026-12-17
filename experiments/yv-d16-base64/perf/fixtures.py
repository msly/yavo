"""D16 test oracle, independent of Yavo. Outputs only a deterministic manifest."""
import base64
import hashlib
import json
from pathlib import Path

MiB = 1 << 20
SIZES = (1, 8, 64)
MODES = {"standard": (), "standard_raw": ("--no-padding",),
         "url": ("--url-safe",), "url_raw": ("--url-safe", "--no-padding")}
GOLDEN = Path(__file__).with_name("golden.json")


def require(ok, note):
    if not ok:
        raise RuntimeError(note)


def source(mib):
    """Always includes NUL and every byte; nonfinal blocks end on 3-byte groups."""
    quantum = 3 * 65536
    for offset in range(0, mib * MiB, quantum):
        size = min(quantum, mib * MiB - offset)
        prefix = bytes(range(256)) if offset == 0 else b""
        seed = b"Yavo D16 RFC4648\x00" + offset.to_bytes(8, "little")
        yield prefix + hashlib.shake_256(seed).digest(size - len(prefix))


def data(mib, mode):
    for chunk in source(mib):
        if mode == "binary":
            yield chunk
            continue
        flags = MODES[mode]
        encoded = (base64.urlsafe_b64encode(chunk) if "--url-safe" in flags
                   else base64.standard_b64encode(chunk))
        yield encoded.rstrip(b"=") if "--no-padding" in flags else encoded


def oracle(mib):
    result = {}
    for mode in ("binary", *MODES):
        digest = hashlib.sha256()
        size = 0
        for part in data(mib, mode):
            digest.update(part)
            size += len(part)
        length = mib * MiB
        expect = length if mode == "binary" else (length + 2) // 3 * 4
        if mode.endswith("_raw"):
            expect -= -length % 3
        require(size == expect, "oracle length drift")
        result[mode] = dict(bytes=size, sha256=digest.hexdigest())
    return result


if __name__ == "__main__":
    print(json.dumps({str(mib): oracle(mib) for mib in SIZES}, indent=2))
