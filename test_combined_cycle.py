"""Synthetic end-to-end scheduled cycle; no Garmin or Telegram calls."""
from contextlib import redirect_stdout, redirect_stderr
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import process_pending
from sync_scan import RecentActivities
from test_fitmerge import fixture


class CombinedCycleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.inbox = self.root / 'inbox'
        self.inbox.mkdir()
        self.state = self.root / 'state'
        path = self.inbox / 'ride.fit'
        path.write_bytes(fixture(virtual=True, shift=3))
        os.utime(path, (1, 1))
        self.argv = ['process_pending.py', '--zwift-dir', str(self.inbox), '--state-dir', str(self.state),
                     '--gc-personal', 'fake', '--validate-sdk', '--verify-imports']
        self.rows = [{'activityId': 12, 'activityType': {'typeKey': 'indoor_cycling'}},
                     {'activityId': 13, 'activityType': {'typeKey': 'virtual_ride'}, 'distance': 149}]

    def run_cycle(self):
        with patch('sys.argv', self.argv), patch.dict(os.environ, {'GZS_TELEGRAM_ENABLED': '0'}), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            try:
                return process_pending.main()
            except SystemExit as exc:
                return exc.code

    def test_one_list_two_consumers_and_no_reverification(self):
        def output(executable, aid):
            self.assertEqual(aid, 13)
            return next((self.state / 'output').glob('*.fit')).read_bytes()
        with patch('sync_scan.run_cli', return_value=json.dumps(self.rows).encode()) as listing, patch(
                'sync_scan.download_fit', return_value=fixture()) as original, patch(
                'verify_import.download_fit', side_effect=output) as remote, patch(
                'process_pending.sdk_status', return_value='passed'), patch('process_pending.sdk_cache_token', return_value='synthetic'):
            self.assertEqual(self.run_cycle(), 0)
            listing.assert_called_once_with('fake', 'activities', '--limit', '20')
            original.assert_called_once()
            remote.assert_called_once()
            status = json.loads((self.state / 'last-verify.json').read_text())
            self.assertEqual(status['verified'], 1)
            self.assertEqual(status['pending'], 0)
            self.assertTrue(status['garmin_list_checked'])
            self.assertEqual(self.run_cycle(), 0)
            self.assertEqual(listing.call_count, 2)  # fresh list every cycle
            original.assert_called_once()
            remote.assert_called_once()
            status = json.loads((self.state / 'last-verify.json').read_text())
            self.assertEqual(status['already_verified'], 1)
            self.assertFalse(status['garmin_list_checked'])
            processing = json.loads((self.state / 'last-run.json').read_text())
            self.assertEqual(processing['already_prepared'], 1)
            self.assertEqual(processing['notification'], 'disabled')

    def test_failed_list_is_not_retried_within_cycle(self):
        recent = RecentActivities('fake', 20)
        with patch('sync_scan.run_cli', side_effect=RuntimeError('private response')) as listing:
            for _ in range(2):
                with self.assertRaises(RuntimeError):
                    recent()
            listing.assert_called_once()
        with patch('sync_scan.run_cli', return_value=b'{not valid JSON') as listing:
            self.assertEqual(self.run_cycle(), 2)
            listing.assert_called_once()
            status = json.loads((self.state / 'last-run.json').read_text())
            self.assertEqual(status['outcome'], 'failed')
            self.assertNotIn('private response', json.dumps(status))

    def test_empty_inbox_does_not_poll_when_no_pending_jobs(self):
        for path in self.inbox.glob('*.fit'):
            path.unlink()
        with patch('sync_scan.run_cli', side_effect=AssertionError('unexpected API call')):
            self.assertEqual(self.run_cycle(), 0)
            status = json.loads((self.state / 'last-verify.json').read_text())
            self.assertEqual(status['pending'], 0)
            self.assertFalse(status['garmin_list_checked'])

    def test_verify_only_pending_even_when_inbox_empty(self):
        with patch('sync_scan.run_cli', return_value=json.dumps(self.rows[:1]).encode()), patch(
                'sync_scan.download_fit', return_value=fixture()), patch('process_pending.sdk_status', return_value='passed'):
            self.assertEqual(self.run_cycle(), 0)
        for path in self.inbox.glob('*.fit'):
            path.unlink()
        with patch('sync_scan.run_cli', return_value=json.dumps(self.rows[1:]).encode()) as listing, patch(
                'verify_import.download_fit', return_value=b'mismatch') as remote:
            self.assertEqual(self.run_cycle(), 0)
            listing.assert_called_once()
            remote.assert_called_once()
            status = json.loads((self.state / 'last-verify.json').read_text())
            self.assertEqual(status['pending'], 1)
            self.assertEqual(status['verified'], 0)
        # Reintroduce a ready inbox so both consumers require the same failing list.
        path = self.inbox / 'ride.fit'
        path.write_bytes(fixture(virtual=True, shift=3))
        os.utime(path, (1, 1))
        with patch('sync_scan.run_cli', side_effect=RuntimeError('unavailable')) as listing:
            self.assertEqual(self.run_cycle(), 2)
            listing.assert_called_once()
            self.assertEqual(json.loads((self.state / 'last-verify.json').read_text())['outcome'], 'failed')


if __name__ == '__main__':
    unittest.main()
