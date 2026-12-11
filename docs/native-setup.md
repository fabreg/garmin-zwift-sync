# Native Linux / Raspberry Pi trial

Experimental local preparation only. No account uploads or deletes. The application is invoked on demand, with no mandatory resident process. Use a regular non-root user and keep all personal state outside the repository.

## Prerequisites

Python 3.10+, git, util-linux (flock), and the separately installed Garmin Personal API CLI. Verify the CLI authentication privately. Use an inbox containing completed Zwift FITs only; transfer them locally until an authorized cloud interface is available. See the [macOS transfer guide](macos-transfer.md) for a one-way SSH/rsync sender. Do not copy entire archives of old rides into the active inbox. Preserve those originals separately.

## Manual run

From a checkout of the experimental branch:

```sh
umask 077
export GZS_ZWIFT_DIR="$HOME/zwift-inbox"
export GZS_STATE_DIR="$HOME/.local/share/garmin-zwift-sync"
export GZS_GC_PERSONAL="$HOME/garmin-test/.venv/bin/gc-personal"
mkdir -p "$GZS_ZWIFT_DIR" "$GZS_STATE_DIR"
chmod 700 "$GZS_STATE_DIR"
sh run-once.sh
```

Adjust the CLI path and inbox to the actual installation. The core itself needs no pip dependencies. The JSON summary contains counts, not private records. Exit code 75 means another run holds the lock; exit code 2 indicates a new refusal, error or notification failure. A successful local preparation is not a successful upload. Review output and independently validate the FIT before importing.

## Measure before scheduling

Install the GNU time utility if absent. From the same configured shell:

```sh
/usr/bin/time -v sh run-once.sh
/usr/bin/time -v sh run-once.sh
```

Record elapsed time, total CPU seconds and maximum resident set size, alongside device model, architecture, Python version, inbox size, and whether the cache was cold or warm. The peak reported by GNU time is not the sum of RSS across all simultaneously running processes. Repeat with representative input and measure the optional dashboard separately, including the Gunicorn master and worker. No performance guarantee is implied.

## Cron (only after successful manual trial)

Example crontab; substitute actual absolute paths and your own account home. Schedule only after the live Garmin list/download and real FIT checks succeed.

```cron
GZS_ZWIFT_DIR=/home/USER/zwift-inbox
GZS_STATE_DIR=/home/USER/.local/share/garmin-zwift-sync
GZS_GC_PERSONAL=/home/USER/garmin-test/.venv/bin/gc-personal
GZS_PYTHON=/home/USER/garmin-zwift-sync/.venv/bin/python
0 * * * * /bin/sh /home/USER/garmin-zwift-sync/run-once.sh >> /home/USER/.local/share/garmin-zwift-sync/runner.log 2>&1
```

Initially poll hourly: a five-minute schedule can make 288 activity-list requests per day, excluding token exchanges and downloads. The public Garmin Personal API FAQ does not specify a numerical quota. Respect any throttling and avoid repeated immediate retries. For independently validated scheduled preparation, invoke `process_pending.py --validate-sdk` under the same `flock` lock with absolute paths; the current convenience wrapper does not enable SDK validation by default.

Create the state directory and private log (0600) before enabling cron, and rotate the log periodically. Keep Telegram disabled unless explicitly configured. The lock prevents overlapping scheduled invocations, not manually running other scanner commands concurrently. Do not use shared or network filesystems for SQLite and the lock.

Disable the crontab entry to stop scheduled processing; originals and prepared outputs stay on disk. The optional Flask dashboard is independent, loopback-only by default and requires additional dependencies. Docker packaging is a separate future option, not required for this setup.
