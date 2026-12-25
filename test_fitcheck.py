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

    def test_adjacent_channel_lag_peak_accepted(self):
        # Smooth signals with power aligned at 0s and cadence shifted by 1s
        # reproduce the tight tie between adjacent offsets observed on steady
        # real rides while dropping sharply at non-adjacent offsets.
        rng = random.Random(11)
        n = 400
        def series(base, amp, pull, step):
            value = base
            out = []
            for _ in range(n + 2):
                value = value + (base - value) * pull + rng.uniform(-step, step)
                out.append(max(base - amp, min(base + amp, value)))
            return out
        power = series(220, 90, 0.10, 26)
        cadence = series(85, 18, 0.10, 4.5)
        edge = ({5: 2, 6: 6}, [
            {253: 1000 + i, 7: round(power[i]), 4: round(cadence[i])}
            for i in range(n)
        ])
        zwift = ({5: 2, 6: 58}, [
            {253: 1000 + i, 7: round(power[i]), 4: round(cadence[i + 1]), 0: i, 1: i}
            for i in range(n)
        ])
        result = match(edge, zwift)
        self.assertTrue(result['candidate'], result)
        self.assertIn(result['zwift_minus_garmin_seconds'], (0, -1))
        self.assertLess(result['score_margin'], 0.005)
        self.assertGreaterEqual(result['distinct_score_margin'], 0.02)

    def test_periodic_ambiguous_peaks_rejected(self):
        # Repeating every 10 seconds produces multiple high non-adjacent peaks.
        pattern_p = [150, 260, 200, 180, 300, 170, 240, 190, 280, 160]
        pattern_c = [80, 95, 88, 82, 100, 78, 92, 85, 98, 79]
        n = 200
        edge = ({5: 2, 6: 6}, [
            {253: 1000 + i, 7: pattern_p[i % 10], 4: pattern_c[i % 10]}
            for i in range(n)
        ])
        zwift = ({5: 2, 6: 58}, [
            {253: 1000 + i, 7: pattern_p[i % 10], 4: pattern_c[i % 10], 0: i, 1: i}
            for i in range(n)
        ])
        result = match(edge, zwift)
        self.assertFalse(result['candidate'])

    def test_broad_flat_plateau_rejected(self):
        import math
        # Very slow sine wave creates a wide flat correlation peak beyond +/-1s.
        n = 300
        edge = ({5: 2, 6: 6}, [
            {253: 1000 + i,
             7: round(200 + 80 * math.sin(i / 40)),
             4: round(85 + 15 * math.sin(i / 40))}
            for i in range(n)
        ])
        zwift = ({5: 2, 6: 58}, [
            {253: 1000 + i,
             7: round(200 + 80 * math.sin(i / 40)),
             4: round(85 + 15 * math.sin(i / 40)),
             0: i, 1: i}
            for i in range(n)
        ])
        result = match(edge, zwift)
        self.assertFalse(result['candidate'])


if __name__ == '__main__':
    unittest.main()
