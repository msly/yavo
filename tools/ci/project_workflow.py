#!/usr/bin/env python3
"""Run the project regressions once with the current native Core stage2."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from selfhost_driver import ROOT, bootstrap_drivers, digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bootstrap-output', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error('project regressions require Python assertions')
    drivers, qualification = bootstrap_drivers(args.bootstrap_output, {})
    compiler = dict(drivers)['stage2']
    identity = digest(compiler)
    args.output.mkdir(parents=True, exist_ok=True)
    project = ROOT / 'examples/project-data'
    for script, name in [(ROOT / 'tools/ci/project_test_imports.py', 'imports'),
                         (project / 'composition/verify.py', 'composition')]:
        receipt = args.output / (name + '.json')
        subprocess.run([sys.executable, script, compiler, '--receipt', receipt], check=True)
        records = json.loads(receipt.read_text(encoding='utf-8'))
        if not records or any('skipped' in row for row in records):
            raise ValueError(f'{name}: incomplete project coverage')
    with (args.output / 'csv.jsonl').open('wb') as stream:
        subprocess.run([compiler, 'test', '--json'], cwd=project, stdout=stream,
                       check=True, timeout=180)
    cases = [json.loads(line) for line in (args.output / 'csv.jsonl').read_bytes().splitlines()]
    if not any(row.get('path') == 'table_test.yv' and row.get('status') == 'pass'
               and row.get('stage') == 'run' for row in cases):
        raise ValueError('CSV resource test did not run successfully')
    if digest(compiler) != identity:
        raise ValueError('stage2 changed during project checks')
    (args.output / 'producer.json').write_text(json.dumps({
        'stage2_sha256': identity, 'bootstrap_sha256': qualification['receipt_sha256'],
    }) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
