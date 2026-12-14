"""Read-only Garmin import verification using exact FIT SHA-256 equality."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import subprocess
import zipfile

from sync_scan import download_fit, run_cli, MAX_FIT
from process_pending import digest_ok
from health_notify import notify_health
from notify_telegram import send_text


def verify(state, executable, limit=20, activity_id=None):
    counts = dict(verified=0, already_verified=0, downloads=0, errors=0)
    database = state / 'jobs.sqlite3'
    if not database.is_file():
        return counts
    with sqlite3.connect(database, timeout=5) as conn:
        rows = conn.execute("SELECT rowid, output, report FROM jobs WHERE status='prepared' ORDER BY rowid DESC").fetchall()
        pending = []
        for job, digest, raw in rows:
            try:
                details = json.loads(raw or '{}')
                if not isinstance(details, dict) or not digest_ok(digest):
                    raise ValueError('Invalid job')
                if details.get('sdk_validation') != 'passed':
                    continue
                path = state / 'output' / (digest + '.fit')
                if not 0 < path.stat().st_size <= MAX_FIT or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                    raise ValueError('Invalid local output')
                prior = details.get('remote_verification')
                if isinstance(prior, dict) and prior.get('sha256') == digest and prior.get('verified_at') and activity_id is None:
                    counts['already_verified'] += 1
                    continue
                pending.append((job, digest, details))
            except (OSError, ValueError, TypeError):
                counts['errors'] += 1
        if not pending:
            return counts
        if activity_id is not None:
            candidates = [activity_id]
        else:
            recent = json.loads(run_cli(executable, 'activities', '--limit', str(limit)))
            if not isinstance(recent, list):
                raise ValueError('Unexpected Garmin list')
            candidates = []
            for row in recent:
                if not isinstance(row, dict):
                    continue
                kind = row.get('activityType')
                aid, distance = row.get('activityId'), row.get('distance')
                if not isinstance(kind, dict) or kind.get('typeKey') != 'virtual_ride':
                    continue
                if type(aid) is not int or aid <= 0 or type(distance) not in (int, float) or not math.isfinite(distance):
                    continue
                # Metadata only limits requests; it never establishes identity.
                # GMT is optional; when present use it to avoid unrelated rides.
                def nearby(details):
                    expected = details.get('zwift_distance_m')
                    if type(expected) not in (int, float) or not math.isfinite(expected) or abs(expected-distance) > 20:
                        return False
                    stamp = row.get('startTimeGMT')
                    if not isinstance(stamp, str):
                        return True
                    try:
                        remote = datetime.fromisoformat(stamp)
                        if remote.tzinfo is None:
                            remote = remote.replace(tzinfo=timezone.utc)
                        local = datetime.fromisoformat(details['activity_start_utc'])
                        return local.tzinfo is not None and abs((remote-local).total_seconds()) <= 60
                    except (ValueError, KeyError, TypeError):
                        return True
                if any(nearby(details) for _, _, details in pending) and aid not in candidates:
                    candidates.append(aid)
        # Bound traffic. A mismatched candidate is never marked imported.
        for aid in candidates[:3]:
            counts['downloads'] += 1
            try:
                digest = hashlib.sha256(download_fit(executable, aid)).hexdigest()
            except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, subprocess.TimeoutExpired):
                counts['errors'] += 1
                continue
            for job, expected, _ in pending:
                if expected != digest:
                    continue
                # Merge verification into the latest report without overwriting SDK changes.
                with conn:
                    conn.execute('BEGIN IMMEDIATE')
                    row = conn.execute("SELECT report FROM jobs WHERE rowid=? AND output=? AND status='prepared'", (job, digest)).fetchone()
                    if row is None:
                        continue
                    details = json.loads(row[0])
                    if details.get('sdk_validation') != 'passed':
                        continue
                    details['remote_verification'] = {
                        'sha256': digest, 'activity_id': aid,
                        'verified_at': datetime.now(timezone.utc).isoformat()}
                    conn.execute('UPDATE jobs SET report=? WHERE rowid=? AND output=?',
                                 (json.dumps(details), job, digest))
                    counts['verified'] += 1
            pending = [item for item in pending if item[1] != digest]
            if not pending:
                break
        return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state-dir', type=Path, required=True)
    parser.add_argument('--gc-personal', default='gc-personal')
    parser.add_argument('--limit', type=int, default=20, choices=range(1, 101))
    parser.add_argument('--activity-id', type=int, help='Explicit activity to verify, including previously verified jobs')
    args = parser.parse_args()
    if args.activity_id is not None and args.activity_id <= 0:
        parser.error('Activity ID must be positive')
    os.umask(0o077)
    try:
        counts = verify(args.state_dir, args.gc_personal, args.limit, args.activity_id)
    except (OSError, ValueError, RuntimeError, sqlite3.Error, subprocess.TimeoutExpired):
        health = notify_health(args.state_dir, 'verification', ['fatal'])
        print(json.dumps({'health_notification': health}))
        parser.exit(2, 'Import verification failed; inspect local configuration privately\n')
    health = notify_health(args.state_dir, 'verification', ['verification'] if counts['errors'] else [],
                           checked=bool(counts['downloads']))
    notification = (send_text(f"✓ Garmin Zwift Sync\\nImported FITs verified by SHA-256: {counts['verified']}\\nNo remote writes performed.")
                    if counts['verified'] else 'quiet')
    print(json.dumps({**counts, 'health_notification': health, 'notification': notification}))
    return 2 if counts['errors'] or (args.activity_id is not None and not counts['verified']) or 'failed' in (health, notification) else 0


if __name__ == '__main__':
    raise SystemExit(main())
