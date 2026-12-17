"""One-shot local processing. No web server and no remote account writes."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
from importlib.metadata import version, PackageNotFoundError
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

from fitcheck import activity, match
from fitmerge import merge
from sync_scan import scan, store_original, MAX_FIT, RecentActivities
from notify_telegram import notify
from health_notify import notify_health
from run_status import write_status

# Bump whenever merge semantics or validation policy change.
ENGINE_VERSION = '3'


def digest_ok(value):
    return isinstance(value, str) and len(value) == 64 and all(
        c in '0123456789abcdef' for c in value)


def checked_bytes(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError('Cached file integrity mismatch')
    return data


def activity_start(edge):
    session, records = edge
    stamp = session.get(2, records[0][253])
    return (datetime(1989, 12, 31, tzinfo=timezone.utc) + timedelta(seconds=stamp)).isoformat()


def sdk_cache_token():
    try:
        sdk_version = version('garmin-fit-sdk')
    except PackageNotFoundError:
        return None
    # Invalidate on a decoder version or validator implementation change.
    return hashlib.sha256(sdk_version.encode() + b'\\0' +
                          Path(__file__).with_name('sdkcheck.py').read_bytes() +
                          Path(__file__).with_name('fitcheck.py').read_bytes()).hexdigest()


def sdk_status(gp, zp, dest):
    from sdkcheck import load, compare
    try:
        result = compare(load(gp), load(zp), load(dest))
        return 'passed' if result['ok'] else 'failed'
    except ImportError:
        return 'unavailable'
    except (ValueError, OSError, RuntimeError):
        return 'failed'


def write_run_status(state, report, outcome):
    """Publish a small atomic snapshot of the last completed scan, no IDs or paths."""
    keys = ('zwift_ready', 'zwift_waiting', 'zwift_invalid', 'zwift_empty', 'garmin_list_checked',
            'garmin_errors', 'downloaded_or_cached', 'errors', 'prepared', 'already_prepared',
            'refused', 'newly_refused', 'sdk_failed', 'scan_errors')
    write_status(state, 'last-run.json', report, outcome, keys)


def local_pair(garmin, zwift, state):
    for path in (garmin, zwift):
        if not 0 < path.stat().st_size <= MAX_FIT:
            raise ValueError('Unsupported FIT size')
    result = match(activity(garmin), activity(zwift))
    if not result['candidate']:
        raise ValueError('Local pair does not match')
    gp = store_original(state / 'garmin', garmin.read_bytes())
    zp = store_original(state / 'zwift', zwift.read_bytes())
    return {'matches': [{'garmin_sha256': gp.stem, 'zwift_sha256': zp.stem, **result}], 'errors': 0}


def process(report, state, validate_sdk=False, force_sdk=False, new_rides=None):
    counts = {'prepared': 0, 'already_prepared': 0, 'refused': 0, 'newly_refused': 0, 'errors': 0, 'sdk_failed': 0}
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    token = sdk_cache_token() if validate_sdk else None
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
                    'SELECT status, output, report FROM jobs WHERE garmin=? AND zwift=? AND version=?',
                    key).fetchone()
                if row:
                    if row[0] == 'refused':
                        counts['refused'] += 1
                    elif row[0] == 'prepared' and digest_ok(row[1]):
                        try:
                            dest = state / 'output' / (row[1] + '.fit')
                            checked_bytes(dest, row[1])
                            details = json.loads(row[2] or '{}')
                            if not isinstance(details, dict):
                                raise ValueError('Invalid job report')
                            gp = state / 'garmin' / (g + '.fit')
                            zp = state / 'zwift' / (z + '.fit')
                            if 'activity_start_utc' not in details or validate_sdk:
                                checked_bytes(gp, g)
                                checked_bytes(zp, z)
                                if 'activity_start_utc' not in details:
                                    details['activity_start_utc'] = activity_start(activity(gp))
                                if validate_sdk:
                                    reusable = (not force_sdk and token is not None
                                                and details.get('sdk_validation') == 'passed'
                                                and details.get('sdk_cache_token') == token)
                                    if not reusable:
                                        details['sdk_validation'] = sdk_status(gp, zp, dest)
                                        details['sdk_cache_token'] = token
                                    if details['sdk_validation'] != 'passed':
                                        counts['sdk_failed'] += 1
                                connection.execute('UPDATE jobs SET report=? WHERE garmin=? AND zwift=? AND version=?',
                                                   (json.dumps(details), *key))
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
                    edge = activity(gp)
                    output, details = merge(gb, zb, match(edge, activity(zp)))
                    details['activity_start_utc'] = activity_start(edge)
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
                if validate_sdk:
                    details['sdk_validation'] = sdk_status(gp, zp, dest)
                    details['sdk_cache_token'] = token
                    if details['sdk_validation'] != 'passed':
                        counts['sdk_failed'] += 1
                connection.execute('INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?)',
                                   (*key, 'prepared', dest.stem, json.dumps(details)))
                counts['prepared'] += 1
            # Collect only committed new jobs; never send raw records or identifiers.
            if new_rides is not None:
                new_rides.append({k: details[k] for k in (
                    'sdk_validation', 'distance_m', 'distance_source',
                    'zwift_distance_m', 'zwift_ascent_m',
                    'garmin_timer_seconds') if k in details})
    finally:
        connection.close()
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--zwift-dir', type=Path)
    source.add_argument('--local-pair', type=Path, nargs=2, metavar=('GARMIN', 'ZWIFT'))
    parser.add_argument('--validate-sdk', action='store_true', help='Run optional official SDK checks on matched outputs')
    parser.add_argument('--revalidate-sdk', action='store_true', help='Force fresh SDK checks even on unchanged prepared files')
    parser.add_argument('--verify-imports', action='store_true', help='Verify imports after processing using the same read-only activity list')
    parser.add_argument('--state-dir', type=Path, required=True)
    parser.add_argument('--gc-personal', default='gc-personal')
    parser.add_argument('--limit', type=int, default=20, choices=range(1, 101))
    args = parser.parse_args()
    if args.zwift_dir is not None and not args.zwift_dir.is_dir():
        parser.error('Zwift directory does not exist')
    if args.verify_imports and args.local_pair:
        parser.error('--verify-imports requires --zwift-dir')
    os.umask(0o077)
    activities = RecentActivities(args.gc_personal, args.limit) if args.verify_imports else None
    report = {}
    new_rides = []
    try:
        report = (local_pair(*args.local_pair, args.state_dir) if args.local_pair else
                  scan(args.gc_personal, args.zwift_dir, args.state_dir, args.limit, activities=activities))
        result = process(report, args.state_dir, validate_sdk=args.validate_sdk or args.revalidate_sdk,
                         force_sdk=bool(args.local_pair or args.revalidate_sdk), new_rides=new_rides)
        failed = bool(report['errors'] or result['errors'] or result['newly_refused'] or result['sdk_failed'])
    except (ValueError, OSError, RuntimeError, sqlite3.Error, subprocess.TimeoutExpired):
        if not args.local_pair:
            health = notify_health(args.state_dir, 'processing', ['fatal'])
            try:
                write_run_status(args.state_dir, {**report, 'health_notification': health}, 'failed')
            except OSError:
                pass
            print(json.dumps({'health_notification': health}))
        if args.verify_imports:
            from verify_import import run_verification
            run_verification(args.state_dir, args.gc_personal, args.limit, activities=activities)
        parser.exit(2, 'Local processing failed; inspect configuration privately\n')
    # Local-pair review never sends a notification or reports a live scan.
    notification = 'disabled' if args.local_pair else notify({**result, 'scan_errors': report['errors']}, rides=new_rides)
    issues = [name for name, count in (('scan', report['errors']), ('processing', result['errors']),
                                        ('sdk', result['sdk_failed'])) if count]
    health = ('disabled' if args.local_pair else notify_health(
        args.state_dir, 'processing', issues, checked=bool(report.get('garmin_list_checked'))
        and bool(result['prepared'] or result['already_prepared'])
        and bool(args.validate_sdk or args.revalidate_sdk)))
    summary = {'scan_errors': report['errors'], **result, 'notification': notification,
               'health_notification': health}
    failed = failed or 'failed' in (notification, health)
    if not args.local_pair:
        try:
            write_run_status(args.state_dir, {**report, **summary}, 'issues' if failed else 'completed')
        except OSError:
            print('Unable to record processing status', file=sys.stderr)
            failed = True
    print(json.dumps(summary))
    if args.verify_imports:
        from verify_import import run_verification
        verify_code = run_verification(args.state_dir, args.gc_personal, args.limit, activities=activities)
        failed = failed or verify_code != 0
    return 2 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
