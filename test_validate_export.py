"""Executable contract checks for the public teaching example."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

from validate_export import InputError, validate_export

ROOT = Path(__file__).parent


class ExportIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads((ROOT / 'fixtures/complete.json').read_text())

    def codes(self, document):
        return {error['code'] for error in validate_export(document)['errors']}

    def test_complete(self):
        self.assertTrue(validate_export(self.doc)['ok'])

    def test_four_documented_cli_outcomes(self):
        expected = {'complete': 0, 'truncated': 1, 'duplicate': 1, 'out_of_period': 1}
        for name, status in expected.items():
            with self.subTest(name=name):
                result = subprocess.run([sys.executable, str(ROOT / 'validate_export.py'),
                                         str(ROOT / 'fixtures' / (name + '.json'))],
                                        capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, status)
                self.assertEqual(json.loads(result.stdout)['ok'], status == 0)

    def test_truncation_detected_even_if_declared_total_matches(self):
        self.doc['pages'].pop()
        self.doc['expected_total'] = 2
        self.assertIn('unfinished_pagination', self.codes(self.doc))

    def test_duplicate_detected_despite_correct_row_count(self):
        self.doc['pages'][1]['items'][0]['id'] = 'demo-002'
        self.assertIn('duplicate_id', self.codes(self.doc))

    def test_cursor_gap(self):
        self.doc['pages'][1]['cursor'] = 'page-3'
        self.assertIn('cursor_chain', self.codes(self.doc))

    def test_cursor_cycle(self):
        self.doc['pages'][1]['next_cursor'] = 'page-2'
        self.assertIn('cursor_cycle', self.codes(self.doc))

    def test_page_after_terminal(self):
        self.doc['pages'][0]['next_cursor'] = None
        self.assertIn('premature_terminal', self.codes(self.doc))

    def test_changed_snapshot(self):
        self.doc['pages'][1]['snapshot_id'] = 'different-snapshot'
        self.assertIn('snapshot_changed', self.codes(self.doc))

    def test_exclusive_end(self):
        self.doc['pages'][1]['items'][0]['event_at'] = '2026-11-01T00:00:00Z'
        self.assertIn('out_of_period', self.codes(self.doc))

    def test_timezone_normalized(self):
        self.doc['pages'][0]['items'][0]['event_at'] = '2026-10-01T03:00:00+03:00'
        self.assertTrue(validate_export(self.doc)['ok'])
        self.doc['pages'][0]['items'][0]['event_at'] = '2026-10-01T00:00:00+03:00'
        self.assertIn('out_of_period', self.codes(self.doc))

    def test_no_timezone_rejected(self):
        self.doc['pages'][0]['items'][0]['event_at'] = '2026-10-01T00:00:00'
        with self.assertRaises(InputError):
            validate_export(self.doc)

    def test_valid_empty_export(self):
        self.doc['expected_total'] = 0
        self.doc['pages'] = [copy.deepcopy(self.doc['pages'][0])]
        self.doc['pages'][0].update(next_cursor=None, items=[])
        self.assertTrue(validate_export(self.doc)['ok'])

    def test_schema_is_not_silently_accepted(self):
        for value in (None, {}, [], 'not-an-export'):
            with self.subTest(value=value), self.assertRaises(InputError):
                validate_export(value)
        for key, value in [('expected_total', True), ('schema_version', True), ('pages', [])]:
            changed = copy.deepcopy(self.doc)
            changed[key] = value
            with self.subTest(key=key), self.assertRaises(InputError):
                validate_export(changed)

    def test_missing_file_returns_two(self):
        result = subprocess.run([sys.executable, str(ROOT / 'validate_export.py'),
                                 str(ROOT / 'fixtures/missing.json')],
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(json.loads(result.stdout)['ok'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
