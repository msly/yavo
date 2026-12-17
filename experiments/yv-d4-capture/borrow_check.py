"""The process bridge must not gain shared or aliased output places."""
import pathlib
import subprocess
import sys
import tempfile

compiler = str(pathlib.Path(sys.argv[1]).resolve())
base = pathlib.Path(__file__).with_name("probe.yv").read_text()
marker = "&output, &errors, &outTruncated, &errTruncated"
cases = (
    (base.replace(marker, "output, &errors, &outTruncated, &errTruncated"), b"E0001"),
    (base.replace(marker, "&output, &output, &outTruncated, &errTruncated"), b"E0102"),
    (base.replace(marker, "&output, &errors, &outTruncated, &outTruncated"), b"E0102"),
    (base.replace(marker, "&output, &errors, &output, &errTruncated"), b"E0001"),
    (base.replace("var errors:", "let errors:"), b"E0014"),
    (base.replace(marker, "&output, &errors, &outTruncated"), b"E0012"),
)
with tempfile.TemporaryDirectory(prefix="yv-d4-capture-") as d:
    root = pathlib.Path(d)
    positive = subprocess.run([compiler, "check", str(pathlib.Path(__file__).with_name("probe.yv"))],
                              capture_output=True, timeout=10)
    assert positive.returncode == 0, positive.stderr
    for index, (code, expected) in enumerate(cases):
        path = root / f"bad-{index}.yv"
        path.write_text(code)
        result = subprocess.run([compiler, "check", str(path)], capture_output=True, timeout=10)
        assert result.returncode != 0 and expected in result.stderr, (index, expected, result)
print(f"process capture type and ownership checks: {len(cases)}/{len(cases)} rejected")
