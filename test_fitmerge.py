import random
import struct
import unittest

from fitcheck import crc, match, read_fit
from fitraw import decode, encode
from fitmerge import merge
from test_fitcheck import definition


def fixture(virtual=False, shift=0, laps=1, truncated=False, developer=True):
    rng = random.Random(7)
    body = definition(0, 0, [(0, 1, 0), (1, 2, 132)])
    body += b'\x00' + struct.pack('<BH', 4, 260 if virtual else 1)
    fields = [(253, 4, 134), (7, 2, 132), (4, 1, 2), (3, 1, 2),
              (5, 4, 134), (6, 2, 132)]
    if virtual:
        fields += [(0, 4, 133), (1, 4, 133), (2, 2, 132)]
    elif developer:
        fields += [(200, 3, 13)]
    d = bytearray(definition(1, 20, fields))
    if not virtual and developer:
        d[0] |= 32
        d += bytes([1, 7, 2, 0])
    body += d
    for i in range(150):
        body += b'\x01' + struct.pack('<IHBBIH', 1000000+i+shift,
                                    rng.randrange(50,350), rng.randrange(50,110),
                                    130 if not virtual else 0, i*100, 1500)
        if virtual:
            coordinate = 0x7fffffff if truncated and i < 20 else 10000+i
            body += struct.pack('<iiH', coordinate, 20000+i, 2500+i)
        elif developer:
            body += b'\x9a\xbc\xde\x42\x00'
    sf = [(5, 1, 0), (6, 1, 0), (8, 4, 134), (9, 4, 134),
          (15, 2, 132), (22, 2, 132), (23, 2, 132), (24, 1, 2),
          (26, 2, 132)]
    body += definition(2, 18, sf) + b'\x02' + struct.pack(
        '<BBIIHHHBH', 2, 58 if virtual else 6, 150000, 14900,
        1500, 30 if virtual else 65535, 20 if virtual else 65535,
        0 if virtual else 33, laps)
    for _ in range(laps):
        body += definition(3, 19, [(9, 4, 134)]) + b'\x03' + struct.pack('<I',14900)
    head = struct.pack('<BBHI4s',12,0x20,0,len(body),b'.FIT')
    raw = head + body
    return raw + struct.pack('<H',crc(raw))


def alignment(a,b):
    def parsed(data):
        rows = read_fit(data)
        return ([v for n,v in rows if n == 18][0],
                [v for n,v in rows if n == 20])
    return match(parsed(a),parsed(b))


class MergeTests(unittest.TestCase):
    def test_roundtrip_preserves_message_bytes(self):
        data = fixture()
        head, messages = decode(data)
        self.assertEqual(decode(encode(head,messages)), (head,messages))

    def test_merge_preserves_native_and_adds_virtual(self):
        a,b = fixture(),fixture(virtual=True,shift=3)
        out,report = merge(a,b,alignment(a,b))
        self.assertEqual(crc(out),0)
        self.assertEqual(report['gps_points'],150)
        _, original = decode(a)
        _, merged = decode(out)
        self.assertEqual(len(original),len(merged))
        for old,new in zip(original,merged):
            self.assertEqual(old.developer,new.developer)
            if old.definition.number == 20:
                self.assertEqual(old.raw(200),new.raw(200))
                self.assertEqual(new.integer(3),130)
                self.assertEqual(new.integer(7),old.integer(7))
                self.assertIsNotNone(new.integer(0))
            if old.definition.number == 18:
                self.assertEqual(new.integer(24),33)
                self.assertEqual(new.integer(6),58)
                self.assertEqual(new.integer(22),30)
                self.assertEqual(new.integer(9),14900)
                self.assertEqual(new.integer(38),10149)
                self.assertEqual(new.integer(39),20149)
                self.assertEqual(new.integer(29),10149)
                self.assertEqual(new.integer(31),10000)
            if old.definition.number == 19:
                self.assertEqual(new.integer(39),58)
                self.assertEqual(new.integer(27),10149)
                self.assertEqual(new.integer(28),20149)
                self.assertEqual(new.integer(29),10000)
                self.assertEqual(new.integer(30),20000)

    def test_refuse_multiple_laps(self):
        a,b = fixture(laps=2),fixture(virtual=True)
        with self.assertRaises(ValueError):
            merge(a,b,alignment(a,b))

    def test_refuse_incomplete_route(self):
        a,b = fixture(),fixture(virtual=True,truncated=True)
        with self.assertRaisesRegex(ValueError,'coverage'):
            merge(a,b,alignment(a,b))

    def test_refuse_forged_alignment(self):
        a,b = fixture(),fixture(virtual=True,shift=3)
        with self.assertRaises(ValueError):
            merge(a,b,{'candidate': True,'zwift_minus_garmin_seconds': 4})


if __name__ == '__main__':
    unittest.main()
