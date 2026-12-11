import random
import struct
import tempfile
import unittest
from pathlib import Path

from fitcheck import activity, crc, match, read_fit


def definition(local, number, fields):
    return bytes([0x40 | local, 0, 0]) + struct.pack('<HB', number, len(fields)) + bytes(v for f in fields for v in f)


def synthetic_fit(subsport=6, shift=0, seed=7, gps=False):
    rng = random.Random(seed)
    record_fields = [(253, 4, 134), (7, 2, 132), (4, 1, 2)]
    if gps:
        record_fields += [(0, 4, 133), (1, 4, 133)]
    payload = definition(0, 20, record_fields)
    for i in range(150):
        payload += b'\x00' + struct.pack('<IHB', 1000000+i+shift, rng.randrange(50, 350), rng.randrange(50, 110))
        if gps:
            payload += struct.pack('<ii', i, i)
    payload += definition(1, 18, [(5, 1, 0), (6, 1, 0)]) + bytes([1, 2, subsport])
    header = struct.pack('<BBHI4s', 12, 0x20, 0, len(payload), b'.FIT')
    data = header + payload
    return data + struct.pack('<H', crc(data))


class FitCheckTests(unittest.TestCase):
    def pair(self, left, right):
        with tempfile.TemporaryDirectory() as folder:
            a, b = Path(folder)/'a.fit', Path(folder)/'b.fit'
            a.write_bytes(left)
            b.write_bytes(right)
            result = match(activity(a), activity(b))
            self.assertEqual(a.read_bytes(), left)
            self.assertEqual(b.read_bytes(), right)
            return result

    def test_crc_matches_reference(self):
        def slow(data):
            value = 0
            for byte in data:
                value ^= byte
                for _ in range(8):
                    value = (value >> 1) ^ (0xA001 if value & 1 else 0)
            return value
        rng = random.Random(42)
        self.assertEqual(crc(b'123456789'), 0xbb3d)
        for data in (b'', bytes(range(256)), rng.randbytes(65536),
                     synthetic_fit(58, gps=True)):
            self.assertEqual(crc(data), slow(data))
            self.assertEqual(crc(bytearray(data)), slow(data))
            self.assertEqual(crc(memoryview(data)), slow(data))

    def test_exact_shift(self):
        result = self.pair(synthetic_fit(), synthetic_fit(58, shift=3, gps=True))
        self.assertTrue(result['candidate'])
        self.assertEqual(result['zwift_minus_garmin_seconds'], 3)

    def test_unrelated_sensor_stream(self):
        self.assertFalse(self.pair(synthetic_fit(), synthetic_fit(58, seed=8, gps=True))['candidate'])

    def test_unrelated_time(self):
        self.assertFalse(self.pair(synthetic_fit(), synthetic_fit(58, shift=3600, gps=True))['candidate'])

    def test_outdoor_rejected(self):
        with self.assertRaises(ValueError):
            self.pair(synthetic_fit(7, gps=True), synthetic_fit(58, gps=True))

    def test_corrupted_crc_rejected(self):
        data = bytearray(synthetic_fit())
        data[30] ^= 1
        with self.assertRaisesRegex(ValueError, 'CRC'):
            read_fit(data)

    def test_truncated_rejected(self):
        with self.assertRaises(ValueError):
            read_fit(synthetic_fit()[:-1])


if __name__ == '__main__':
    unittest.main()
