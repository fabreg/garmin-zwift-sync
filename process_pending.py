"""One-shot local processing. No web server and no remote account writes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess

from fitcheck import activity, match
from fitmerge import merge
from sync_scan import scan, store_original
from notify_telegram import notify

# Bump whenever merge semantics or validation policy change.
ENGINE_VERSION = '1'


def digest_ok(value):
    return isinstance(value, str) and len(value) == 64 and all(
        c in '0123456789abcdef' for c in value)


def checked_bytes(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError('Cached file integrity mismatch')
    return data


def process(report, state):
    counts = {'prepared': 0, 'already_prepared': 0, 'refused': 0, 'newly_refused': 0, 'errors': 0}
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    connection = sqlite3.connect(state / 'jobs.sqlite3', timeout=5)
    try:
        connection.execute('''CREATE TABLE IF NOT EXISTS jobs (
            garmin TEXT NOT NULL, zwift TEXT NOT NULL, version TEXT NOT NULL,
            status TEXT NOT NULL, output TEXT, report TEXT,
            PRIMARY KEY (garmin, zwift, version))''')
        connection.commit()
        for pair in report['matches']:
            g, z = pair.get('garmin_sha256'), pair.get('zwift_sha256')
            if not digest_ok(g) or not digest_ok(z):
                counts['errors'] += 1
                continue
            key = (g, z, ENGINE_VERSION)
            # Serialize the per-pair operation and commit only after the FIT exists.
            with connection:
                connection.execute('BEGIN IMMEDIATE')
                row = connection.execute(
                    'SELECT status, output FROM jobs WHERE garmin=? AND zwift=? AND version=?',
                    key).fetchone()
                if row:
                    if row[0] == 'refused':
                        counts['refused'] += 1
                    elif row[0] == 'prepared' and digest_ok(row[1]):
                        try:
                            checked_bytes(state / 'output' / (row[1] + '.fit'), row[1])
                            counts['already_prepared'] += 1
                        except (OSError, ValueError):
                            counts['errors'] += 1
                    else:
                        counts['errors'] += 1
                    continue
                try:
                    gp = state / 'garmin' / (g + '.fit')
                    zp = state / 'zwift' / (z + '.fit')
                    gb, zb = checked_bytes(gp, g), checked_bytes(zp, z)
                except (OSError, ValueError):
                    counts['errors'] += 1
                    continue
                try:
                    output, details = merge(gb, zb, match(activity(gp), activity(zp)))
                except (ValueError, OverflowError):
                    connection.execute('INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?)',
                                       (*key, 'refused', None, None))
                    counts['refused'] += 1
                    counts['newly_refused'] += 1
                    continue
                try:
                    dest = store_original(state / 'output', output)
                except (OSError, ValueError):
                    counts['errors'] += 1
                    continue
                connection.execute('INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?)',
                                   (*key, 'prepared', dest.stem, json.dumps(details)))
                counts['prepared'] += 1
    finally:
        connection.close()
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--zwift-dir', type=Path, required=True)
    parser.add_argument('--state-dir', type=Path, required=True)
    parser.add_argument('--gc-personal', default='gc-personal')
    parser.add_argument('--limit', type=int, default=20, choices=range(1, 101))
    args = parser.parse_args()
    if not args.zwift_dir.is_dir():
        parser.error('Zwift directory does not exist')
    os.umask(0o077)
    try:
        report = scan(args.gc_personal, args.zwift_dir, args.state_dir, args.limit)
        result = process(report, args.state_dir)
    except (ValueError, OSError, RuntimeError, sqlite3.Error, subprocess.TimeoutExpired):
        parser.exit(2, 'Local processing failed; inspect configuration privately\n')
    # Never emit activity hashes, account identifiers or personal metrics.
    notification = notify(result)
    print(json.dumps({'scan_errors': report['errors'], **result, 'notification': notification}))
    return 2 if report['errors'] or result['errors'] or result['newly_refused'] or notification == 'failed' else 0


if __name__ == '__main__':
    raise SystemExit(main())
