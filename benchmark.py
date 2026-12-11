"""Benchmark a local FIT pair on Linux, without output or network access."""
import argparse
import json
from pathlib import Path
import platform
import resource
import sys
import time

from fitcheck import activity, match
from fitmerge import merge


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('garmin', type=Path)
    parser.add_argument('zwift', type=Path)
    args = parser.parse_args()
    if sys.platform != 'linux':
        parser.error('This benchmark uses Linux ru_maxrss units (KiB)')
    start = time.perf_counter()
    cpu = time.process_time()
    try:
        g, z = args.garmin.read_bytes(), args.zwift.read_bytes()
        candidate = match(activity(args.garmin), activity(args.zwift))
        result, _ = merge(g, z, candidate)
    except (ValueError, OSError, OverflowError):
        parser.exit(2, 'Benchmark refused: check local input compatibility\n')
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
