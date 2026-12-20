"""Focused promotion and frozen-history integrity controls; no C backend required."""
from pathlib import Path
import copy
import importlib.util
import json
import sys
import shutil
import tempfile
import unittest
import contextlib
import io
from unittest.mock import patch

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'tools/ci'))
import selfhost_diagnostics as acceptance
import selfhost_driver as driver


class DiagnosticPromotions(unittest.TestCase):
    def test_three_promotions_preserve_every_other_case_and_source(self):
        frozen, oracle = acceptance.load_frozen({})
        effective, record = acceptance.apply_promotions(frozen, oracle, {})
        self.assertEqual(len(frozen['cases']), 98)
        self.assertEqual(len(effective['cases']), 98)
        self.assertEqual(set(record['ids']), acceptance.PROMOTED_IDS)
        for before, after in zip(frozen['cases'], effective['cases']):
            self.assertEqual(before['id'], after['id'])
            if before['id'] not in acceptance.PROMOTED_IDS:
                self.assertEqual(before, after)
                continue
            self.assertEqual(before['diagnostic']['code'], 'U0001')
            self.assertEqual(before['expected']['exit'], 1)
            for key in ('files', 'loaded', 'arguments', 'platforms', 'input', 'kind'):
                self.assertEqual(before[key], after[key])
            self.assertEqual(after['expected']['exit'], 0)
            self.assertEqual(after['expected']['document']['error_count'], 0)
            self.assertEqual(after['expected']['document']['diagnostics'], [])
            self.assertEqual(oracle.legacy(after), {'exit': 0, 'stdout': '', 'stderr': ''})

    def test_layered_promotions_preserve_inventory_sources_and_first_layer(self):
        frozen, oracle = acceptance.load_frozen({})
        first, first_record = acceptance.apply_promotions(frozen, oracle, {})
        bound = {}
        effective, _, record = acceptance.load_effective(bound)
        self.assertEqual(len(effective['cases']), 98)
        self.assertEqual(record['schema'], 'yavo-diagnostic-promotion-chain/1')
        self.assertEqual([layer['batch'] for layer in record['layers']], [52, 53, 62, 89])
        self.assertEqual(record['layers'][0], first_record)
        promoted = acceptance.PROMOTED_IDS | acceptance.PROMOTED_IDS53 | acceptance.PROMOTED_IDS62
        self.assertEqual(set(record['ids']), promoted)
        self.assertEqual(record['layers'][3]['ids'], sorted(promoted))
        amendment = json.loads(acceptance.FIX89.read_bytes())
        for path in (acceptance.PROMOTIONS, acceptance.PROMOTIONS53, acceptance.PROMOTIONS62, acceptance.FIX89):
            self.assertEqual(bound[str(path.resolve())], acceptance.digest(path))
        for before, after in zip(first['cases'], effective['cases']):
            if before['id'] not in promoted:
                self.assertEqual(before, after)
                continue
            # Layer 89 attaches one separately checked warning. The original
            # success document and the legacy text oracle are still frozen.
            self.assertEqual(after['repair_warning'], amendment['warning'])
            self.assertEqual(after['expected']['document']['source_sha256'],
                             amendment['case_source_sha256'][after['id']])
            if before['id'] in acceptance.PROMOTED_IDS:
                self.assertEqual(before, {key: v for key, v in after.items() if key != 'repair_warning'})
                continue
            for key in ('files', 'loaded', 'arguments', 'platforms', 'input', 'kind'):
                self.assertEqual(before[key], after[key])
            self.assertEqual(before['expected']['exit'], 1)
            self.assertEqual(after['expected']['exit'], 0)
            self.assertEqual(after['expected']['document']['diagnostics'], [])
            self.assertEqual(oracle.legacy(after), {'exit': 0, 'stdout': '', 'stderr': ''})

    def test_second_layer_tampering_is_rejected(self):
        original = json.loads(acceptance.PROMOTIONS53.read_bytes())
        real_read = Path.read_bytes
        changes = {
            'overlapping_first_layer': lambda r: r['promotions'][0].__setitem__('id', 'unsupported_hex'),
            'wrong_before_hash': lambda r: r['promotions'][0].__setitem__('before_case_sha256', '0' * 64),
            'changed_source': lambda r: r['promotions'][0]['files'][0].__setitem__('sha256', '0' * 64),
            'wrong_success': lambda r: r['promotions'][0]['after_expected']['document'].__setitem__('error_count', 1),
            'hidden_text_output': lambda r: r['promotions'][0]['after_legacy_text'].__setitem__('stdout', 'unexpected'),
        }
        for name, change in changes.items():
            with self.subTest(name=name):
                changed = copy.deepcopy(original)
                change(changed)
                data = json.dumps(changed).encode()
                def read(path):
                    return data if path == acceptance.PROMOTIONS53 else real_read(path)
                with patch.object(Path, 'read_bytes', read), self.assertRaises(ValueError):
                    acceptance.load_effective({})

    def test_third_layer_promotes_float_literals_and_rejects_tampering(self):
        frozen, oracle = acceptance.load_frozen({})
        second, _ = acceptance.apply_promotions(frozen, oracle, {})
        second, _ = acceptance.apply_promotions(second, oracle, {}, path=acceptance.PROMOTIONS53,
                                                batch=53, promoted_ids=acceptance.PROMOTED_IDS53)
        effective, record = acceptance.apply_promotions(second, oracle, {}, path=acceptance.PROMOTIONS62,
                                                        batch=62, promoted_ids=acceptance.PROMOTED_IDS62)
        self.assertEqual(record['ids'], sorted(acceptance.PROMOTED_IDS62))
        self.assertEqual(len(effective['cases']), 98)
        for before, after in zip(second['cases'], effective['cases']):
            if before['id'] not in acceptance.PROMOTED_IDS62:
                self.assertEqual(before, after)
                continue
            self.assertEqual(before['expected']['exit'], 1)
            self.assertEqual(after['expected']['exit'], 0)
            self.assertEqual(after['expected']['document']['diagnostics'], [])
            self.assertEqual(oracle.legacy(after), {'exit': 0, 'stdout': '', 'stderr': ''})
        original = json.loads(acceptance.PROMOTIONS62.read_bytes())
        real_read = Path.read_bytes
        changes = {
            'overlapping_earlier_layer': lambda r: r['promotions'][0].__setitem__('id', 'unsupported_hex'),
            'missing_row': lambda r: r['promotions'].pop(),
            'wrong_before_hash': lambda r: r['promotions'][0].__setitem__('before_case_sha256', '0' * 64),
            'changed_source': lambda r: r['promotions'][0]['files'][0].__setitem__('sha256', '0' * 64),
            'wrong_success': lambda r: r['promotions'][0]['after_expected']['document'].__setitem__('error_count', 1),
            'hidden_text_output': lambda r: r['promotions'][0]['after_legacy_text'].__setitem__('stdout', 'unexpected'),
        }
        for name, change in changes.items():
            with self.subTest(name=name):
                changed = copy.deepcopy(original)
                change(changed)
                data = json.dumps(changed).encode()
                def read(path):
                    return data if path == acceptance.PROMOTIONS62 else real_read(path)
                with patch.object(Path, 'read_bytes', read), self.assertRaises(ValueError):
                    acceptance.load_effective({})

    def test_versioned_c_product_keeps_frozen_comparator_and_rejects_wrong_bytes(self):
        bound = {}
        manifest, oracle = acceptance.load_supplement(bound)
        self.assertEqual(len(manifest['cases']), 8)
        self.assertEqual(acceptance.PRODUCT53_C.read_bytes(), acceptance.legacy_product53())
        self.assertEqual(acceptance.PRODUCT55_C.read_bytes(), acceptance.legacy_product55())
        self.assertEqual(oracle.ROOT, acceptance.PRODUCT55_C.parent)
        for path in (acceptance.PRODUCT53, acceptance.PRODUCT53_C, acceptance.PRODUCT55, acceptance.PRODUCT55_C):
            self.assertEqual(bound[str(path.resolve())], acceptance.digest(path))
        case = next(c for c in manifest['cases'] if c['id'] == 'emit_output_named_json')
        with tempfile.TemporaryDirectory(prefix='legacy-c-product-') as scratch:
            target = Path(scratch) / case['output']
            target.write_bytes(acceptance.PRODUCT55_C.read_bytes())
            self.assertEqual(oracle.check(case, 0, b'', b'', scratch), [])
            target.write_bytes(target.read_bytes() + b' ')
            self.assertTrue(oracle.check(case, 0, b'', b'', scratch))

    def test_product_and_forged_matching_identity_still_require_authored_transform(self):
        product = acceptance.PRODUCT53_C.read_bytes() + b' '
        record = json.loads(acceptance.PRODUCT53.read_bytes())
        record['replacement'].update(bytes=len(product), sha256=acceptance.execution.sha(product))
        with tempfile.TemporaryDirectory(prefix='legacy-c-forged-') as scratch:
            changed_c = Path(scratch) / 'expected.c'
            changed_record = Path(scratch) / 'legacy-product.json'
            changed_c.write_bytes(product)
            changed_record.write_text(json.dumps(record))
            with (patch.object(acceptance, 'PRODUCT53_C', changed_c),
                  patch.object(acceptance, 'PRODUCT53', changed_record), self.assertRaises(ValueError)):
                acceptance.load_supplement({})

    def test_batch55_product_cannot_self_certify_by_matching_hash(self):
        product = acceptance.PRODUCT55_C.read_bytes() + b' '
        record = json.loads(acceptance.PRODUCT55.read_bytes())
        record['replacement'].update(bytes=len(product), sha256=acceptance.execution.sha(product))
        with tempfile.TemporaryDirectory(prefix='legacy-c55-forged-') as scratch:
            changed_c = Path(scratch) / 'expected.c'
            changed_record = Path(scratch) / 'legacy-product.json'
            changed_c.write_bytes(product)
            changed_record.write_text(json.dumps(record), encoding='utf-8')
            with (patch.object(acceptance, 'PRODUCT55_C', changed_c),
                  patch.object(acceptance, 'PRODUCT55', changed_record), self.assertRaises(ValueError)):
                acceptance.load_supplement({})

    def test_invalid_promotion_records_are_rejected(self):
        manifest, oracle = acceptance.load_frozen({})
        original = json.loads(acceptance.PROMOTIONS.read_bytes())
        real_read = Path.read_bytes
        changes = {
            'extra_case': lambda r: r['promotions'].append(copy.deepcopy(r['promotions'][0])),
            'wrong_before_hash': lambda r: r['promotions'][0].__setitem__('before_case_sha256', '0' * 64),
            'wrong_source_identity': lambda r: r['promotions'][0]['files'][0].__setitem__('sha256', '0' * 64),
            'changed_old_expectation': lambda r: r['promotions'][0]['before_expected'].__setitem__('exit', 0),
            'failure_instead_of_success': lambda r: r['promotions'][0]['after_expected'].__setitem__('exit', 1),
            'hidden_text_output': lambda r: r['promotions'][0]['after_legacy_text'].__setitem__('stdout', 'unexpected'),
        }
        for name, change in changes.items():
            with self.subTest(name=name):
                changed = copy.deepcopy(original)
                change(changed)
                data = json.dumps(changed).encode()
                def read(path):
                    return data if path == acceptance.PROMOTIONS else real_read(path)
                with patch.object(Path, 'read_bytes', read), self.assertRaises(ValueError):
                    acceptance.apply_promotions(manifest, oracle, {})

    def test_frozen_manifest_and_source_mutations_are_rejected(self):
        for relative in ('cases.json', 'fixtures/unsupported_hex/main.yv'):
            with self.subTest(path=relative), tempfile.TemporaryDirectory(prefix='diagnostic-promotion-') as scratch:
                copied = Path(scratch) / 'fixtures'
                shutil.copytree(acceptance.FIXTURES, copied)
                changed = copied / relative
                changed.write_bytes(changed.read_bytes() + b' ')
                with patch.object(acceptance, 'FIXTURES', copied), self.assertRaises(ValueError):
                    acceptance.load_effective({})


