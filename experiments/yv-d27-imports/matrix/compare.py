#!/usr/bin/env python3
"""Compare D26 and D27 matrix receipts; only the ten ambiguity messages change."""
from pathlib import Path
import argparse
import json
from check import cases


def main():
    if not __debug__:
        raise RuntimeError('run the oracle without Python -O')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    opts = parser.parse_args()
    baseline = json.loads(opts.before.read_text())
    candidate = json.loads(opts.after.read_text())
    assert not baseline['require_hints'] and candidate['require_hints']
    assert baseline['total'] == candidate['total'] == 50
    assert baseline['counts'] == candidate['counts']
    result = {'json_identical': 0, 'hints_only': 0, 'c_identical': 0}
    for spec, a, b in zip(cases(), baseline['cases'], candidate['cases'], strict=True):
        name, _, code, _, aliases = spec
        assert name == a['name'] == b['name']
        if aliases:
            tail = '; candidates: ' + ', '.join(repr(alias) for alias in aliases)
            assert a['json_sha256'] != b['json_sha256']
            a.pop('json_sha256')
            b.pop('json_sha256')
            a['diagnostic']['message'] += tail
            a['check_stderr'] = a['check_stderr'].removesuffix('\n') + tail + '\n'
            result['hints_only'] += 1
        else:
            result['json_identical'] += 1
        assert a == b, name
        if not code:
            assert a['generated_c_sha256'] == b['generated_c_sha256']
            result['c_identical'] += 1
    assert result == {'json_identical': 40, 'hints_only': 10, 'c_identical': 15}
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
