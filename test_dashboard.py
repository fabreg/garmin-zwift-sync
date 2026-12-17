import importlib.util
import json
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch


@unittest.skipUnless(importlib.util.find_spec('flask'), 'Optional Flask dependency not installed')
class DashboardTests(unittest.TestCase):
    def setUp(self):
        from dashboard import create_app
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.client = create_app(self.root).test_client()

    def test_empty_state_does_not_create_database(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Waiting for the first run', response.data)
        self.assertFalse((self.root / 'jobs.sqlite3').exists())

    def test_reads_jobs_without_exposing_hashes(self):
        db = self.root / 'jobs.sqlite3'
        conn = sqlite3.connect(db)
        try:
            conn.execute('CREATE TABLE jobs (garmin TEXT, zwift TEXT, version TEXT, status TEXT, output TEXT, report TEXT)')
            data = {'zwift_distance_m': 44830, 'zwift_ascent_m': 238,
                    'garmin_timer_seconds': 5703, 'route_coverage': .9781}
            conn.executemany('INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?)', [
                ('private-garmin', 'private-zwift', '1', 'prepared', 'private-output', json.dumps(data)),
                ('other-garmin', 'other-zwift', '1', 'refused', None, None)])
            conn.commit()
        finally:
            conn.close()
        before = db.read_bytes()
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'44.83 km', response.data)
        self.assertIn(b'238 m', response.data)
        self.assertIn(b'97.8%', response.data)
        self.assertIn(b'1h 35m 03s', response.data)
        self.assertIn(b'Refused', response.data)
        self.assertIn(b'SDK not recorded', response.data)
        self.assertIn(b'Not uploaded', response.data)
        self.assertNotIn(b'private-', response.data)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertIn("default-src 'none'", response.headers['Content-Security-Policy'])
        self.assertEqual(db.read_bytes(), before)
        self.assertEqual(self.client.post('/').status_code, 405)

    def test_last_scan_is_read_only_and_not_live(self):
        status = self.root / 'last-run.json'
        status.write_text(json.dumps({'completed_at': '2026-01-02T03:04:00+00:00',
                                      'outcome': 'completed', 'garmin_list_checked': True,
                                      'zwift_ready': 1, 'zwift_waiting': 2, 'zwift_invalid': 0, 'zwift_empty': 3,
                                      'downloaded_or_cached': 1, 'private': 'secret'}))
        before = status.read_bytes()
        response = self.client.get('/')
        self.assertIn(b'2026-01-02 03:04 UTC', response.data)
        self.assertIn(b'List retrieved', response.data)
        self.assertIn(b'2 waiting', response.data)
        self.assertIn(b'3 empty', response.data)
        self.assertNotIn(b'secret', response.data)
        self.assertEqual(status.read_bytes(), before)
        self.assertFalse((self.root / 'jobs.sqlite3').exists())

    def test_corrupt_state_is_generic_error(self):
        (self.root / 'jobs.sqlite3').write_bytes(b'broken')
        response = self.client.get('/')
        self.assertEqual(response.status_code, 503)
        self.assertIn(b'Local state unavailable', response.data)
        self.assertNotIn(str(self.root).encode(), response.data)

    def test_verified_download_is_opt_in(self):
        from dashboard import create_app
        data = b'synthetic fixture, not a real activity'
        digest = hashlib.sha256(data).hexdigest()
        folder = self.root / 'output'
        folder.mkdir()
        path = folder / (digest + '.fit')
        path.write_bytes(data)
        conn = sqlite3.connect(self.root / 'jobs.sqlite3')
        with conn:
            conn.execute('CREATE TABLE jobs (garmin TEXT, zwift TEXT, version TEXT, status TEXT, output TEXT, report TEXT)')
            for status, sdk, output in [('prepared', 'passed', digest),
                                        ('prepared', 'failed', digest),
                                        ('refused', 'passed', digest),
                                        ('prepared', 'passed', '../bad')]:
                conn.execute('INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?)',
                             ('g', 'z', '2', status, output, json.dumps({
                                 'sdk_validation': sdk, 'activity_start_utc': '2026-01-02T03:04:00+00:00'})))
        conn.close()
        disabled = create_app(self.root, enable_downloads=False).test_client()
        self.assertEqual(disabled.get('/download/1').status_code, 404)
        self.assertNotIn(b'Download FIT', disabled.get('/').data)
        client = create_app(self.root, enable_downloads=True).test_client()
        page = client.get('/')
        self.assertEqual(page.data.count(b'Download FIT'), 1)
        self.assertNotIn(digest.encode(), page.data)
        response = client.get('/download/1')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, data)
        self.assertIn('attachment', response.headers['Content-Disposition'])
        self.assertIn('garmin-zwift-2026-01-02-1.fit', response.headers['Content-Disposition'])
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        response.close()
        for job in (2, 3, 4, 5, 2**64):
            self.assertEqual(client.get(f'/download/{job}').status_code, 404)
        self.assertEqual(client.get('/download/1', headers={'Host': 'evil.example'}).status_code, 400)
        path.write_bytes(b'tampered')
        self.assertEqual(client.get('/download/1').status_code, 404)
        path.unlink()
        other = self.root / 'outside.fit'
        other.write_bytes(data)
        path.symlink_to(other)
        self.assertEqual(client.get('/download/1').status_code, 404)

    def test_timezone_and_private_proxy(self):
        from dashboard import create_app
        (self.root / 'last-run.json').write_text(json.dumps({
            'completed_at': '2026-07-02T03:04:00+00:00', 'outcome': 'completed'}))
        with patch.dict('os.environ', {'GZS_DASHBOARD_TIMEZONE': 'Europe/Rome',
                                        'GZS_DASHBOARD_PROXY_HOST': 'test.example.ts.net:8443'}):
            client = create_app(self.root).test_client()
            self.assertIn(b'2026-07-02 05:04 CEST', client.get('/').data)
            host = {'Host': 'test.example.ts.net:8443'}
            self.assertEqual(client.get('/', headers=host).status_code, 403)
            self.assertEqual(client.get('/', headers={**host, 'Tailscale-User-Login': 'test@example.invalid'}).status_code, 200)
            self.assertEqual(client.get('/', headers={'Host': 'evil.ts.net', 'Tailscale-User-Login': 'test@example.invalid'}).status_code, 400)

    def test_remote_verification_is_historical_and_private(self):
        digest = 'a' * 64
        with sqlite3.connect(self.root / 'jobs.sqlite3') as conn:
            conn.execute('CREATE TABLE jobs (garmin TEXT, zwift TEXT, version TEXT, status TEXT, output TEXT, report TEXT)')
            conn.execute('INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?)', ('g', 'z', '2', 'prepared', digest, json.dumps({
                'remote_verification': {'sha256': digest, 'activity_id': 123456789, 'verified_at': '2026-01-02T03:04:00+00:00'}})))
        page = self.client.get('/').data
        self.assertIn(b'SHA-256 verified 2026-01-02 03:04 UTC', page)
        self.assertNotIn(digest.encode(), page)
        self.assertNotIn(b'123456789', page)

    def test_operational_status_groups_and_low_disk(self):
        from dashboard import create_app
        from collections import namedtuple
        stamp = '2026-01-02T03:04:00+00:00'
        (self.root / 'last-run.json').write_text(json.dumps({
            'completed_at': stamp, 'outcome': 'issues', 'notification': 'failed',
            'health_notification': 'sent'}))
        (self.root / 'last-verify.json').write_text(json.dumps({
            'completed_at': stamp, 'outcome': 'completed', 'verified': 1,
            'pending': 1, 'downloads': 1, 'errors': 0, 'notification': 'sent',
            'health_notification': 'quiet', 'private': 'private-id'}))
        with sqlite3.connect(self.root / 'jobs.sqlite3') as conn:
            conn.execute('CREATE TABLE jobs (garmin TEXT, zwift TEXT, version TEXT, status TEXT, output TEXT, report TEXT)')
            for digest, data in [('a'*64, {'sdk_validation': 'passed'}),
                                 ('b'*64, {'sdk_validation': 'passed', 'remote_verification': {
                                     'sha256': 'b'*64, 'verified_at': stamp, 'activity_id': 123}}),
                                 ('c'*64, {'sdk_validation': 'failed'})]:
                conn.execute('INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?)',
                             ('g', 'z', '2', 'prepared', digest, json.dumps(data)))
        usage = namedtuple('Usage', 'total used free')(10**10, 10**10-100, 100)
        client = create_app(self.root, enable_downloads=True).test_client()
        with patch('dashboard.shutil.disk_usage', return_value=usage):
            data = client.get('/').data
        for value in (b'Last import verification', b'Awaiting exact match', b'Telegram: failed',
                      b'Telegram: sent', b'Low disk space', b'Ready for review',
                      b'Historically verified', b'Other jobs', b'Download backup'):
            self.assertIn(value, data)
        self.assertEqual(data.count(b'Download FIT'), 1)
        self.assertNotIn(b'private-id', data)
        self.assertNotIn(b'b'*64, data)

    def test_local_stylesheet(self):
        response = self.client.get('/dashboard_static/style.css')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'prefers-color-scheme', response.data)
        response.close()


if __name__ == '__main__':
    unittest.main()
