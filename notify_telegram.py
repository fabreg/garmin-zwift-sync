"""Opt-in, best-effort Telegram notifications; no resident bot or FIT uploads."""
import json
import os
from pathlib import Path
import re
import stat
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def message(counts):
    prepared = counts.get('prepared', 0)
    refused = counts.get('newly_refused', 0)
    if not prepared and not refused:
        return None
    return (f'Garmin Zwift Sync\n'
            f'New local FITs prepared: {prepared}\n'
            f'New pairs refused: {refused}\n'
            'Review locally. Nothing uploaded to Garmin Connect.')


def notify(counts, env=None):
    """Return disabled, quiet, sent or failed. Never log secrets or responses."""
    env = os.environ if env is None else env
    if env.get('GZS_TELEGRAM_ENABLED') != '1':
        return 'disabled'
    text = message(counts)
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