class DriverJsonPromotions(unittest.TestCase):
    def test_exact_cli_promotions_preserve_other_cases_and_original_sources(self):
        manifests = [('driver49', driver.frozen_inputs({})),
                     ('diagnostics50', acceptance.load_effective({})[0])]
        for suite, frozen in manifests:
            with self.subTest(suite=suite):
                effective, oracle, record = driver.promote_driverjson(frozen, suite, {})
                ids = {name for family, name in driver.DRIVERJSON_REPLACEMENTS if family == suite}
                self.assertEqual(set(record['ids']), ids)
                self.assertTrue(record['live_replay'])
                self.assertEqual(len(frozen['cases']), len(effective['cases']))
                for before, after in zip(frozen['cases'], effective['cases']):
                    if before['id'] not in ids:
                        self.assertEqual(before, after)
                        continue
                    for key in ('id', 'arguments', 'platforms', 'files', 'input'):
                        self.assertEqual(before.get(key), after.get(key))
                    self.assertEqual(before['expected']['exit'], 2)
                    self.assertEqual(after['expected']['document']['error_count'], 0)
                    self.assertEqual(after['expected']['document']['diagnostics'], [])
                    self.assertEqual(after['promotion'], driver.DRIVERJSON_REPLACEMENTS[(suite, before['id'])])
                    if suite == 'driver49':
                        self.assertEqual(after['kind'], 'real_build')
                        self.assertEqual(after['expected']['exit'], 0)
                        self.assertIn('program', after['expected'])
                    else:
                        self.assertEqual(after['kind'], 'driver_json')
                        self.assertEqual(after['expected']['exit'], 3)
                        self.assertEqual(after['expected']['stderr'], driver.DRIVERJSON_BACKEND_ERROR)
                        self.assertTrue(oracle.strict_equal(oracle.evaluate(after)['document'],
                                                           after['expected']['document']))
                if suite == 'diagnostics50':
                    self.assertEqual(sum(case['kind'] == 'json' for case in effective['cases']), 80)

    def test_cli_promotion_identity_expectation_and_replacement_tampering_rejected(self):
        frozen = driver.frozen_inputs({})
        original = json.loads(driver.DRIVERJSON_PROMOTIONS.read_bytes())
        real_read = Path.read_bytes
        changes = {
            'missing_row': lambda r: r['promotions'].pop(),
            'duplicate_row': lambda r: r['promotions'].__setitem__(1, copy.deepcopy(r['promotions'][0])),
            'wrong_id': lambda r: r['promotions'][0].__setitem__('id', 'usage_release'),
            'wrong_case_hash': lambda r: r['promotions'][0].__setitem__('before_case_sha256', '0' * 64),
            'wrong_manifest_hash': lambda r: r['baselines']['driver49'].__setitem__('manifest_sha256', '0' * 64),
            'wrong_freeze_hash': lambda r: r['baselines']['diagnostics50'].__setitem__('freeze_sha256', '0' * 64),
            'changed_source': lambda r: r['promotions'][0]['files'][0].__setitem__('sha256', '0' * 64),
            'changed_old_expectation': lambda r: r['promotions'][1]['before_expected'].__setitem__('exit', 0),
            'wrong_backend_status': lambda r: r['promotions'][1]['after_expected'].__setitem__('exit', 0),
            'wrong_frontend_hash': lambda r: r['promotions'][0]['after_expected']['document'].__setitem__('source_sha256', '0' * 64),
            'wrong_count_type': lambda r: r['promotions'][0]['after_expected']['document'].__setitem__('error_count', False),
            'wrong_replacement': lambda r: r['promotions'][0].__setitem__('replacement_case', 'missing_case'),
        }
        for name, change in changes.items():
            with self.subTest(name=name):
                changed = copy.deepcopy(original)
                change(changed)
                data = json.dumps(changed).encode()
                def read(path):
                    return data if path == driver.DRIVERJSON_PROMOTIONS else real_read(path)
                with patch.object(Path, 'read_bytes', read), self.assertRaises(ValueError):
                    driver.promote_driverjson(frozen, 'driver49', {})
        replacement_path = ROOT / 'selfhost/tests/driverjson81/cases.json'
        replacement = json.loads(replacement_path.read_bytes())
        for mutation in ('missing_replay', 'changed_replay_source'):
            with self.subTest(name=mutation):
                changed = copy.deepcopy(replacement)
                chosen = next(case for case in changed['cases'] if case['id'] == 'promoted_driver49_build_json')
                if mutation == 'missing_replay':
                    changed['cases'].remove(chosen)
                else:
                    changed['sources'][chosen['source']]['files'][0]['sha256'] = '0' * 64
                data = json.dumps(changed).encode()
                def read(path):
                    return data if path == replacement_path else real_read(path)
                with patch.object(Path, 'read_bytes', read), self.assertRaises(ValueError):
                    driver.promote_driverjson(frozen, 'driver49', {})


