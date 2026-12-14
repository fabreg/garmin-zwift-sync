"""Optional read-only preparation of original outdoor cycling FITs for manual export."""
import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import zipfile

from fitcheck import activity_rows, read_fit
from sync_scan import download_fit, run_cli, store_original, MAX_FIT

# Deliberately narrow: require an outdoor metadata type, outdoor FIT profile
# and recorded GPS. No relabeling, merging or remote account writes.
TYPES = {'cycling', 'road_biking', 'mountain_biking', 'gravel_cycling', 'cyclocross'}
SUBSPORTS = {0, 7, 8, 9, 11, 46}


def candidates(rows):
    if not isinstance(rows, list):
        raise ValueError('Unexpected Garmin list')
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        kind = row.get('activityType')
        aid = row.get('activityId')
        if not isinstance(kind, dict) or kind.get('typeKey') not in TYPES:
            continue
        if type(aid) is not int or not 0 < aid <= 2**63 - 1 or aid in seen:
            continue
        seen.add(aid)
        yield aid, kind['typeKey']


def outdoor_summary(data):
    session, records = activity_rows(read_fit(data))
    if session.get(6) not in SUBSPORTS or not any(0 in r and 1 in r for r in records):
        raise ValueError('Not a supported outdoor ride')
    start = datetime(1989, 12, 31, tzinfo=timezone.utc) + timedelta(
        seconds=session.get(2, records[0][253]))
    return {'start': start.isoformat(), 'distance': session.get(9, 0) / 100000,
            'duration': session.get(8, 0) / 1000, 'ascent': session.get(22)}


def prepare(state, executable, limit=20):
    counts = dict(prepared=0, cached=0, skipped=0, downloads=0, errors=0)
    rows = json.loads(run_cli(executable, 'activities', '--limit', str(limit)))
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    with closing(sqlite3.connect(state / 'outdoor.sqlite3', timeout=5)) as db:
        with db:
            db.execute('''CREATE TABLE IF NOT EXISTS rides (
                activity_id INTEGER PRIMARY KEY, digest TEXT NOT NULL,
                kind TEXT NOT NULL, report TEXT NOT NULL)''')
        for aid, kind in candidates(rows):
            try:
                existing = db.execute('SELECT digest FROM rides WHERE activity_id=?', (aid,)).fetchone()
                if existing:
                    digest = existing[0]
                    if not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
                        raise ValueError('Invalid cache digest')
                    path = state / 'outdoor' / (digest + '.fit')
                    if not 0 < path.stat().st_size <= MAX_FIT or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                        raise ValueError('Invalid cached original')
                    counts['cached'] += 1
                    continue
                if counts['downloads'] >= 3:
                    continue
                counts['downloads'] += 1
                data = download_fit(executable, aid)
                try:
                    details = outdoor_summary(data)
                except ValueError:
                    counts['skipped'] += 1
                    continue
                dest = store_original(state / 'outdoor', data)
                with db:
                    db.execute('INSERT INTO rides VALUES (?, ?, ?, ?)',
                               (aid, dest.stem, kind, json.dumps(details)))
                counts['prepared'] += 1
            except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, subprocess.TimeoutExpired):
                counts['errors'] += 1
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state-dir', type=Path, required=True)
    parser.add_argument('--gc-personal', default='gc-personal')
    parser.add_argument('--limit', type=int, default=20, choices=range(1, 101))
    args = parser.parse_args()
    os.umask(0o077)
    try:
        counts = prepare(args.state_dir, args.gc_personal, args.limit)
    except (OSError, ValueError, RuntimeError, sqlite3.Error, subprocess.TimeoutExpired):
        parser.exit(2, 'Outdoor preparation failed; inspect local configuration privately\n')
    print(json.dumps(counts))
    return 2 if counts['errors'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
