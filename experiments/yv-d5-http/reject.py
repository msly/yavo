"""Compile-only checks: no endpoints are opened or contacted."""
from pathlib import Path
import subprocess
import sys
import tempfile


def main(compiler):
    cases = {
        'http.listen(80)': 'E0012',
        'http.get("localhost", "/", 100)': 'E0001',
        'http.get(42, "/")': 'E0012',
        'http.accept(true, 100)': 'E0001',
        'http.respond(42, "200", "{}", 100)': 'E0001',
        'http.respond(42, 200, false, 100)': 'E0001',
    }
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / 'bad.yv'
        for call, expected in cases.items():
            source.write_text(
                f'use std/http\nfn main() {{ let _ = {call} }}\n',
                encoding='utf-8',
            )
            result = subprocess.run([compiler, 'check', source], capture_output=True,
                                    timeout=15, text=True)
            if result.returncode != 1 or expected not in result.stderr:
                raise AssertionError((call, result.returncode, result.stderr[:500]))
    print(f'http: {len(cases)} compile rejections passed')


if __name__ == '__main__':
    main(sys.argv[1])
