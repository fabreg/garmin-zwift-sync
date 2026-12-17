"""Independent, optional validation using the official Garmin FIT Python SDK.

Reads three local files. Prints only validation results, never records, GPS or IDs.
"""
import argparse
import json
from pathlib import Path

from fitcheck import crc


NATIVE_SESSION = (
    'total_timer_time', 'total_elapsed_time', 'avg_heart_rate', 'max_heart_rate',
    'avg_power', 'max_power', 'avg_cadence', 'max_cadence', 'normalized_power',
    'total_training_effect', 'total_anaerobic_training_effect',
    'training_load_peak', 'total_calories',
)
NATIVE_RECORD = ('timestamp', 'heart_rate', 'power', 'cadence', 'temperature')
VIRTUAL_TOTALS = ('total_ascent', 'total_descent')


def sdk_bytes(data):
    """Normalize an omitted optional header CRC only after validating the original."""
    if len(data) < 14 or data[0] not in (12, 14) or data[8:12] != b'.FIT':
        raise ValueError('Invalid FIT header')
    if data[0] + int.from_bytes(data[4:8], 'little') + 2 != len(data):
        raise ValueError('Invalid FIT length')
    if crc(data) != 0:
        raise ValueError('Invalid original FIT file CRC')
    if data[0] == 14:
        expected = crc(data[:12]).to_bytes(2, 'little')
        if data[12:14] == b'\x00\x00' and expected != b'\x00\x00':
            # FIT protocol explicitly permits a zero optional header CRC.
            # The Python SDK's check_integrity rejects that representation.
            # Normalize only a memory copy, preserving every data record byte.
            normalized = data[:12] + expected + data[14:-2]
            return normalized + crc(normalized).to_bytes(2, 'little')
        if data[12:14] != expected:
            raise ValueError('Invalid FIT header CRC')
    return data


def load(path):
    from garmin_fit_sdk import Decoder, Stream
    data = sdk_bytes(path.read_bytes())
    if not Decoder(Stream.from_byte_array(bytearray(data))).check_integrity():
        raise ValueError('Official SDK integrity check failed')
    messages, errors = Decoder(Stream.from_byte_array(bytearray(data))).read(
        apply_scale_and_offset=False, convert_datetimes_to_dates=False,
        convert_types_to_strings=False, expand_sub_fields=False,
        expand_components=False, merge_heart_rates=False)
    if errors:
        raise ValueError('Official SDK decode failed (' + type(errors[0]).__name__ + ')')
    sessions = messages.get('session_mesgs', [])
    records = messages.get('record_mesgs', [])
    if len(sessions) != 1 or not records:
        raise ValueError('Expected one session and at least one record')
    return sessions[0], records


def compare(edge, zwift, merged):
    es, er = edge
    zs, zr = zwift
    ms, mr = merged
    failures = []
    checked = 0

    def equal(label, a, b):
        nonlocal checked
        checked += 1
        if a != b:
            failures.append(label)

    equal('Garmin sport', es.get('sport'), 2)
    equal('Garmin source indoor classification', es.get('sub_sport'), 6)
    equal('Zwift source virtual classification', zs.get('sub_sport'), 58)
    equal('Merged cycling sport', ms.get('sport'), 2)
    equal('Merged virtual classification', ms.get('sub_sport'), 58)
    for field in NATIVE_SESSION:
        if field in es:
            equal('native session: ' + field, es[field], ms.get(field))
    for field in VIRTUAL_TOTALS:
        if field not in zs:
            failures.append('missing Zwift total: ' + field)
        else:
            equal('virtual session: ' + field, zs[field], ms.get(field))
    if 'total_distance' not in zs:
        failures.append('missing Zwift total: total_distance')
    else:
        garmin_distance = es.get('total_distance')
        expected_distance = (
            max(garmin_distance, zs['total_distance'])
            if garmin_distance is not None
            else zs['total_distance']
        )
        equal('merged session: total_distance', expected_distance, ms.get('total_distance'))
        if garmin_distance is not None and garmin_distance > zs['total_distance']:
            equal('native record stream: distance',
                  [r.get('distance') for r in er], [r.get('distance') for r in mr])
    equal('native record count', len(er), len(mr))
    for field in NATIVE_RECORD:
        equal('native record stream: ' + field,
              [r.get(field) for r in er], [r.get(field) for r in mr])

    def gps(records):
        return [(r['position_lat'], r['position_long']) for r in records
                if r.get('position_lat') is not None and r.get('position_long') is not None]

    # The output must be an ordered subsequence of actual Zwift GPS samples,
    # including repetitions. This permits missing aligned samples, not invented points.
    source = iter(gps(zr))
    points = gps(mr)
    coverage = len(points) / max(len(er), len(zr))
    checked += 1
    if coverage < .95 or any(not any(candidate == point for candidate in source)
                            for point in points):
        failures.append('virtual GPS stream coverage/provenance')
    return {'ok': not failures, 'checks': checked,
            'gps_coverage': round(coverage, 4), 'failures': failures}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('garmin', type=Path)
    parser.add_argument('zwift', type=Path)
    parser.add_argument('merged', type=Path)
    args = parser.parse_args()
    try:
        decoded = []
        for role, path in zip(('Garmin original', 'Zwift original', 'Merged output'),
                              (args.garmin, args.zwift, args.merged)):
            try:
                decoded.append(load(path))
            except ValueError as exc:
                parser.exit(2, f'SDK validation failed [{role}]: {exc}\n')
            except OSError:
                parser.exit(2, f'SDK validation failed [{role}]: unreadable FIT\n')
        report = compare(*decoded)
    except ImportError:
        parser.exit(2, 'Install optional validation dependency: pip install garmin-fit-sdk\n')
    except (ValueError, OSError):
        parser.exit(2, 'SDK validation failed: invalid or unreadable FIT\n')
    print(json.dumps(report, indent=2))
    return 0 if report['ok'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
