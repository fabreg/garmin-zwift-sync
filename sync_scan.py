"""Read-only Garmin retrieval and local Zwift matching; no account writes."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sqlite3
from contextlib import closing
import tempfile
import time
import zipfile

from fitcheck import activity, activity_rows, match, read_fit

MAX_FIT = 32 * 1024 * 1024


def run_cli(executable, *args):
    # No shell, no key in argv, and no response bodies in logs.
    result = subprocess.run([executable, '--quiet', *args], stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=120, check=False)
    if result.returncode:
        raise RuntimeError('Garmin CLI failed; check local authentication and connectivity')
    return result.stdout


class RecentActivities:
    """One lazy activity-list result per invocation, including a failed lookup.

    Never persist this snapshot or retry it within the same cycle. FIT downloads
    are still independent and verification always compares actual remote bytes.
    """
    def __init__(self, executable, limit):
        self.executable = executable
        self.limit = limit
        self.rows = None
        self.error = None

    def __call__(self):
        if self.error is not None:
            raise self.error
        if self.rows is None:
            try:
                rows = json.loads(run_cli(self.executable, 'activities', '--limit', str(self.limit)))
                if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                    raise ValueError('Unexpected Garmin activity list schema')
                self.rows = rows
            except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
                self.error = exc
                raise
        return self.rows


def download_fit(executable, aid):
    # Use the CLI's explicit ZIP output file, rather than assuming stdout is binary.
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'activity.zip'
        run_cli(executable, 'activity-download', str(aid), '-o', str(path))
        if not path.is_file() or path.stat().st_size > MAX_FIT + 1024 * 1024:
            raise ValueError('Missing or oversized download')
        return extract_fit(path.read_bytes())


def possible_overlap(edge, zwift):
    """Cheap conservative filter: disjoint timestamp ranges cannot align."""
    er, zr = edge[1], zwift[1]
    return (er[0][253] <= zr[-1][253] + 30 and
            zr[0][253] <= er[-1][253] + 30)


def recent_indoor_ids(rows):
    if not isinstance(rows, list):
        raise ValueError('Unexpected Garmin activity list schema')
    ids = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('Unexpected Garmin activity row')
        kind = row.get('activityType')
        if not isinstance(kind, dict) or kind.get('typeKey') != 'indoor_cycling':
            continue
        value = row.get('activityId')
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            ids.add(value)
    return sorted(ids)


def extract_fit(blob):
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        entries = [x for x in archive.infolist()
                   if not x.is_dir() and x.filename.lower().endswith('.fit')]
        if len(entries) != 1 or not 0 < entries[0].file_size <= MAX_FIT:
            raise ValueError('Expected exactly one FIT of supported size')
        # Never extract paths from the archive.
        with archive.open(entries[0]) as source:
            data = source.read(MAX_FIT + 1)
        if len(data) > MAX_FIT:
            raise ValueError('FIT exceeds size limit')
        read_fit(data)
        return data


def store_original(folder, data):
    digest = hashlib.sha256(data).hexdigest()
    dest = folder / (digest + '.fit')
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if dest.exists():
        if dest.read_bytes() != data:
            raise ValueError('Existing backup does not match hash')
        return dest
    # Link a completed private temporary file atomically, never overwrite.
    fd, temp = tempfile.mkstemp(dir=folder)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temp, dest)
        except FileExistsError:
            if dest.read_bytes() != data:
                raise ValueError('Concurrent backup does not match hash')
    finally:
        os.unlink(temp)
    return dest


def scan(executable, zwift_folder, state, limit=20, activities=None):
    # Private derived cache, separate from immutable originals and job history.
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    version = hashlib.sha256(Path(__file__).read_bytes() +
                             Path(__file__).with_name('fitcheck.py').read_bytes()).hexdigest()
    with closing(sqlite3.connect(state / 'scan-cache.sqlite3', timeout=5)) as db, db:
        db.execute('''CREATE TABLE IF NOT EXISTS activity_index (
            version TEXT, digest TEXT, subsport INTEGER, first_stamp INTEGER, last_stamp INTEGER,
            PRIMARY KEY (version, digest))''')
        db.execute('''CREATE TABLE IF NOT EXISTS pair_index (
            version TEXT, garmin TEXT, zwift TEXT, result TEXT,
            PRIMARY KEY (version, garmin, zwift))''')
        db.execute('DELETE FROM activity_index WHERE version != ?', (version,))
        db.execute('DELETE FROM pair_index WHERE version != ?', (version,))
        return _scan(executable, zwift_folder, state, limit, db, version, activities)


def _scan(executable, zwift_folder, state, limit, db, version, activities=None):
    report = {'downloaded_or_cached': 0, 'matches': [], 'skipped': 0, 'errors': 0,
              'zwift_ready': 0, 'zwift_waiting': 0, 'zwift_invalid': 0, 'zwift_empty': 0,
              'garmin_list_checked': False, 'garmin_errors': 0}
    zwift = {}
    for path in sorted(zwift_folder.glob('*.fit')):
        try:
            first = path.stat()
            if time.time() - first.st_mtime < 30:
                report['zwift_waiting'] += 1
                continue
            if not 0 < first.st_size <= MAX_FIT:
                report['zwift_invalid'] += 1
                continue
            data = path.read_bytes()
            second = path.stat()
            if (first.st_size, first.st_mtime_ns) != (second.st_size, second.st_mtime_ns):
                report['zwift_waiting'] += 1
                continue
            rows = read_fit(data)
            sessions = [fields for number, fields in rows if number == 18]
            if (len(sessions) == 1 and sessions[0].get(5) == 2 and sessions[0].get(6) == 58
                    and not any(n == 20 and 253 in v for n, v in rows)):
                report['zwift_empty'] += 1
                continue
            parsed = activity_rows(rows)
            if parsed[0].get(6) == 58:
                original = store_original(state / 'zwift', data)
                zwift[original.stem] = parsed
            else:
                report['zwift_invalid'] += 1
        except (ValueError, OSError):
            report['skipped'] += 1
            report['zwift_invalid'] += 1
    report['zwift_ready'] = len(zwift)
    if not zwift:
        return report
    rows = (activities or RecentActivities(executable, limit))()
    cache = state / 'garmin'
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    ids = recent_indoor_ids(rows)
    report['garmin_list_checked'] = True
    for aid in ids:
        try:
            marker = cache / (str(aid) + '.txt')
            if marker.exists():
                digest = marker.read_text().strip()
                if len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
                    raise ValueError('Invalid cache marker')
                original = cache / (digest + '.fit')
                data = original.read_bytes()
                if not 0 < len(data) <= MAX_FIT or hashlib.sha256(data).hexdigest() != digest:
                    raise ValueError('Invalid cached FIT')
            else:
                data = download_fit(executable, aid)
                original = store_original(cache, data)
                with marker.open('x') as stream:
                    stream.write(original.stem + '\n')
            edge = None
            indexed = db.execute(
                'SELECT subsport, first_stamp, last_stamp FROM activity_index WHERE version=? AND digest=?',
                (version, original.stem)).fetchone()
            if indexed is None:
                edge = activity_rows(read_fit(data))
                indexed = (edge[0].get(6), edge[1][0][253], edge[1][-1][253])
                db.execute('INSERT OR REPLACE INTO activity_index VALUES (?, ?, ?, ?, ?)',
                           (version, original.stem, *indexed))
            subsport, first_stamp, last_stamp = indexed
            if subsport != 6:
                report['skipped'] += 1
                continue
            report['downloaded_or_cached'] += 1
            candidates = []
            for digest, ride in zwift.items():
                records = ride[1]
                if first_stamp > records[-1][253] + 30 or records[0][253] > last_stamp + 30:
                    continue
                try:
                    key = (version, original.stem, digest)
                    cached = db.execute(
                        'SELECT result FROM pair_index WHERE version=? AND garmin=? AND zwift=?',
                        key).fetchone()
                    if cached is None:
                        if edge is None:
                            edge = activity_rows(read_fit(data))
                        result = match(edge, ride)
                        db.execute('INSERT OR REPLACE INTO pair_index VALUES (?, ?, ?, ?)',
                                   (*key, json.dumps(result)))
                    else:
                        result = json.loads(cached[0])
                    if result['candidate']:
                        candidates.append((digest, result))
                except ValueError:
                    continue
            if len(candidates) == 1:
                digest, result = candidates[0]
                report['matches'].append({'garmin_sha256': original.stem,
                                          'zwift_sha256': digest, **result})
            else:
                report['skipped'] += 1
        except (ValueError, OSError, RuntimeError, zipfile.BadZipFile, subprocess.TimeoutExpired):
            report['errors'] += 1
            report['garmin_errors'] += 1
    # Reject reuse of either source across multiple candidate pairs.
    pairs = report['matches']
    report['matches'] = [p for p in pairs
                         if sum(q['zwift_sha256'] == p['zwift_sha256'] for q in pairs) == 1
                         and sum(q['garmin_sha256'] == p['garmin_sha256'] for q in pairs) == 1]
    report['skipped'] += len(pairs) - len(report['matches'])
    return report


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
    except (ValueError, OSError, RuntimeError, sqlite3.Error, subprocess.TimeoutExpired) as exc:
        parser.exit(2, 'Scan failed; check local configuration and API response format\n')
    print(json.dumps(report, indent=2))
    return 2 if report['errors'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
