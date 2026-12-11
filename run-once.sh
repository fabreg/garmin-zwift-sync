#!/bin/sh
# Invoke via sh. Does not install anything or start a daemon.
set -eu
umask 077
: "${GZS_ZWIFT_DIR:?Set GZS_ZWIFT_DIR to the local Zwift inbox}"
state=${GZS_STATE_DIR:-"$HOME/.local/share/garmin-zwift-sync"}
python=${GZS_PYTHON:-python3}
garmin=${GZS_GC_PERSONAL:-gc-personal}
limit=${GZS_SCAN_LIMIT:-20}
base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
mkdir -p -- "$state"
# Exit quietly with status 75 if another scheduled run holds the lock.
# No sleep or background process.
exec flock -n -E 75 "$state/run.lock" "$python" "$base/process_pending.py" \
    --zwift-dir "$GZS_ZWIFT_DIR" --state-dir "$state" \
    --gc-personal "$garmin" --limit "$limit"