class HistoricalDriverPromotion(unittest.TestCase):
    def test_exact_float_case_promoted_and_every_other_case_unchanged(self):
        frozen = driver.frozen_inputs({})
        before_source = (driver.FIXTURES / 'unsupported.yv').read_bytes()
        effective, record = driver.promote_historical_driver(frozen, {})
        self.assertEqual(record['ids'], ['unsupported_language_boundary'])
        self.assertEqual(record['capability_batch'], 62)
        self.assertEqual(len(effective['cases']), 55)
        for before, after in zip(frozen['cases'], effective['cases']):
            if before['id'] != 'unsupported_language_boundary':
                self.assertEqual(before, after)
                continue
            for key in ('id', 'arguments', 'platforms'):
                self.assertEqual(before[key], after[key])
            self.assertEqual(before['expected']['exit'], 1)
            self.assertEqual(before['stderr_contains'], ['U0001'])
            self.assertEqual(after['kind'], 'real_build')
            self.assertEqual(after['expected']['program'], {'exit': 0, 'stdout': '1.5\n', 'stderr': 'empty'})
            self.assertNotIn('promotion', after)
            self.assertNotIn('stderr_contains', after)
        self.assertEqual(before_source, (driver.FIXTURES / 'unsupported.yv').read_bytes())
        combined, _, cli = driver.promote_driverjson(effective, 'driver49', {})
        self.assertEqual(cli['ids'], ['usage_json_boundary'])
        self.assertEqual(next(c for c in combined['cases'] if c['id'] == 'unsupported_language_boundary'),
                         next(c for c in effective['cases'] if c['id'] == 'unsupported_language_boundary'))

    def test_historical_identity_and_authored_runtime_tampering_rejected(self):
        frozen = driver.frozen_inputs({})
        original = json.loads(driver.HISTORICAL_DRIVER_PROMOTIONS.read_bytes())
        real_read = Path.read_bytes
        changes = {
            'missing_row': lambda r: r['promotions'].clear(),
            'extra_row': lambda r: r['promotions'].append(copy.deepcopy(r['promotions'][0])),
            'wrong_capability_batch': lambda r: r.__setitem__('capability_batch', 81),
            'different_rejection': lambda r: r['promotions'][0].__setitem__('id', 'frontend_failure_preserves_output'),
            'stale_manifest': lambda r: r.__setitem__('base_manifest_sha256', '0' * 64),
            'stale_freeze': lambda r: r.__setitem__('base_freeze_sha256', '0' * 64),
            'wrong_case_hash': lambda r: r['promotions'][0].__setitem__('before_case_sha256', '0' * 64),
            'wrong_original_exit': lambda r: r['promotions'][0]['before_expected'].__setitem__('exit', 0),
            'wrong_original_diagnostic': lambda r: r['promotions'][0].__setitem__('before_stderr_contains', []),
            'wrong_source': lambda r: r['promotions'][0]['source'].__setitem__('sha256', '0' * 64),
            'wrong_runtime_stdout': lambda r: r['promotions'][0]['after_expected']['program'].__setitem__('stdout', '1.500000\n'),
            'missing_program_check': lambda r: r['promotions'][0]['after_expected'].pop('program'),
        }
        for name, change in changes.items():
            with self.subTest(name=name):
                changed = copy.deepcopy(original)
                change(changed)
                data = json.dumps(changed).encode()
                def read(path):
                    return data if path == driver.HISTORICAL_DRIVER_PROMOTIONS else real_read(path)
                with patch.object(Path, 'read_bytes', read), self.assertRaises(ValueError):
                    driver.promote_historical_driver(frozen, {})

    def test_changed_original_source_and_arguments_rejected(self):
        frozen = driver.frozen_inputs({})
        source = driver.FIXTURES / 'unsupported.yv'
        real_read = Path.read_bytes
        def read(path):
            return real_read(path) + b' ' if path == source else real_read(path)
        with patch.object(Path, 'read_bytes', read), self.assertRaises(ValueError):
            driver.promote_historical_driver(frozen, {})
        changed = copy.deepcopy(frozen)
        case = next(c for c in changed['cases'] if c['id'] == 'unsupported_language_boundary')
        case['arguments'][1] = '@source'
        with self.assertRaises(ValueError):
            driver.promote_historical_driver(changed, {})


