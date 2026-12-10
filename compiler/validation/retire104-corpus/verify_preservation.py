"""Verify a bounded declaration extension; never synthesize a replacement golden."""
from pathlib import Path
import hashlib, json, re, sys
ROOT = Path.cwd().resolve()
sys.path.insert(0, str(ROOT / 'tools/ci'))
import csv_support as support
OUT = Path(sys.argv[1]).resolve()
POSITION = json.loads((OUT / 'position-derivation.json').read_bytes())
RAW = json.loads((OUT / 'report.json').read_bytes())
old_header = ROOT / 'build/full103-sourcefree/compiler/runtime/yavo_rt.h'
new_header = ROOT / 'compiler/runtime/yavo_rt.h'
headers = {'old': old_header.read_bytes(), 'new': new_header.read_bytes()}
runtime = {}
for name in ('yv_str', 'yv_string', 'yv_vec', 'yv_map'):
    pattern = rb'typedef struct \{[^{}]*\} ' + name.encode() + rb';'
    old = re.search(pattern, headers['old'])
    new = re.search(pattern, headers['new'])
    assert old and new and old[0] == new[0], name
    runtime[name] = {'declaration': old[0].decode(), 'sha256': support.sha(old[0]),
                     'old_header_offset': old.start(), 'new_header_offset': new.start()}
(OUT / 'old-runtime.h').write_bytes(headers['old'])
(OUT / 'new-runtime.h').write_bytes(headers['new'])
ALIASES = re.compile(rb'^typedef (?P<target>[A-Za-z_][A-Za-z_0-9]*) \*(?P<name>sh_ref_mut_[0-9]+);\n$')
BASE = {'int64_t': 'C99 stdint exact-width signed integer', 'bool': 'C99 stdbool boolean'}

def preserve(old, expected, actual):
    rows = []
    remaining = []
    offset = 0
    for line in actual.splitlines(keepends=True):
        match = ALIASES.fullmatch(line)
        if match and not re.search(rb'\b' + match['name'] + rb'\b', old):
            name, target = match['name'].decode(), match['target'].decode()
            assert len(re.findall(rb'\b' + match['name'] + rb'\b', actual)) == 1, 'added alias is used: ' + name
            assert offset < actual.index(b'static '), 'alias is not a global declaration'
            if target in BASE:
                basis = BASE[target]
            elif target in runtime:
                basis = 'byte-identical declaration in old and new runtime headers'
            else:
                declaration = b'typedef struct ' + match['target'] + b' ' + match['target'] + b';'
                assert declaration in old, 'target type not declared in old C: ' + target
                basis = declaration.decode()
            rows.append({'declaration': line.decode().rstrip('\n'), 'identifier': name,
                         'target_type': target, 'type_basis': basis, 'new_C_offset': offset,
                         'identifier_occurrences_in_full_new_C': 1})
        else:
            remaining.append(line)
        offset += len(line)
    stripped = b''.join(remaining)
    assert stripped == expected, 'non-declaration change remains after independently derived Arena positions'
    return rows, stripped

rows = []
for position in POSITION['results']:
    place = OUT / f"{position['index']:04d}"
    old, actual = (place/'old.c').read_bytes(), (place/'new.c').read_bytes()
    expected = (place/'expected-from-old.c').read_bytes()
    assert support.sha(old) == position['old_c']['sha256']
    assert support.sha(actual) == position['actual_new_c']['sha256']
    assert support.sha(expected) == position['expected_from_old']['sha256']
    assert support.sha((place/'source.yv').read_bytes()) == position['source_sha256']
    additions, stripped = preserve(old, expected, actual)
    if additions:
        assert re.search(rb'\bslot_[0-9]+\s*=.*\byv_vec_at\(', old), 'no old indexed place'
    rows.append({'index': position['index'], 'path': position['path'], 'raw_C_equal': actual == old,
                 'runtime_position_edits': position['runtime_position_edits'],
                 'new_unreferenced_aliases': additions, 'preserved_after_bounded_declaration_removal': True,
                 'old_C_sha256': support.sha(old), 'new_C_sha256': support.sha(actual),
                 'independently_derived_Arena_C_sha256': support.sha(expected)})

changes = []
expected_paths = {'compiler/tests/p0/errors_box.yv', 'history/v0.4/yavo-tests/check/T-A3f.yv',
                  'history/v0.5/yavo-tests/check/T-A3f.yv', 'yavo-tests/check/T-A3f.yv'}
