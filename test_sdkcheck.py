import importlib.util
import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest

from fitmerge import merge
from sdkcheck import compare, load, sdk_bytes
from fitcheck import crc
from test_fitmerge import fixture, alignment


def optional_crc_fixture():
    data = fixture(virtual=True, shift=3)
    head = bytes([14]) + data[1:12]
    body = head + b'\x00\x00' + data[12:-2]
    return body + crc(body).to_bytes(2, 'little')


class ComparisonTests(unittest.TestCase):
    def test_optional_header_crc_normalization_preserves_records(self):
        data = optional_crc_fixture()
        normalized = sdk_bytes(data)
        self.assertEqual(normalized[14:-2], data[14:-2])
        self.assertEqual(crc(normalized), 0)
        self.assertEqual(crc(normalized[:14]), 0)
        self.assertEqual(sdk_bytes(normalized), normalized)

    def test_optional_header_crc_does_not_hide_corruption(self):
        data = bytearray(optional_crc_fixture())
        data[20] ^= 1
        with self.assertRaisesRegex(ValueError, 'original FIT file CRC'):
            sdk_bytes(bytes(data))

    @unittest.skipUnless(importlib.util.find_spec('garmin_fit_sdk'), 'Optional Garmin SDK not installed')
    def test_sdk_accepts_optional_header_crc(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'zwift.fit'
            data = optional_crc_fixture()
            path.write_bytes(data)
            session, records = load(path)
            self.assertEqual(session['sub_sport'], 58)
            self.assertEqual(len(records), 150)
            self.assertEqual(path.read_bytes(), data)

    def test_detects_changed_native_power(self):
        edge = ({'sport': 2, 'sub_sport': 6}, [{'power': 123}])
        virtual = ({'sub_sport': 58, 'total_distance': 100,
                    'total_ascent': 0, 'total_descent': 0},
                   [{'position_lat': 1, 'position_long': 2}])
        merged = ({'sport': 2, 'sub_sport': 58, 'total_distance': 100,
                   'total_ascent': 0, 'total_descent': 0},
                  [{'power': 124, 'position_lat': 1, 'position_long': 2}])
        result = compare(edge, virtual, merged)
        self.assertFalse(result['ok'])
        self.assertIn('native record stream: power', result['failures'])

    def test_accepts_garmin_distance_when_greater(self):
        edge = ({'sport': 2, 'sub_sport': 6, 'total_distance': 180}, [{'power': 123, 'distance': 180}])
        virtual = ({'sub_sport': 58, 'total_distance': 100,
                    'total_ascent': 10, 'total_descent': 5},
                   [{'position_lat': 1, 'position_long': 2, 'distance': 100}])
        merged = ({'sport': 2, 'sub_sport': 58, 'total_distance': 180,
                   'total_ascent': 10, 'total_descent': 5},
                  [{'power': 123, 'distance': 180, 'position_lat': 1, 'position_long': 2}])
        result = compare(edge, virtual, merged)
        self.assertTrue(result['ok'], result['failures'])

    def test_rejects_smaller_distance_when_garmin_is_greater(self):
        edge = ({'sport': 2, 'sub_sport': 6, 'total_distance': 180}, [{'power': 123, 'distance': 180}])
        virtual = ({'sub_sport': 58, 'total_distance': 100,
                    'total_ascent': 10, 'total_descent': 5},
                   [{'position_lat': 1, 'position_long': 2, 'distance': 100}])
        merged = ({'sport': 2, 'sub_sport': 58, 'total_distance': 100,
                   'total_ascent': 10, 'total_descent': 5},
                  [{'power': 123, 'distance': 100, 'position_lat': 1, 'position_long': 2}])
        result = compare(edge, virtual, merged)
        self.assertFalse(result['ok'])
        self.assertIn('merged session: total_distance', result['failures'])
        self.assertIn('native record stream: distance', result['failures'])

    @unittest.skipUnless(importlib.util.find_spec('garmin_fit_sdk'), 'Optional Garmin SDK not installed')
    def test_sdk_decodes_synthetic_merge(self):
        a = fixture(developer=False)
        b = fixture(virtual=True, shift=3)
        output, _ = merge(a, b, alignment(a, b))
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / f'{i}.fit' for i in range(3)]
            for path, data in zip(paths, (a, b, output)):
                path.write_bytes(data)
            result = compare(*(load(path) for path in paths))
            self.assertTrue(result['ok'], result['failures'])

    @unittest.skipUnless(importlib.util.find_spec('garmin_fit_sdk'), 'Optional Garmin SDK not installed')
    def test_sdk_decodes_two_laps(self):
        from garmin_fit_sdk import Decoder, Stream
        a = fixture(laps=2, exact_laps=True, developer=False)
        b = fixture(virtual=True, shift=3, descent=0)
        output, _ = merge(a,b,alignment(a,b))
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / f'{i}.fit' for i in range(3)]
            for path,data in zip(paths,(a,b,output)):
                path.write_bytes(data)
            result = compare(*(load(path) for path in paths))
            self.assertTrue(result['ok'],result['failures'])
            messages, errors = Decoder(Stream.from_file(str(paths[2]))).read(
                apply_scale_and_offset=False, convert_datetimes_to_dates=False,
                convert_types_to_strings=False, expand_sub_fields=False,
                expand_components=False, merge_heart_rates=False)
            self.assertFalse(errors)
            laps = messages['lap_mesgs']
            self.assertEqual([lap['total_distance'] for lap in laps],[7500,7400])
            self.assertEqual([lap['avg_heart_rate'] for lap in laps],[120,140])
            self.assertEqual([lap['avg_power'] for lap in laps],[130,170])
            self.assertEqual([lap['total_ascent'] for lap in laps],[15,15])
            self.assertEqual([lap['sub_sport'] for lap in laps],[58,58])

    @unittest.skipUnless(importlib.util.find_spec('garmin_fit_sdk'), 'Optional Garmin SDK not installed')
    def test_release_quick_start_local_pair(self):
        # Exercise the documented entry point, including real SDK validation,
        # immutable sources and idempotent second invocation. No account data.
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            garmin, zwift = root / 'garmin.fit', root / 'zwift.fit'
            a, b = fixture(developer=False), fixture(virtual=True, shift=3)
            garmin.write_bytes(a)
            zwift.write_bytes(b)
            state = root / 'state'
            command = [sys.executable, str(Path(__file__).with_name('process_pending.py')),
                       '--local-pair', str(garmin), str(zwift), '--state-dir', str(state), '--validate-sdk']
            first = subprocess.run(command, capture_output=True, text=True, timeout=30, check=True)
            counts = json.loads(first.stdout)
            self.assertEqual(counts['prepared'], 1)
            self.assertEqual(counts['sdk_failed'], 0)
            output, = (state / 'output').glob('*.fit')
            self.assertEqual(output.stem, hashlib.sha256(output.read_bytes()).hexdigest())
            self.assertEqual((state / 'garmin' / (hashlib.sha256(a).hexdigest()+'.fit')).read_bytes(), a)
            self.assertEqual((state / 'zwift' / (hashlib.sha256(b).hexdigest()+'.fit')).read_bytes(), b)
            self.assertEqual(garmin.read_bytes(), a)
            self.assertEqual(zwift.read_bytes(), b)
            second = subprocess.run(command, capture_output=True, text=True, timeout=30, check=True)
            self.assertEqual(json.loads(second.stdout)['already_prepared'], 1)
            with sqlite3.connect(state / 'jobs.sqlite3') as conn:
                report, = conn.execute('SELECT report FROM jobs').fetchone()
                self.assertEqual(json.loads(report)['sdk_validation'], 'passed')
            self.assertFalse((state / 'last-run.json').exists())
            self.assertFalse((state / 'last-verify.json').exists())


if __name__ == '__main__':
    unittest.main()
