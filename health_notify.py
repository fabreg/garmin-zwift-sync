"""Best-effort operational alerts with local deduplication; no activity data."""
import json
import os
from pathlib import Path
import tempfile

from notify_telegram import send_text

LABELS = {
    'fatal': 'Run failed; check local configuration and logs.',
    'scan': 'Activity acquisition reported errors.',
    'processing': 'Local FIT processing reported errors.',
    'sdk': 'SDK validation failed or was unavailable.',
    'verification': 'Import verification reported errors.',
}


def notify_health(state, component, issues, env=None, checked=True):
    """Report changed issue sets and recovery, under the runner's shared lock.

    A failed send is not recorded as delivered. A clean but unchecked run
    does not establish recovery. No new files are created when disabled.
    """
    env = os.environ if env is None else env
    if env.get('GZS_TELEGRAM_ENABLED') != '1':
        return 'disabled'
    if component not in ('processing', 'verification') or any(i not in LABELS for i in issues):
        return 'failed'
    issues = sorted(set(issues))
    path = Path(state) / ('health-' + component + '.json')
    try:
        try:
            previous = json.loads(path.read_text())
            if not isinstance(previous, list) or any(i not in LABELS for i in previous):
                return 'failed'
        except FileNotFoundError:
            previous = []
        if previous == issues or (not issues and not checked):
            return 'quiet'
        if issues:
            text = ('⚠ Garmin Zwift Sync — ' + component + '\n' +
                    '\n'.join(LABELS[i] for i in issues) +
                    '\nReview locally. No remote writes performed.')
        else:
            text = '✓ Garmin Zwift Sync — ' + component + '\nChecks completed without the previous errors.'
        status = send_text(text, env)
        if status != 'sent':
            return status
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, tmp = tempfile.mkstemp(dir=path.parent)
        try:
            with os.fdopen(fd, 'w') as stream:
                json.dump(issues, stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        return 'sent'
    except (OSError, ValueError, TypeError):
        return 'failed'
