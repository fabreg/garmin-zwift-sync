"""Benchmark a local FIT pair on Linux, without output or network access."""
import argparse
import json
from pathlib import Path
import platform
import resource
import sys
import time

from fitcheck import activity, match
from fitraw import decode
from fitmerge import merge


def order_sources(first, second):
    """Identify sources by FIT file ID and cycling classification, not filenames."""
    def role(data):
        _, messages = decode(data)
        identities = [m for m in messages if m.definition.number == 0]
        sessions = [m for m in messages if m.definition.number == 18]
        if len(identities) != 1 or len(sessions) != 1:
            raise ValueError('Expected one activity identity and one session per FIT')
        identity, session = identities[0], sessions[0]
        if identity.integer(0) != 4 or session.integer(5) != 2:
            raise ValueError('Expected cycling activity FIT files')
        source = (identity.integer(1), session.integer(6))
        if source == (1, 6):
            return 'garmin'
        if source == (260, 58):
            return 'zwift'
        raise ValueError('Expected native Garmin indoor or Zwift virtual cycling FIT')

    roles = (role(first), role(second))
    if roles == ('garmin', 'zwift'):
        return first, second
    if roles == ('zwift', 'garmin'):
        return second, first
    raise ValueError('Expected one Garmin FIT and one Zwift FIT, not two from the same source')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('first', type=Path, help='Garmin or Zwift FIT')
    parser.add_argument('second', type=Path, help='The other source FIT')
    args = parser.parse_args()
    if sys.platform != 'linux':
        parser.error('This benchmark uses Linux ru_maxrss units (KiB)')
    start = time.perf_counter()
    cpu = time.process_time()
    try:
        first, second = args.first.read_bytes(), args.second.read_bytes()
        g, z = order_sources(first, second)
        gp, zp = (args.first, args.second) if g is first else (args.second, args.first)
        candidate = match(activity(gp), activity(zp))
        result, _ = merge(g, z, candidate)
    except ValueError as exc:
        parser.exit(2, f'Benchmark refused: {exc}\n')
    except (OSError, OverflowError):
        parser.exit(2, 'Benchmark refused: unreadable input or unsupported field value\n')
    print(json.dumps({
        'python': platform.python_version(),
        'architecture': platform.machine(),
        'garmin_bytes': len(g), 'zwift_bytes': len(z),
        'output_bytes': len(result),
        'wall_seconds': round(time.perf_counter() - start, 3),
        'cpu_seconds': round(time.process_time() - cpu, 3),
        'peak_rss_mib': round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 2),
        'scope': 'one local merge including input parsing; no API, dashboard or output writes'
    }, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
