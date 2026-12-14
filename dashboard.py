"""Optional read-only local dashboard. Does not start the sync engine."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import json
import hashlib
import io
import re
import stat
import math
import os
from pathlib import Path
import sqlite3

from flask import Flask, abort, render_template, request, send_file

MAX_DOWNLOAD = 32 * 1024 * 1024


def valid_digest(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value) is not None


def verified_output(state, digest, directory='output'):
    # Never follow a symlink or serve an arbitrary path. Return the exact bytes hashed.
    folder = state / directory
    if folder.is_symlink():
        raise ValueError('Unsafe output directory')
    fd = os.open(folder / (digest + '.fit'), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_DOWNLOAD:
            raise ValueError('Invalid output')
        data = stream.read(MAX_DOWNLOAD + 1)
    if len(data) > MAX_DOWNLOAD or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError('Output integrity mismatch')
    return data


def output_job(state, job_id):
    db = state / 'jobs.sqlite3'
    conn = sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True, timeout=1)
    try:
        row = conn.execute('SELECT status, output, report FROM jobs WHERE rowid=?', (job_id,)).fetchone()
        if row is None or row[0] != 'prepared' or not valid_digest(row[1]):
            return None
        details = json.loads(row[2] or '{}')
        if not isinstance(details, dict) or details.get('sdk_validation') != 'passed':
            return None
        return row[1], details
    finally:
        conn.close()



def metric(data, key, divisor=1):
    value = data.get(key)
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        return None
    return value / divisor


def display_time(value, tz=timezone.utc):
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo is None:
            return None
        return stamp.astimezone(tz).strftime('%Y-%m-%d %H:%M %Z')
    except (ValueError, OverflowError):
        return None


def display_duration(seconds):
    if seconds is None:
        return None
    hours, remainder = divmod(round(seconds), 3600)
    minutes, seconds = divmod(remainder, 60)
    return f'{hours}h {minutes:02d}m {seconds:02d}s'


def last_run(state, tz=timezone.utc):
    try:
        with (state / 'last-run.json').open() as stream:
            data = json.loads(stream.read(8192))
        if not isinstance(data, dict):
            return None
        stamp = display_time(data.get('completed_at'), tz)
        if not stamp or data.get('outcome') not in ('completed', 'issues', 'failed'):
            return None
    except (OSError, ValueError):
        return None
    def count(key):
        n = data.get(key)
        return n if type(n) is int and n >= 0 else None
    garmin = ('List retrieved' if data.get('garmin_list_checked') is True
              else 'Not checked / unavailable')
    if count('garmin_errors'):
        garmin = 'List retrieved; FIT retrieval or read issues'
    return {'completed_at': stamp, 'outcome': data['outcome'], 'garmin': garmin,
            'ready': count('zwift_ready'), 'waiting': count('zwift_waiting'),
            'invalid': count('zwift_invalid'), 'empty': count('zwift_empty'), 'cached': count('downloaded_or_cached')}


def snapshot(state, tz=timezone.utc):
    db = state / 'jobs.sqlite3'
    empty = {'prepared': 0, 'refused': 0, 'other': 0}
    if not db.is_file():
        return 'not_initialized', empty, []
    conn = sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True, timeout=1)
    try:
        conn.execute('PRAGMA query_only=ON')
        conn.execute('BEGIN')
        counts = dict(empty)
        for status, count in conn.execute('SELECT status, COUNT(*) FROM jobs GROUP BY status'):
            counts[status if status in ('prepared', 'refused') else 'other'] += count
        rows = []
        # Existing schema has no timestamps. Rowid represents insertion order,
        # not activity date, and counts refer to jobs, not distinct rides.
        for job_id, status, version, output, report in conn.execute(
                'SELECT rowid, status, version, output, report FROM jobs ORDER BY rowid DESC LIMIT 20'):
            data = {}
            if report:
                try:
                    parsed = json.loads(report)
                    if isinstance(parsed, dict):
                        data = parsed
                except (ValueError, TypeError):
                    pass
            proof = data.get('remote_verification')
            verified_at = (display_time(proof.get('verified_at'), tz)
                           if status == 'prepared' and isinstance(proof, dict) and valid_digest(output)
                           and proof.get('sha256') == output else None)
            rows.append({
                'verified_at': verified_at,
                'download_id': job_id if status == 'prepared' and valid_digest(output) and data.get('sdk_validation') == 'passed' else None,
                'status': status if status in ('prepared', 'refused') else 'unknown',
                'version': version,
                'activity_start': display_time(data.get('activity_start_utc'), tz),
                'sdk': {'passed': 'SDK passed', 'failed': 'SDK failed',
                        'unavailable': 'SDK unavailable'}.get(data.get('sdk_validation'), 'SDK not recorded')
                        if isinstance(data.get('sdk_validation'), str) else 'SDK not recorded',
                'distance': metric(data, 'zwift_distance_m', 1000),
                'ascent': metric(data, 'zwift_ascent_m'),
                'duration': display_duration(metric(data, 'garmin_timer_seconds')),
                'coverage': metric(data, 'route_coverage'),
            })
        return 'ready', counts, rows
    finally:
        conn.close()


def outdoor_snapshot(state, tz):
    db = state / 'outdoor.sqlite3'
    if not db.is_file():
        return []
    conn = sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True, timeout=1)
    try:
        result = []
        for aid, digest, kind, raw in conn.execute(
                'SELECT activity_id, digest, kind, report FROM rides ORDER BY activity_id DESC LIMIT 20'):
            details = json.loads(raw)
            if not isinstance(details, dict) or not valid_digest(digest):
                continue
            result.append({'id': aid, 'kind': kind.replace('_', ' '),
                           'start': display_time(details.get('start'), tz),
                           'distance': metric(details, 'distance'),
                           'duration': display_duration(metric(details, 'duration')),
                           'ascent': metric(details, 'ascent')})
        return result
    finally:
        conn.close()


def create_app(state_dir=None, enable_downloads=None):
    app = Flask(__name__, template_folder='dashboard_templates', static_folder='dashboard_static')
    state = Path(state_dir or os.environ.get(
        'GZS_STATE_DIR', str(Path.home() / '.local/share/garmin-zwift-sync')))

    downloads = (os.environ.get('GZS_DASHBOARD_DOWNLOADS') == '1'
                 if enable_downloads is None else enable_downloads)

    tz_name = os.environ.get('GZS_DASHBOARD_TIMEZONE', 'UTC')
    tz = ZoneInfo(tz_name)
    # Explicit optional private proxy hostname; no wildcard or forwarded-host trust.
    proxy_host = os.environ.get('GZS_DASHBOARD_PROXY_HOST', '').lower()
    if proxy_host and not re.fullmatch(r'[a-z0-9][a-z0-9.-]*\.ts\.net(?::[0-9]{1,5})?', proxy_host):
        raise ValueError('Expected exact Tailscale Serve hostname, optionally with port')

    @app.before_request
    def local_host_only():
        # Protect the unauthenticated loopback dashboard from DNS rebinding.
        if proxy_host and request.host.lower() == proxy_host:
            # Serve supplies this header for user-authenticated tailnet requests.
            # Loopback binding is mandatory; local processes remain trusted.
            if not request.headers.get('Tailscale-User-Login'):
                abort(403)
            return
        if request.host.split(':', 1)[0] not in ('127.0.0.1', 'localhost') and not re.fullmatch(r'\[::1\](?::[0-9]+)?', request.host):
            abort(400)

    @app.after_request
    def headers(response):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Content-Security-Policy'] = (
            "default-src 'none'; style-src 'self'; img-src 'self'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        return response

    @app.get('/')
    def index():
        try:
            outdoor = outdoor_snapshot(state, tz)
        except (OSError, ValueError, sqlite3.Error):
            outdoor = None
        try:
            state_status, counts, rows = snapshot(state, tz)
        except (sqlite3.Error, OSError):
            return render_template('index.html', state_status='unavailable',
                                   counts=None, rows=[], run=last_run(state, tz), downloads=downloads, tz_name=tz_name, outdoor=outdoor), 503
        return render_template('index.html', state_status=state_status,
                               counts=counts, rows=rows, run=last_run(state, tz), downloads=downloads, tz_name=tz_name, outdoor=outdoor)

    @app.get('/download/<int:job_id>')
    def download(job_id):
        if not downloads or not 0 < job_id <= 2**63 - 1:
            abort(404)
        try:
            job = output_job(state, job_id)
            if job is None:
                abort(404)
            digest, details = job
            data = verified_output(state, digest)
        except (OSError, ValueError, sqlite3.Error):
            abort(404)
        stamp = display_time(details.get('activity_start_utc'))
        date = stamp[:10] if stamp else 'undated'
        return send_file(io.BytesIO(data), mimetype='application/octet-stream',
                         as_attachment=True, download_name=f'garmin-zwift-{date}-{job_id}.fit',
                         conditional=False, etag=False, max_age=0)

    @app.get('/outdoor/<int:aid>')
    def outdoor_download(aid):
        if not downloads or not 0 < aid <= 2**63 - 1:
            abort(404)
        try:
            db = state / 'outdoor.sqlite3'
            conn = sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True, timeout=1)
            try:
                row = conn.execute('SELECT digest, report FROM rides WHERE activity_id=?', (aid,)).fetchone()
            finally:
                conn.close()
            if row is None or not valid_digest(row[0]):
                abort(404)
            data = verified_output(state, row[0], 'outdoor')
            details = json.loads(row[1])
            stamp = display_time(details.get('start')) if isinstance(details, dict) else None
            date = stamp[:10] if stamp else 'undated'
        except (OSError, ValueError, sqlite3.Error):
            abort(404)
        return send_file(io.BytesIO(data), mimetype='application/octet-stream',
                         as_attachment=True, download_name=f'garmin-outdoor-{date}-{aid}.fit',
                         conditional=False, etag=False, max_age=0)

    return app
