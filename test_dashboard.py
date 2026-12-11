import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest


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
                                      'zwift_ready': 1, 'zwift_waiting': 2, 'zwift_invalid': 0,
                                      'downloaded_or_cached': 1, 'private': 'secret'}))
        before = status.read_bytes()
        response = self.client.get('/')
        self.assertIn(b'2026-01-02 03:04 UTC', response.data)
        self.assertIn(b'List retrieved', response.data)
        self.assertIn(b'2 waiting', response.data)
        self.assertNotIn(b'secret', response.data)
        self.assertEqual(status.read_bytes(), before)
        self.assertFalse((self.root / 'jobs.sqlite3').exists())

    def test_corrupt_state_is_generic_error(self):
        (self.root / 'jobs.sqlite3').write_bytes(b'broken')
        response = self.client.get('/')
        self.assertEqual(response.status_code, 503)
        self.assertIn(b'Local state unavailable', response.data)
        self.assertNotIn(str(self.root).encode(), response.data)

    def test_local_stylesheet(self):
        response = self.client.get('/dashboard_static/style.css')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'prefers-color-scheme', response.data)
        response.close()


if __name__ == '__main__':
    unittest.main()
