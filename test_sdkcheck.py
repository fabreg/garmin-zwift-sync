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


if __name__ == '__main__':
    unittest.main()
