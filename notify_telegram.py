"""Opt-in, best-effort Telegram notifications; no resident bot or FIT uploads."""
import json
import math
import os
from pathlib import Path
import re
import stat
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def message(counts, rides=None, include_details=False):
    prepared = counts.get('prepared', 0)
    refused = counts.get('newly_refused', 0)
    if not prepared and not refused:
        return None
    lines = ['🚴 Garmin Zwift Sync', '']
    if prepared:
        lines.append(f'New local FITs prepared: {prepared}')
        if counts.get('sdk_failed') or counts.get('errors') or counts.get('scan_errors'):
            lines.append('⚠ Review validation or processing errors before importing.')
        for ride in (rides or [])[:5]:
            sdk = ride.get('sdk_validation')
            lines.append({'passed': '✓ SDK validation passed',
                          'failed': '⚠ SDK validation failed — do not import',
                          'unavailable': '⚠ SDK unavailable — review required'
                          }.get(sdk, '⚠ SDK validation not recorded — review required'))
            if include_details:
                metrics = []
                for key, factor, label, unit in (
                    ('distance_m', 1000, 'Distance', 'km'),
                    ('zwift_ascent_m', 1, 'Ascent', 'm'),
                    ('garmin_timer_seconds', 60, 'Duration', 'min')):
                    value = ride.get('distance_m', ride.get('zwift_distance_m')) if key == 'distance_m' else ride.get(key)
                    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0:
                        if key == 'garmin_timer_seconds':
                            seconds = int(round(value))
                            h, rem = divmod(seconds, 3600)
                            m, s = divmod(rem, 60)
                            metrics.append(f'{label}: {h}h {m:02d}m {s:02d}s')
                        else:
                            metrics.append(f'{label}: {value/factor:.1f} {unit}' if factor == 1000 else f'{label}: {value:.0f} {unit}')
                lines.extend(metrics)
        if rides and len(rides) > 5:
            lines.append('More activities in the local dashboard.')
    if refused:
        lines.append(f'⚠ New pairs refused: {refused}')
    lines.extend(['', 'Review locally. Nothing uploaded to Garmin Connect.'])
    return '\n'.join(lines)


def notify(counts, env=None, rides=None):
    """Return disabled, quiet, sent or failed. Never log secrets or responses."""
    env = os.environ if env is None else env
    if env.get('GZS_TELEGRAM_ENABLED') != '1':
        return 'disabled'
    text = message(counts, rides, include_details=env.get('GZS_TELEGRAM_DETAILS') == '1')
    return send_text(text, env)


def send_text(text, env=None):
    """Send an explicitly composed private notification using the same transport."""
    env = os.environ if env is None else env
    if env.get('GZS_TELEGRAM_ENABLED') != '1':
        return 'disabled'
    if text is None:
        return 'quiet'
    try:
        path = Path(env['GZS_TELEGRAM_TOKEN_FILE'])
        chat = env['GZS_TELEGRAM_CHAT_ID']
        with path.open('r', encoding='ascii') as stream:
            mode = os.fstat(stream.fileno()).st_mode
            if not stat.S_ISREG(mode) or mode & 0o077:
                return 'failed'
            token = stream.read(512).strip()
        if not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+', token):
            return 'failed'
        if not re.fullmatch(r'[1-9][0-9]*', chat):
            return 'failed'
        request = Request(
            'https://api.telegram.org/bot' + token + '/sendMessage',
            data=json.dumps({'chat_id': chat, 'text': text, 'protect_content': True}).encode(),
            headers={'Content-Type': 'application/json'}, method='POST')
        # No redirects or environment proxy: keep the token on the intended HTTPS origin.
        opener = build_opener(ProxyHandler({}), NoRedirect())
        with opener.open(request, timeout=10) as response:
            result = json.loads(response.read(65536))
        return 'sent' if isinstance(result, dict) and result.get('ok') is True else 'failed'
    except (OSError, ValueError, KeyError, UnicodeError):
        return 'failed'
