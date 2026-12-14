import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from outdoor import candidates, outdoor_summary, prepare
from test_fitcheck import synthetic_fit


class OutdoorTests(unittest.TestCase):
    def test_metadata_filter(self):
        rows = [{'activityId': i, 'activityType': {'typeKey': kind}}
                for i, kind in enumerate(('cycling', 'gravel_cycling', 'indoor_cycling', 'virtual_ride', 'running'), 1)]
        self.assertEqual(list(candidates(rows)), [(1, 'cycling'), (2, 'gravel_cycling')])

    def test_original_and_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)
            data = synthetic_fit(46, gps=True)
            rows = [{'activityId': 12, 'activityType': {'typeKey': 'gravel_cycling'}}]
            with patch('outdoor.run_cli', return_value=json.dumps(rows).encode()), patch(
                    'outdoor.download_fit', return_value=data) as get:
                self.assertEqual(prepare(state, 'fake')['prepared'], 1)
                self.assertEqual(prepare(state, 'fake')['cached'], 1)
                get.assert_called_once()
            self.assertEqual(next((state / 'outdoor').glob('*.fit')).read_bytes(), data)

    def test_reject_virtual_and_no_gps(self):
        for data in (synthetic_fit(58, gps=True), synthetic_fit(46, gps=False)):
            with self.assertRaises(ValueError):
                outdoor_summary(data)


if __name__ == '__main__':
    unittest.main()
