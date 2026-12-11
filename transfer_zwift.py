"""Send completed local Zwift FITs over SSH/rsync. No cloud API or deletion."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time

from fitcheck import read_fit
from sync_scan import MAX_FIT

SSH = 'ssh -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=yes'


def destination(value):
    # Deliberately restrict remote shell syntax, paths and option-like arguments.
    if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*@[A-Za-z0-9][A-Za-z0-9.-]*:[A-Za-z0-9_/.-]+/', value):
        raise argparse.ArgumentTypeError('Expected user@host:private/inbox/ or user@host:/absolute/inbox/')
    remote = value.split(':', 1)[1]
    if remote.startswith('-') or any(part in ('..', '.') for part in remote.split('/')) or remote == '/':
        raise argparse.ArgumentTypeError('Unsafe remote inbox path')
    return value


def stage(source, staging, days, now=None):
    now = time.time() if now is None else now
    counts = dict(ready=0, waiting=0, invalid=0, older=0, duplicate=0, empty=0)
    for path in sorted(source.glob('*.fit')):
        # Zwift's live recording can be older than the stability threshold.
        if path.name.casefold() == 'inprogressactivity.fit':
            counts['waiting'] += 1
            continue
        try:
            first = path.lstat()
            if not stat.S_ISREG(first.st_mode):
                counts['invalid'] += 1
                continue
            age = now - first.st_mtime
            if age > days * 86400:
                counts['older'] += 1
                continue
            if age < 30:
                counts['waiting'] += 1
                continue
            if not 0 < first.st_size <= MAX_FIT:
                counts['invalid'] += 1
                continue
            with path.open('rb') as stream:
                data = stream.read(MAX_FIT + 1)
            second = path.lstat()
            def signature(info):
                return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_mode
            if signature(first) != signature(second):
                counts['waiting'] += 1
                continue
            if len(data) != first.st_size:
                counts['invalid'] += 1
                continue
            rows = read_fit(data)
            sessions = [fields for number, fields in rows if number == 18]
            if len(sessions) != 1 or sessions[0].get(5) != 2 or sessions[0].get(6) != 58:
                counts['invalid'] += 1
                continue
            # A valid session header alone does not establish a recorded ride.
            if not any(n == 20 and 253 in v for n, v in rows):
                counts['empty'] += 1
                continue
            target = staging / (hashlib.sha256(data).hexdigest() + '.fit')
            if target.exists():
                counts['duplicate'] += 1
                continue
            # Private temporary staging, outside the user's activity directory.
            with target.open('xb') as stream:
                stream.write(data)
            target.chmod(0o600)
            counts['ready'] += 1
        except (OSError, ValueError):
            counts['invalid'] += 1
    return counts


def transfer(source, remote=None, days=2, send=False, diagnostics=False):
    if not source.is_dir():
        raise ValueError('Source directory unavailable')
    if not 1 <= days <= 365:
        raise ValueError('Unsupported lookback')
    if send and not remote:
        raise ValueError('Destination required')
    if remote is not None:
        destination(remote)
    with tempfile.TemporaryDirectory(prefix='gzs-zwift-') as folder:
        counts = stage(source, Path(folder), days)
        if not send:
            return {**counts, 'transfer': 'dry_run'}
        if not counts['ready']:
            return {**counts, 'transfer': 'nothing_to_send'}
        # rsync defaults to a temporary file + rename on the receiver.
        # Never use --inplace, --delete, or --remove-source-files.
        # Identical content gets the same name; do not overwrite existing files.
        result = subprocess.run(
            ['rsync', '-rp', '--ignore-existing', '-e', SSH, folder + '/', remote],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300, check=False)
        if result.returncode:
            if diagnostics:
                # Explicit local troubleshooting only; stderr may contain private paths.
                print(result.stderr.decode('utf-8', errors='replace'), file=sys.stderr, end='')
            return {**counts, 'transfer': 'failed', 'rsync_exit_code': result.returncode}
        return {**counts, 'transfer': 'completed'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path.home() / 'Documents/Zwift/Activities')
    parser.add_argument('--destination', type=destination)
    parser.add_argument('--days', type=int, default=2, choices=range(1, 366), metavar='DAYS')
    parser.add_argument('--send', action='store_true', help='Actually transfer; default is offline dry run')
    parser.add_argument('--diagnostics', action='store_true', help='Print rsync stderr on failure; local private troubleshooting only')
    args = parser.parse_args()
    if args.send and not args.destination:
        parser.error('--send requires --destination')
    os.umask(0o077)
    try:
        report = transfer(args.source, args.destination, args.days, args.send, args.diagnostics)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        parser.exit(2, 'Transfer failed; check local source and SSH/rsync configuration privately\n')
    print(json.dumps(report, indent=2))
    return 2 if report['transfer'] == 'failed' or report['invalid'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
