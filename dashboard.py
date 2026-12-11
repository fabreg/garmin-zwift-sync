"""Optional read-only local dashboard. Does not start the sync engine."""
import json
import math
import os
from pathlib import Path
import sqlite3

from flask import Flask, render_template


def metric(data, key, divisor=1):
    value = data.get(key)
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        return None
    return value / divisor


def snapshot(state):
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
        for status, version, report in conn.execute(
                'SELECT status, version, report FROM jobs ORDER BY rowid DESC LIMIT 20'):
            data = {}
            if report:
                try:
                    parsed = json.loads(report)
                    if isinstance(parsed, dict):
                        data = parsed
                except (ValueError, TypeError):
                    pass
            rows.append({
                'status': status if status in ('prepared', 'refused') else 'unknown',
                'version': version,
                'distance': metric(data, 'zwift_distance_m', 1000),
                'ascent': metric(data, 'zwift_ascent_m'),
                'duration': metric(data, 'garmin_timer_seconds'),
                'coverage': metric(data, 'route_coverage'),
            })
        return 'ready', counts, rows
    finally:
        conn.close()


def create_app(state_dir=None):
    app = Flask(__name__, template_folder='dashboard_templates', static_folder='dashboard_static')
    state = Path(state_dir or os.environ.get(
        'GZS_STATE_DIR', str(Path.home() / '.local/share/garmin-zwift-sync')))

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
            state_status, counts, rows = snapshot(state)
        except (sqlite3.Error, OSError):
            return render_template('index.html', state_status='unavailable',
                                   counts=None, rows=[]), 503
        return render_template('index.html', state_status=state_status,
                               counts=counts, rows=rows)

    return app
