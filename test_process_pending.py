from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from process_pending import process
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
            first = process(report, root)
            self.assertEqual(first['prepared'], 1)
            with patch('process_pending.merge', side_effect=AssertionError('unexpected merge')):
                self.assertEqual(process(report, root)['already_prepared'], 1)
            self.assertEqual(g.read_bytes(), a)
            self.assertEqual(z.read_bytes(), b)
            self.assertEqual(len(list((root / 'output').glob('*.fit'))), 1)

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
