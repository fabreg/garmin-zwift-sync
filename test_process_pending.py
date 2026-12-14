import json
import sqlite3
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from process_pending import process, local_pair, write_run_status
from sync_scan import store_original
from test_fitmerge import fixture


class PendingTests(unittest.TestCase):
    def make_pair(self, root, laps=1):
        g = store_original(root / 'garmin', fixture(laps=laps))
        z = store_original(root / 'zwift', fixture(virtual=True, shift=3))
        return g, z, {'matches': [{'garmin_sha256': g.stem, 'zwift_sha256': z.stem}]}

    def test_prepared_once_and_sources_unchanged(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            g, z, report = self.make_pair(root)
            a, b = g.read_bytes(), z.read_bytes()
            new_rides = []
            first = process(report, root, new_rides=new_rides)
            self.assertEqual(first['prepared'], 1)
            self.assertEqual(len(new_rides), 1)
            self.assertIn('zwift_distance_m', new_rides[0])
            with patch('process_pending.merge', side_effect=AssertionError('unexpected merge')):
                self.assertEqual(process(report, root, new_rides=new_rides)['already_prepared'], 1)
            self.assertEqual(len(new_rides), 1)
            self.assertEqual(g.read_bytes(), a)
            self.assertEqual(z.read_bytes(), b)
            self.assertEqual(len(list((root / 'output').glob('*.fit'))), 1)

    def test_local_pair_enriches_existing_job_without_rem_merge(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            g, z, report = self.make_pair(root)
            self.assertEqual(process(report, root)['prepared'], 1)
            with sqlite3.connect(root / 'jobs.sqlite3') as conn:
                data = json.loads(conn.execute('SELECT report FROM jobs').fetchone()[0])
                self.assertIn('activity_start_utc', data)
                data.pop('activity_start_utc')
                conn.execute('UPDATE jobs SET report=?', (json.dumps(data),))
            with patch('process_pending.merge', side_effect=AssertionError('unexpected merge')), patch('process_pending.sdk_status', return_value='passed'):
                result = process(local_pair(g, z, root), root, validate_sdk=True)
            self.assertEqual(result['already_prepared'], 1)
            with sqlite3.connect(root / 'jobs.sqlite3') as conn:
                rows = conn.execute('SELECT report FROM jobs').fetchall()
                self.assertEqual(len(rows), 1)
                data = json.loads(rows[0][0])
                self.assertEqual(data['sdk_validation'], 'passed')
                self.assertIn('activity_start_utc', data)
            self.assertFalse((root / 'last-run.json').exists())

    def test_sdk_cache_checks_hashes_and_invalidates_on_version_change(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            g, z, report = self.make_pair(root)
            with patch('process_pending.sdk_cache_token', return_value='v1'), patch(
                    'process_pending.sdk_status', return_value='passed') as check:
                self.assertEqual(process(report, root, validate_sdk=True)['prepared'], 1)
                self.assertEqual(process(report, root, validate_sdk=True)['already_prepared'], 1)
                self.assertEqual(check.call_count, 1)
                process(report, root, validate_sdk=True, force_sdk=True)
                self.assertEqual(check.call_count, 2)
            with patch('process_pending.sdk_cache_token', return_value='v2'), patch(
                    'process_pending.sdk_status', return_value='passed') as check:
                process(report, root, validate_sdk=True)
                self.assertEqual(check.call_count, 1)
                g.write_bytes(b'changed')
                self.assertEqual(process(report, root, validate_sdk=True)['errors'], 1)
                self.assertEqual(check.call_count, 1)

    def test_last_run_contains_only_allowlisted_fields(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write_run_status(root, {'zwift_ready': 1, 'garmin_list_checked': True,
                                    'matches': ['private']}, 'completed')
            data = json.loads((root / 'last-run.json').read_text())
            self.assertEqual(data['zwift_ready'], 1)
            self.assertNotIn('matches', data)
            self.assertEqual(data['outcome'], 'completed')

    def test_refused_pair_not_repeated(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            _, _, report = self.make_pair(root, laps=2)
            self.assertEqual(process(report, root)['refused'], 1)
            with patch('process_pending.merge', side_effect=AssertionError('unexpected merge')):
                self.assertEqual(process(report, root)['refused'], 1)
            self.assertFalse((root / 'output').exists())

    def test_detects_tampered_output(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            _, _, report = self.make_pair(root)
            self.assertEqual(process(report, root)['prepared'], 1)
            out = next((root / 'output').glob('*.fit'))
            out.write_bytes(b'bad')
            self.assertEqual(process(report, root)['errors'], 1)
            self.assertEqual(out.read_bytes(), b'bad')

    def test_rejects_malformed_identifier(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            report = {'matches': [{'garmin_sha256': '../invalid', 'zwift_sha256': 'x'}]}
            self.assertEqual(process(report, root)['errors'], 1)
            self.assertFalse((root / 'output').exists())


if __name__ == '__main__':
    unittest.main()
