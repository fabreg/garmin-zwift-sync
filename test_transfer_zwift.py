import argparse
from contextlib import redirect_stderr
import io
import os
from pathlib import Path
import tempfile
import struct
import time
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from test_fitcheck import synthetic_fit, definition
from fitcheck import crc
from transfer_zwift import destination, transfer


class TransferTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = synthetic_fit(58, shift=3, gps=True)

    def put(self, name, data, age=120):
        path = self.root / name
        path.write_bytes(data)
        stamp = time.time() - age
        os.utime(path, (stamp, stamp))
        return path

    def test_dry_run_never_contacts_remote(self):
        original = self.put('ride.fit', self.data)
        self.put('duplicate.fit', self.data)
        self.put('recent.fit', self.data, 1)
        self.put('old.fit', self.data, 3 * 86400)
        self.put('bad.fit', b'incomplete')
        self.put('indoor.fit', synthetic_fit())
        with patch('transfer_zwift.subprocess.run') as run:
            report = transfer(self.root)
        run.assert_not_called()
        self.assertEqual(report, dict(ready=1, waiting=1, invalid=2,
                                      older=1, duplicate=1, empty=0, transfer='dry_run'))
        self.assertEqual(original.read_bytes(), self.data)

    def test_empty_valid_session_is_not_transferred(self):
        payload = definition(0, 18, [(5, 1, 0), (6, 1, 0)]) + bytes([0, 2, 58])
        data = struct.pack('<BBHI4s', 12, 0x20, 0, len(payload), b'.FIT') + payload
        self.put('empty.fit', data + struct.pack('<H', crc(data)))
        self.put('corrupt.fit', b'incomplete')
        self.put('ride.fit', self.data)
        report = transfer(self.root)
        self.assertEqual((report['empty'], report['invalid'], report['ready']), (1, 1, 1))

    def test_live_recording_is_never_transferred_even_if_valid_and_old(self):
        self.put('inProgressActivity.fit', self.data, 3600)
        with patch('transfer_zwift.subprocess.run') as run:
            report = transfer(self.root, 'user@server:inbox/', send=True)
        run.assert_not_called()
        self.assertEqual(report['waiting'], 1)
        self.assertEqual(report['ready'], 0)
        self.assertEqual(report['transfer'], 'nothing_to_send')

    def test_send_uses_private_content_addressed_staging(self):
        original = self.put('private-name.fit', self.data)
        remote = 'user@server:zwift-inbox/'
        def run(args, **kwargs):
            self.assertEqual(args[:4], ['rsync', '-rp', '--ignore-existing', '-e'])
            self.assertIn('BatchMode=yes', args[4])
            self.assertIn('StrictHostKeyChecking=yes', args[4])
            self.assertEqual(args[-1], remote)
            files = list(Path(args[-2]).glob('*.fit'))
            self.assertEqual(len(files), 1)
            self.assertEqual(len(files[0].stem), 64)
            self.assertEqual(files[0].read_bytes(), self.data)
            self.assertEqual(files[0].stat().st_mode & 0o777, 0o600)
            return SimpleNamespace(returncode=0)
        with patch('transfer_zwift.subprocess.run', side_effect=run):
            self.assertEqual(transfer(self.root, remote, send=True)['transfer'], 'completed')
        self.assertTrue(original.exists())

    def test_failed_transfer_is_not_success(self):
        self.put('ride.fit', self.data)
        result = SimpleNamespace(returncode=23, stderr=b'private path\n')
        output = io.StringIO()
        with patch('transfer_zwift.subprocess.run', return_value=result), redirect_stderr(output):
            report = transfer(self.root, 'user@server:inbox/', send=True)
            self.assertEqual(report['transfer'], 'failed')
            self.assertEqual(report['rsync_exit_code'], 23)
            self.assertEqual(output.getvalue(), '')
            transfer(self.root, 'user@server:inbox/', send=True, diagnostics=True)
            self.assertEqual(output.getvalue(), 'private path\n')

    def test_empty_inbox_does_not_connect(self):
        with patch('transfer_zwift.subprocess.run') as run:
            self.assertEqual(transfer(self.root, 'user@server:inbox/', send=True)['transfer'], 'nothing_to_send')
        run.assert_not_called()

    def test_reject_unsafe_destinations(self):
        for value in ('-user@server:inbox/', 'u@host:../inbox/', 'u@host:/',
                      'u@host:inbox;command/', 'u@host:inbox space/', 'u@host:-inbox/'):
            with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError):
                destination(value)

    def test_ignore_symlink(self):
        original = self.put('ride.fit', self.data)
        (self.root / 'link.fit').symlink_to(original)
        self.assertEqual(transfer(self.root)['invalid'], 1)


if __name__ == '__main__':
    unittest.main()
