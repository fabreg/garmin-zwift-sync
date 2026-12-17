"""Private atomic snapshots containing operational counts, never activity data."""
from datetime import datetime, timezone
import json
import os
import tempfile

NOTIFICATIONS = ('disabled', 'quiet', 'sent', 'failed')


def write_status(state, filename, data, outcome, keys):
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    summary = {k: data[k] for k in keys if k in data and
               (type(data[k]) is int and data[k] >= 0 or type(data[k]) is bool)}
    for key in ('notification', 'health_notification'):
        if data.get(key) in NOTIFICATIONS:
            summary[key] = data[key]
    summary.update(completed_at=datetime.now(timezone.utc).isoformat(), outcome=outcome)
    fd, temp = tempfile.mkstemp(dir=state)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(summary, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, state / filename)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