class CoreBootstrapQualification(unittest.TestCase):
    @classmethod
    def history_git(cls, argv, **kwargs):
        """Supply only the selector's two exact, explicitly authored Git inputs."""
        if (argv == ['git', 'show', cls.baseline + ':selfhost/tests/cases.json']
                and kwargs == {'cwd': ROOT}):
            return json.dumps({'cases': cls.prior_cases}).encode()
        if (argv == ['git', 'diff', '--name-only', '--no-renames', '-z', cls.baseline, '--',
                     'selfhost', 'std', 'tools/seed/embed_std.py']
                and kwargs == {'cwd': ROOT, 'text': True, 'encoding': 'utf-8'}):
            return 'selfhost/tests/run/owned_string_empty.yv\0'
        raise AssertionError('unexpected selector Git request: ' + repr((argv, kwargs)))

    @classmethod
    def setUpClass(cls):
        manifest_path = ROOT / 'selfhost/tests/cases.json'
        cls.manifest = json.loads(manifest_path.read_bytes())['cases']
        cls.baseline = json.loads((ROOT / 'tools/ci/validation-policy.json').read_bytes())['baseline_commit']
        # This unit history is independent of checkout depth: io_import_only is
        # new relative to its authored prior manifest, while owned_string_empty
        # has a changed fixture. The real selector still derives the receipt.
        cls.prior_cases = [copy.deepcopy(case) for case in cls.manifest if case['id'] != 'io_import_only']
        selector_path = ROOT / 'selfhost/core_cases.py'
        spec = importlib.util.spec_from_file_location('qualification_control_selector', selector_path)
        selector = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(selector)
        with patch.object(selector.subprocess, 'check_output', side_effect=cls.history_git) as git:
            selected, selection = selector.select(cls.manifest)
            if git.call_count != 2:
                raise AssertionError('selector did not request both controlled history inputs')
        if {case['id'] for case in selected} != set(selector.CORE_IDS) | {'io_import_only', 'owned_string_empty'}:
            raise AssertionError('controlled history did not select its authored cases')
        inputs = {name: driver.digest(source) for name, source in (
            ('manifest_sha256', manifest_path), ('core_selector_sha256', selector_path),
            ('validation_policy_sha256', ROOT / 'tools/ci/validation-policy.json'),
            ('harness_sha256', ROOT / 'selfhost/bootstrap.py'),
            ('runtime_generator_sha256', ROOT / 'selfhost/embed_runtime.py'))}
        entries = {ROOT / 'selfhost/tests' / c['file'] for c in selected}
        for name, sources in {
            'fixtures': {c['file']: ROOT / 'selfhost/tests' / c['file'] for c in selected},
            'source_prefixes': {c['source_prefix']: ROOT / 'selfhost' / c['source_prefix']
                                for c in selected if 'source_prefix' in c},
            'examples': {c['example']: ROOT / 'selfhost/examples' / c['example']
                         for c in selected if 'example' in c},
            'fixture_modules': {str(p.relative_to(ROOT / 'selfhost/tests')): p
                                for p in sorted((ROOT / 'selfhost/tests').rglob('*.yv')) if p not in entries},
            'standard_library': {str(p.relative_to(ROOT)): p for p in
                                 sorted(set((ROOT / 'std').rglob('*.yv')) | {ROOT / 'tools/seed/embed_std.py'})},
        }.items():
            inputs[name] = {key: driver.digest(source) for key, source in sources.items()}
        cls.receipt = {'validation_tier': 'core', 'inputs': inputs, 'case_selection': selection,
                       'total': len(selected), 'passed': len(selected),
                       'cases': [{key: case[key] for key in ('id', 'file', 'kind')} | {'passed': True}
                                 for case in selected]}

    def setUp(self):
        # qualify_bootstrap_inventory imports the real selector afresh. All
        # positive and negative controls therefore share these same Git inputs.
        control = patch('subprocess.check_output', side_effect=self.history_git)
        control.start()
        self.addCleanup(control.stop)

    def test_current_core_is_explicit_and_never_claims_complete_inventory(self):
        self.assertEqual(self.receipt['case_selection']['reasons']['io_import_only'],
                         ['new or changed expectation'])
        self.assertEqual(self.receipt['case_selection']['reasons']['owned_string_empty'], ['changed fixture'])
        for argv, options in [
            (['git', 'show', '0' * 40 + ':selfhost/tests/cases.json'], {'cwd': ROOT}),
            (['git', 'diff', '--name-only', self.baseline, '--', 'compiler'],
             {'cwd': ROOT, 'text': True, 'encoding': 'utf-8'}),
            (['git', 'show', self.baseline + ':selfhost/tests/cases.json'], {'cwd': ROOT.parent}),
        ]:
            with self.subTest(request=argv), self.assertRaisesRegex(AssertionError, 'unexpected selector Git request'):
                self.history_git(argv, **options)
        # Cadence-policy tests live in validation_plan_test; isolate inventory
        # controls so these controls also run on future Full cadence batches.
        with patch('validation_plan.resolve', return_value={'tier': 'core'}):
            result = acceptance.qualify_bootstrap_inventory(copy.deepcopy(self.receipt), {}, allow_core=True)
        self.assertEqual(result['validation_tier'], 'core')
        self.assertEqual(result['validated_cases'], len(self.receipt['cases']))
        self.assertEqual(result['case_selection'], self.receipt['case_selection'])
        self.assertNotIn('complete_cases', result)
        with self.assertRaises(ValueError):
            acceptance.qualify_bootstrap_inventory(copy.deepcopy(self.receipt), {})
        full = copy.deepcopy(self.receipt)
        full.update(validation_tier='full', total=len(self.manifest), passed=len(self.manifest),
                    cases=[{'id': c['id'], 'passed': True} for c in self.manifest])
        result = acceptance.qualify_bootstrap_inventory(full, {})
        self.assertEqual(result['complete_cases'], len(self.manifest))
        with patch('validation_plan.resolve', return_value={'tier': 'full'}), self.assertRaises(ValueError):
            acceptance.qualify_bootstrap_inventory(copy.deepcopy(self.receipt), {}, allow_core=True)

    def test_core_incomplete_stale_wrong_tier_and_arbitrary_subsets_rejected(self):
        def arbitrary_subset(r):
            r['cases'] = r['cases'][:1]
            r['total'] = r['passed'] = 1
            r['case_selection']['selected_cases'] = 1
            r['case_selection']['reasons'] = {r['cases'][0]['id']: ['semantic spine']}
        changes = {
            'missing_case': lambda r: r['cases'].pop(),
            'duplicate_case': lambda r: r['cases'].__setitem__(-1, copy.deepcopy(r['cases'][0])),
            'failed_case': lambda r: r['cases'][0].__setitem__('passed', False),
            'wrong_tier': lambda r: r.__setitem__('validation_tier', 'full'),
            'wrong_total': lambda r: r.__setitem__('total', r['total'] - 1),
            'wrong_case_identity': lambda r: r['cases'][0].__setitem__('file', 'other.yv'),
            'stale_manifest': lambda r: r['inputs'].__setitem__('manifest_sha256', '0' * 64),
            'stale_policy': lambda r: r['inputs'].__setitem__('validation_policy_sha256', '0' * 64),
            'stale_selector': lambda r: r['inputs'].__setitem__('core_selector_sha256', '0' * 64),
            'changed_fixture': lambda r: r['inputs']['fixtures'].__setitem__(r['cases'][0]['file'], '0' * 64),
            'changed_helper': lambda r: r['inputs']['fixture_modules'].__setitem__('interface72/iface72_contract.yv', '0' * 64),
            'changed_standard': lambda r: r['inputs']['standard_library'].__setitem__('std/strings.yv', '0' * 64),
            'missing_standard': lambda r: r['inputs']['standard_library'].pop('std/strings.yv'),
            'wrong_selection': lambda r: r['case_selection'].__setitem__('baseline_commit', '0' * 40),
            'arbitrary_subset': arbitrary_subset,
        }
        with patch('validation_plan.resolve', return_value={'tier': 'core'}):
            for name, change in changes.items():
                with self.subTest(name=name):
                    changed = copy.deepcopy(self.receipt)
                    change(changed)
                    with self.assertRaises(ValueError):
                        acceptance.qualify_bootstrap_inventory(changed, {}, allow_core=True)

    def test_core_qualification_keeps_producer_identity_gate(self):
        with patch.object(driver, 'bootstrap_drivers', side_effect=ValueError('producer identity failure')) as gate:
            with self.assertRaisesRegex(ValueError, 'producer identity failure'):
                acceptance.formal_drivers(ROOT / 'receipt.json', {}, allow_core=True)
            gate.assert_called_once()

    def test_additional_core_under_full_policy_is_explicit_and_cannot_claim_full(self):
        with patch('validation_plan.resolve', return_value={'tier': 'full'}):
            with self.assertRaisesRegex(ValueError, 'requires Full, not Core'):
                acceptance.qualify_bootstrap_inventory(copy.deepcopy(self.receipt), {}, allow_core=True)
            result = acceptance.qualify_bootstrap_inventory(copy.deepcopy(self.receipt), {},
                                                            allow_core=True, core_alongside_full=True)
        self.assertEqual(result['validation_tier'], 'core')
        self.assertEqual(result['qualification_scope'], 'core-only')
        self.assertEqual(result['qualification_context'], 'alongside-required-full')
        self.assertEqual(result['required_validation_tier'], 'full')
        self.assertEqual(result['validated_cases'], len(self.receipt['cases']))
        self.assertNotIn('complete_cases', result)

    def test_alongside_flag_is_noop_for_policy_selected_core(self):
        with patch('validation_plan.resolve', return_value={'tier': 'core'}):
            ordinary = acceptance.qualify_bootstrap_inventory(copy.deepcopy(self.receipt), {}, allow_core=True)
            alongside = acceptance.qualify_bootstrap_inventory(copy.deepcopy(self.receipt), {},
                                                               allow_core=True, core_alongside_full=True)
        self.assertEqual(ordinary, alongside)
        self.assertEqual(alongside['qualification_context'], 'policy-selected-core')
        self.assertEqual(alongside['required_validation_tier'], 'core')

    def test_alongside_requires_explicit_core_and_forbids_candidate(self):
        with self.assertRaisesRegex(ValueError, 'requires --allow-core'):
            acceptance.qualify_bootstrap_inventory(copy.deepcopy(self.receipt), {}, core_alongside_full=True)
        for argv in (['--core-alongside-full'],
                     ['--core-alongside-full', '--allow-core', '--candidate', 'candidate']):
            with self.subTest(argv=argv), patch.object(sys, 'argv', ['selfhost_diagnostics.py', *argv]), \
                    contextlib.redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit) as stopped:
                acceptance.main()
            self.assertEqual(stopped.exception.code, 2)
            self.assertIn('requires --allow-core and forbids --candidate', errors.getvalue())

    def test_alongside_keeps_inventory_and_input_identity_checks(self):
        for mutation in ('failed_case', 'stale_policy', 'wrong_tier', 'missing_case'):
            changed = copy.deepcopy(self.receipt)
            if mutation == 'failed_case':
                changed['cases'][0]['passed'] = False
            elif mutation == 'stale_policy':
                changed['inputs']['validation_policy_sha256'] = '0' * 64
            elif mutation == 'wrong_tier':
                changed['validation_tier'] = 'full'
            else:
                changed['cases'].pop()
            with self.subTest(mutation=mutation), patch('validation_plan.resolve', return_value={'tier': 'full'}), self.assertRaises(ValueError):
                acceptance.qualify_bootstrap_inventory(changed, {}, allow_core=True, core_alongside_full=True)

    def test_formal_drivers_preserves_producer_gate_and_forwards_explicit_alongside(self):
        with patch.object(driver, 'bootstrap_drivers', side_effect=ValueError('producer identity failure')):
            with self.assertRaisesRegex(ValueError, 'producer identity failure'):
                acceptance.formal_drivers(ROOT / 'receipt.json', {}, allow_core=True, core_alongside_full=True)
        with tempfile.TemporaryDirectory() as temporary:
            receipt_path = Path(temporary) / 'receipt.json'
            receipt_path.write_text(json.dumps(self.receipt), encoding='utf-8')
            bound = {}
            with patch.object(driver, 'bootstrap_drivers', return_value=([], {'receipt': str(receipt_path)})), \
                    patch('validation_plan.resolve', return_value={'tier': 'full'}):
                _, bootstrap = acceptance.formal_drivers(receipt_path, bound, allow_core=True, core_alongside_full=True)
            self.assertEqual(bootstrap['validation_tier'], 'core')
            self.assertEqual(bootstrap['qualification_context'], 'alongside-required-full')
            self.assertNotIn('complete_cases', bootstrap)


if __name__ == '__main__':
    unittest.main()