assert set(RAW['check_stream_changes']) == expected_paths
for path in sorted(expected_paths):
    found = [p for p in OUT.glob('*/row.json') if json.loads(p.read_bytes())['path'] == path]
    assert len(found) == 1
    place = found[0].parent
    source = (place/'source.yv').read_text()
    lines = source.splitlines()
    if path.endswith('errors_box.yv'):
        annotation = re.search(r'^// expect-error: (E[0-9]+) ([0-9]+):([0-9]+)$', source, re.M)
        assert annotation and annotation[1] == 'E0102'
        line, column = int(annotation[2]), int(annotation[3])
        basis = annotation[0]
    else:
        matches = [(i+1, text) for i, text in enumerate(lines) if '//~ ERROR E0102' in text]
        assert len(matches) == 1
        line, statement = matches[0]
        argument = re.search(r',\s*(?P<borrow>&)n\)', statement)
        assert argument
        column = argument.start('borrow') + 1
        basis = statement
    assert re.search(r'link\(&n\.left, &n\)', lines[line-1])
    before = (place/'old-check/stderr.bin').read_text()
    after = (place/'new-check/stderr.bin').read_text()
    assert before == str(ROOT/path) + f':{line}:{column}: U0001: modifying this pattern binding is outside the subset\n'
    assert after == str(ROOT/path) + f':{line}:{column}: E0102: an earlier call argument has exclusive access to this value\n'
    assert not (place/'old-check/stdout.bin').read_bytes() and not (place/'new-check/stdout.bin').read_bytes()
    changes.append({'path': path, 'original_source_sha256': support.sha(source.encode()),
                    'original_source_annotation': basis, 'expected_code': 'E0102', 'expected_line': line,
                    'expected_column': column, 'old_code': 'U0001', 'current_code': 'E0102',
                    'mechanism': 'First argument reserves n.left; second inout n conflicts with that earlier exclusive argument.'})

# Controls use genuine saved C, preserving every unrelated byte.
sample = next(r for r in rows if r['new_unreferenced_aliases'])
place = OUT/f"{sample['index']:04d}"
old, expected, actual = [(place/name).read_bytes() for name in ('old.c','expected-from-old.c','new.c')]
alias = sample['new_unreferenced_aliases'][0]
tests = {
    'changed_program_body': actual + b'/* undeclared extra program change */\n',
    'used_new_alias': actual + (alias['identifier'] + ' forbidden;\n').encode(),
    'unknown_alias_target': actual.replace(alias['declaration'].encode(),
                                         ('typedef nonexistent_type *' + alias['identifier'] + ';').encode()),
}
controls = []
for name, data in tests.items():
    try: preserve(old, expected, data)
    except (AssertionError, ValueError) as error:
        controls.append({'id': name, 'rejected': True, 'reason': str(error)})
    else: raise AssertionError('control was accepted: ' + name)
report = {'schema': 'yavo-retire104-C-preservation/1', 'status': 'passed', 'classification_matches': 622,
          'accepted_C': len(rows), 'raw_C_equal': sum(r['raw_C_equal'] for r in rows),
          'explained_C_changes': sum(not r['raw_C_equal'] for r in rows),
          'position_only_sources': sum(bool(r['runtime_position_edits']) and not r['new_unreferenced_aliases'] for r in rows),
          'position_edits': sum(r['runtime_position_edits'] for r in rows),
          'declaration_only_sources': sum(bool(r['new_unreferenced_aliases']) and not r['runtime_position_edits'] for r in rows),
          'new_unreferenced_aliases': sum(len(r['new_unreferenced_aliases']) for r in rows),
          'statement_bytes_preserved_after_independent_Arena_fix': len(rows),
          'unchanged_check_streams': 622-len(changes), 'diagnostic_refinements': changes,
          'runtime_type_declarations': runtime, 'old_runtime': support.identity(OUT/'old-runtime.h'),
          'new_runtime': support.identity(OUT/'new-runtime.h'), 'controls': controls,
          'golden_files_changed': False, 'candidate_C_used_as_expected_bytes': False,
          'qualification': 'This verifies an unused-declaration extension, not raw C byte equality or a newly generated golden hash.',
          'rows': rows}
assert not RAW['classification_mismatches'] and not RAW['emit_failures'] and not POSITION['unresolved']
assert report['accepted_C'] == 394 and report['raw_C_equal'] == 361 and report['explained_C_changes'] == 33
support.save(OUT/'preservation-report.json', report)
print(json.dumps({k:v for k,v in report.items() if k not in ('rows','runtime_type_declarations','diagnostic_refinements')},ensure_ascii=False))
