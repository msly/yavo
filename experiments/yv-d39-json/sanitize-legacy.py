"""Reuse D2's exact cases and ASan/UBSan flags without unsupported LSan."""
import pathlib
import sys

orig = pathlib.Path("experiments/yv-d2-json/check.py").resolve()
source = orig.read_bytes()
needle = b'ASAN_OPTIONS="detect_leaks=1:halt_on_error=1"'
if source.count(needle) != 1:
    raise RuntimeError("unexpected original ASan settings")
source = source.replace(needle, b'ASAN_OPTIONS="detect_leaks=0:halt_on_error=1"')
sys.argv[0] = str(orig)
exec(compile(source, str(orig), "exec"), {"__name__": "__main__", "__file__": str(orig)})
