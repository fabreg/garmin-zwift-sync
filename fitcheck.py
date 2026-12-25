"""Read-only inspection of a restricted subset of FIT activity files."""
import argparse
import json
import math
from pathlib import Path


def _crc_entry(value):
    for _ in range(8):
        value = (value >> 1) ^ (0xA001 if value & 1 else 0)
    return value


_CRC_TABLE = tuple(_crc_entry(value) for value in range(256))
_WIDTHS = {0: 1, 1: 1, 2: 1, 3: 2, 4: 2, 5: 4, 6: 4}


def crc(data):
    # Same reflected FIT CRC-16, with one table lookup per byte.
    value = 0
    table = _CRC_TABLE
    for byte in data:
        value = (value >> 8) ^ table[(value ^ byte) & 255]
    return value


def read_fit(data):
    if len(data) < 14 or data[0] not in (12, 14) or data[8:12] != b'.FIT':
        raise ValueError('Invalid FIT header')
    header = data[0]
    end = header + int.from_bytes(data[4:8], 'little')
    if end + 2 != len(data) or crc(data) != 0:
        raise ValueError('Invalid FIT length or CRC')
    if header == 14 and data[12:14] != b'\0\0' and crc(data[:14]):
        raise ValueError('Invalid FIT header CRC')
    pos = header
    definitions = {}
    messages = []

    def take(count):
        nonlocal pos
        if pos + count > end:
            raise ValueError('Truncated FIT message')
        result = data[pos:pos + count]
        pos += count
        return result

    while pos < end:
        flag = take(1)[0]
        if flag & 0x80:
            raise ValueError('Compressed timestamps not supported yet')
        local = flag & 15
        if flag & 64:
            reserved, architecture = take(2)
            if reserved or architecture not in (0, 1):
                raise ValueError('Invalid FIT definition')
            order = 'big' if architecture else 'little'
            number = int.from_bytes(take(2), order)
            fields = [tuple(take(3)) for _ in range(take(1)[0])]
            developer = [tuple(take(3)) for _ in range(take(1)[0])] if flag & 32 else []
            if any(size == 0 for _, size, _ in fields + developer):
                raise ValueError('Empty FIT field')
            definitions[local] = number, order, fields, developer
        else:
            if local not in definitions:
                raise ValueError('Missing FIT definition')
            number, order, fields, developer = definitions[local]
            values = {}
            for field, size, kind in fields:
                raw = take(size)
                base = kind & 31
                if _WIDTHS.get(base) == size:
                    signed = base in (1, 3, 5)
                    value = int.from_bytes(raw, order, signed=signed)
                    invalid = (1 << (size * 8 - int(signed))) - 1
                    if value != invalid:
                        values[field] = value
            take(sum(size for _, size, _ in developer))
            messages.append((number, values))
    return messages


def activity(path):
    return activity_rows(read_fit(Path(path).read_bytes()))


def activity_rows(rows):
    sessions = [v for n, v in rows if n == 18]
    records = [v for n, v in rows if n == 20 and 253 in v]
    if len(sessions) != 1 or not records:
        raise ValueError('Expected one session and timestamped records')
    session = sessions[0]
    if session.get(5) != 2:
        raise ValueError('Expected cycling activity')
    stamps = [r[253] for r in records]
    if any(b <= a for a, b in zip(stamps, stamps[1:])):
        raise ValueError('Non-increasing record timestamps')
    return session, records


def summary(session, records):
    return {'records': len(records), 'sub_sport': session.get(6),
            'distance_km': session[9] / 100000 if 9 in session else None,
            'timer_seconds': session[8] / 1000 if 8 in session else None,
            'ascent_m': session.get(22), 'average_power_w': session.get(20),
            'average_hr_bpm': session.get(16) or None,
            'aerobic_te': session[24] / 10 if 24 in session else None,
            'valid_hr_records': sum(0 < r.get(3, 0) < 255 for r in records),
            'gps_records': sum(0 in r and 1 in r for r in records)}


def correlation(pairs):
    if len(pairs) < 60:
        return -1.0
    x, y = zip(*pairs)
    mx, my = sum(x)/len(x), sum(y)/len(y)
    a, b = [v-mx for v in x], [v-my for v in y]
    den = math.sqrt(sum(v*v for v in a)*sum(v*v for v in b))
    return sum(i*j for i,j in zip(a,b))/den if den else -1.0


def match(edge, zwift):
    es, er = edge
    zs, zr = zwift
    if es.get(6) != 6 or zs.get(6) != 58:
        raise ValueError('Expected indoor Garmin and virtual Zwift cycling')
    if any(0 in r and 1 in r for r in er) or not any(0 in r and 1 in r for r in zr):
        raise ValueError('Unexpected GPS data for source roles')
    z = {r[253]: r for r in zr}
    candidates = []
    for offset in range(-30, 31):
        overlap = [(r, z[r[253]+offset]) for r in er if r[253]+offset in z]
        p = [(a[7], b[7]) for a,b in overlap if 7 in a and 7 in b]
        c = [(a[4], b[4]) for a,b in overlap if 4 in a and 4 in b]
        pc, cc = correlation(p), correlation(c)
        candidates.append(((pc+cc)/2, offset, len(overlap), pc, cc))
    candidates.sort(reverse=True)
    score, offset, count, pc, cc = candidates[0]
    coverage = count / max(len(er), len(zr))
    margin = score - candidates[1][0]
    distinct_margin = min((score - s for s, o, *_ in candidates[1:] if abs(o - offset) > 1), default=0.0)
    # Allow a tight tie strictly with an adjacent (+/-1s) sample (e.g. sub-second
    # channel lag between power and cadence) when alignment is strong and all
    # non-adjacent offsets drop off sharply.
    unique_peak = margin >= .005 or (
        coverage >= .95 and pc >= .9 and cc >= .85 and distinct_margin >= .02
    )
    return {'candidate': coverage >= .85 and pc >= .8 and cc >= .8 and unique_peak,
            'zwift_minus_garmin_seconds': offset, 'overlap': count,
            'coverage': round(coverage, 4), 'power_correlation': round(pc, 4),
            'cadence_correlation': round(cc, 4), 'score_margin': round(margin, 4),
            'distinct_score_margin': round(distinct_margin, 4)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('garmin', type=Path)
    parser.add_argument('zwift', type=Path)
    args = parser.parse_args()
    try:
        edge, zwift = activity(args.garmin), activity(args.zwift)
        result = match(edge, zwift)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps({'garmin': summary(*edge), 'zwift': summary(*zwift), 'match': result}, indent=2))
    return 0 if result['candidate'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
