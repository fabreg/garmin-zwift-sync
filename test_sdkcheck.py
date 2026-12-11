import importlib.util
from pathlib import Path
import tempfile
import unittest

from fitmerge import merge
from sdkcheck import compare, load
from test_fitmerge import fixture, alignment


class ComparisonTests(unittest.TestCase):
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


if __name__ == '__main__':
    unittest.main()
