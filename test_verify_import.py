import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from verify_import import verify, run_verification


class ImportVerificationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.data = b'synthetic FIT bytes'
        self.digest = hashlib.sha256(self.data).hexdigest()
        folder = self.root / 'output'
        folder.mkdir()
        self.file = folder / (self.digest + '.fit')
        self.file.write_bytes(self.data)
        self.db = self.root / 'jobs.sqlite3'
        self.details = {'sdk_validation': 'passed', 'zwift_distance_m': 12345,
                        'activity_start_utc': '2026-01-02T03:04:00+00:00'}
        with sqlite3.connect(self.db) as conn:
            conn.execute('CREATE TABLE jobs (status TEXT, output TEXT, report TEXT)')
            conn.execute('INSERT INTO jobs VALUES (?, ?, ?)', ('prepared', self.digest, json.dumps(self.details)))

    def report(self):
        with sqlite3.connect(self.db) as conn:
            return json.loads(conn.execute('SELECT report FROM jobs').fetchone()[0])

    def test_exact_hash_and_no_repeat_network(self):
        rows = [{'activityId': 12, 'activityType': {'typeKey': 'virtual_ride'}, 'distance': 12345,
                 'startTimeGMT': '2026-01-02 03:04:00'}]
        with patch('verify_import.run_cli', return_value=json.dumps(rows).encode()) as listing, patch(
                'verify_import.download_fit', return_value=self.data) as download:
            self.assertEqual(verify(self.root, 'fake')['verified'], 1)
            proof = self.report()['remote_verification']
            self.assertEqual(proof['sha256'], self.digest)
            self.assertEqual(proof['activity_id'], 12)
            self.assertEqual(verify(self.root, 'fake')['already_verified'], 1)
            listing.assert_called_once()
            download.assert_called_once()

    def test_mismatch_and_tampered_output(self):
        with patch('verify_import.download_fit', return_value=b'different') as download:
            self.assertEqual(verify(self.root, 'fake', activity_id=12)['verified'], 0)
            self.assertNotIn('remote_verification', self.report())
            self.file.write_bytes(b'changed')
            self.assertEqual(verify(self.root, 'fake', activity_id=12)['errors'], 1)
            download.assert_called_once()

    def test_unrelated_metadata_does_not_download(self):
        rows = [{'activityId': 12, 'activityType': {'typeKey': 'virtual_ride'}, 'distance': 12345,
                 'startTimeGMT': '2026-01-03 03:04:00'}]
        with patch('verify_import.run_cli', return_value=json.dumps(rows).encode()), patch(
                'verify_import.download_fit') as download:
            self.assertEqual(verify(self.root, 'fake')['verified'], 0)
            download.assert_not_called()

    def test_verification_status_does_not_expose_activity_data(self):
        import contextlib
        import io
        with patch('verify_import.download_fit', return_value=self.data), patch(
                'verify_import.send_text', return_value='failed'), patch(
                'verify_import.notify_health', return_value='quiet'), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run_verification(self.root, 'fake', activity_id=12), 2)
        status = json.loads((self.root / 'last-verify.json').read_text())
        self.assertEqual(status['outcome'], 'issues')
        self.assertEqual(status['notification'], 'failed')
        self.assertEqual(status['verified'], 1)
        self.assertNotIn('activity_id', status)
        self.assertNotIn(self.digest, json.dumps(status))
        self.assertIn('remote_verification', self.report())

    def test_invalid_remote_response_records_failure_without_credentials(self):
        import contextlib
        import io
        with patch('verify_import.run_cli', side_effect=RuntimeError('private token')), patch(
                'verify_import.notify_health', return_value='sent'), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run_verification(self.root, 'fake'), 2)
        status = (self.root / 'last-verify.json').read_text()
        self.assertEqual(json.loads(status)['outcome'], 'failed')
        self.assertNotIn('private token', status)


if __name__ == '__main__':
    unittest.main()
