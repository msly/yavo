#!/usr/bin/env python3
"""Run the project regressions once with the current native Core stage2."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from selfhost_driver import ROOT, bootstrap_drivers, digest


def check_entries(compiler, project):
    entries = [('count', [], '2\n'), ('contains', ['name', 'oak, red'], 'found\n')]
    files = [name + '.yv' for name, _, _ in entries] + ['table_test.yv']
    files.extend(p.relative_to(project).as_posix() for p in sorted((project / 'lib').rglob('*.yv')))
    subprocess.run([compiler, 'fmt', '--check', *files], cwd=project, check=True, timeout=60)
    results = {}
    with tempfile.TemporaryDirectory(prefix='yavo-project-') as tmp:
        for name, args, expected in entries:
            source = name + '.yv'
            program = Path(tmp) / (name + ('.exe' if sys.platform == 'win32' else ''))
            subprocess.run([compiler, 'check', source], cwd=project, check=True, timeout=60)
            subprocess.run([compiler, 'build', source, '-o', program], cwd=project, check=True, timeout=180)
            run = subprocess.run([program, 'fixtures/valid.csv', *args], cwd=project,
                                 capture_output=True, text=True, check=True, timeout=30)
            if run.stdout != expected or run.stderr:
                raise ValueError(f'{source}: unexpected output: {run.stdout!r}, {run.stderr!r}')
            results[source] = run.stdout.strip()
    return results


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
    manifest = subprocess.run([compiler, 'run', 'project_manifest_test.yv'], cwd=ROOT / 'selfhost',
                              capture_output=True, text=True, check=True, timeout=180)
    if manifest.stdout != 'project-manifest: ok\n' or manifest.stderr:
        raise ValueError(f'manifest checks: {manifest.stdout!r}, {manifest.stderr!r}')
    entries = check_entries(compiler, project)
    negative = 'reject_live_row.yv'
    rejected = subprocess.run([compiler, 'check', negative, '--json'], cwd=project,
                              capture_output=True, timeout=60)
    (args.output / 'live-row.json').write_bytes(rejected.stdout)
    errors = json.loads(rejected.stdout)['diagnostics']
    if (rejected.returncode != 1 or len(errors) != 1 or errors[0]['code'] != 'E0102'
            or errors[0]['file'] != negative or errors[0]['line'] != 8):
        raise ValueError('expected live row borrow rejection at the second csv.next')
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
        'entries': entries,
        'manifest': manifest.stdout.strip(),
    }) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
