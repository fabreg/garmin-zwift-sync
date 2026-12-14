import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from sync_scan import extract_fit, recent_indoor_ids, scan, store_original, possible_overlap
from test_fitcheck import synthetic_fit


def zipped(data, name='ride.fit', extra=False):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr(name, data)
        if extra:
            archive.writestr('other.fit', data)
    return buffer.getvalue()


class ScanTests(unittest.TestCase):
    def test_strict_filter(self):
        rows = [{'activityId': 1, 'activityType': {'typeKey': 'indoor_cycling'}},
                {'activityId': 2, 'activityType': {'typeKey': 'cycling'}},
                {'activityId': 3, 'activityType': {'typeKey': 'virtual_ride'}},
                {'activityId': True, 'activityType': {'typeKey': 'indoor_cycling'}}]
        self.assertEqual(recent_indoor_ids(rows), [1])

    def test_reject_unknown_list_shape(self):
        with self.assertRaises(ValueError):
            recent_indoor_ids({'activities': []})

    def test_zip_no_path_extraction(self):
        data = synthetic_fit()
        self.assertEqual(extract_fit(zipped(data, '../../ride.fit')), data)

    def test_zip_ambiguous(self):
        with self.assertRaises(ValueError):
            extract_fit(zipped(synthetic_fit(), extra=True))

    def test_overlap_filter(self):
        edge = ({}, [{253: 100}, {253: 200}])
        self.assertTrue(possible_overlap(edge, ({}, [{253: 230}, {253: 350}])))
        self.assertFalse(possible_overlap(edge, ({}, [{253: 231}, {253: 350}])))
        self.assertFalse(possible_overlap(edge, ({}, [{253: 1}, {253: 69}])))

    def test_backup_idempotent(self):
        with tempfile.TemporaryDirectory() as folder:
            data = synthetic_fit()
            path = store_original(Path(folder), data)
            self.assertEqual(store_original(Path(folder), data), path)
            self.assertEqual(path.read_bytes(), data)

    def test_recent_inbox_file_waits_without_api_call(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'ride.fit').write_bytes(synthetic_fit(58, shift=3, gps=True))
            with patch('sync_scan.run_cli', side_effect=AssertionError('unexpected API call')):
                report = scan('fake', root, root / 'state')
            self.assertEqual(report['zwift_waiting'], 1)
            self.assertFalse(report['garmin_list_checked'])

    def test_empty_virtual_session_is_not_invalid(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / 'empty.fit'
            path.write_bytes(b'placeholder')
            os.utime(path, (1, 1))
            (root / 'broken.fit').write_bytes(b'bad')
            os.utime(root / 'broken.fit', (1, 1))
            def decode(data):
                if data == b'placeholder':
                    return [(18, {5: 2, 6: 58})]
                raise ValueError('invalid')
            with patch('sync_scan.read_fit', side_effect=decode), patch('sync_scan.run_cli', side_effect=AssertionError('unexpected API call')):
                result = scan('fake', root, root / 'state')
            self.assertEqual(result['zwift_empty'], 1)
            self.assertEqual(result['zwift_invalid'], 1)
            self.assertEqual(result['zwift_ready'], 0)

    def test_scan_download_once_and_match(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            zwift = root / 'inbox'
            zwift.mkdir()
            path = zwift / 'ride.fit'
            path.write_bytes(synthetic_fit(58, shift=3, gps=True))
            os.utime(path, (1, 1))
            rows = [{'activityId': 10, 'activityType': {'typeKey': 'indoor_cycling'}},
                    {'activityId': 11, 'activityType': {'typeKey': 'cycling'}}]
            def cli(exe, *args):
                if args[0] == 'activities':
                    return json.dumps(rows).encode()
                self.assertEqual(args[:3], ('activity-download', '10', '-o'))
                Path(args[3]).write_bytes(zipped(synthetic_fit()))
                return b''
            with patch('sync_scan.run_cli', side_effect=cli) as call:
                first = scan('fake', zwift, root / 'state')
                with patch('sync_scan.match', side_effect=AssertionError('unexpected repeat match')):
                    second = scan('fake', zwift, root / 'state')
                self.assertEqual(len(first['matches']), 1)
                self.assertTrue(first['garmin_list_checked'])
                self.assertEqual(first['zwift_ready'], 1)
                self.assertEqual(first, second)
                self.assertEqual(call.call_count, 3)
                # A new potential match must be considered even with a cached result.
                other = zwift / 'other.fit'
                other.write_bytes(synthetic_fit(58, shift=4, gps=True))
                os.utime(other, (1, 1))
                self.assertEqual(scan('fake', zwift, root / 'state')['matches'], [])
                # Cached source integrity is checked before cached results are reused.
                original = next((root / 'state' / 'garmin').glob('*.fit'))
                original.write_bytes(b'changed')
                report = scan('fake', zwift, root / 'state')
                self.assertEqual(report['matches'], [])
                self.assertEqual(report['garmin_errors'], 1)


if __name__ == '__main__':
    unittest.main()
