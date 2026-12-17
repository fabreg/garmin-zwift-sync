# Native Linux / Raspberry Pi trial

Experimental local preparation only. No account uploads or deletes. The application is invoked on demand, with no mandatory resident process. Use a regular non-root user and keep all personal state outside the repository.

## Prerequisites

Python 3.10+, git, util-linux (flock), and the separately installed Garmin Personal API CLI. Verify the CLI authentication privately. Use an inbox containing completed Zwift FITs only; transfer them locally until an authorized cloud interface is available. See the [macOS transfer guide](macos-transfer.md) for a one-way SSH/rsync sender. Do not copy entire archives of old rides into the active inbox. Preserve those originals separately.

## Manual run

From a release checkout (see [quick start](quick-start.md)):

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

### Optional combined preparation and verification

If the independent Garmin FIT SDK is installed and local import verification has been tested, add `--verify-imports` to the scheduled processing command. It shares a lazy in-memory Garmin list between acquisition and verification (at most one list request per invocation; no persistent list cache), while still downloading remote candidates to compare their actual SHA-256. A failure is not retried within that cycle. No upload or deletion is performed. Example (replace `USER` and paths):

```cron
0 * * * * /usr/bin/flock -n -E 75 /home/USER/.local/share/garmin-zwift-sync/run.lock /usr/bin/nice -n 10 /home/USER/garmin-zwift-sync/.venv/bin/python /home/USER/garmin-zwift-sync/process_pending.py --zwift-dir /home/USER/zwift-inbox --state-dir /home/USER/.local/share/garmin-zwift-sync --gc-personal /home/USER/garmin-test/.venv/bin/gc-personal --validate-sdk --verify-imports >> /home/USER/.local/share/garmin-zwift-sync/runner.log 2>&1
```

**Replace** the old processing line and remove any separate scheduled `verify_import.py` invocation, retaining any environment configuration (including optional Telegram configuration). Do not schedule both. The combined command emits two JSON summaries and returns nonzero if either stage reports an error. Verification runs even if preparation reports errors, using the same list (or its recorded failure), except for invalid command-line configuration. Standalone `verify_import.py` remains available for explicitly checking a specific activity under the shared lock. Neither a successful verification run without matches nor an old verification record proves current presence or absence in Garmin Connect.

The dashboard now displays the last processing and verification snapshots, counts and notification results (sent, failed, disabled or quiet). These are historical operational snapshots, not live API or notification checks. A failed one-shot notification is visible in the run log and snapshot; it is not a guaranteed-delivery queue.

### Private log rotation and disk usage

Create the state directory and private logs (0600) before enabling cron. If `logrotate` is installed, an optional **per-user** configuration (e.g. `~/.config/garmin-zwift-sync/logrotate.conf`) can rotate only the two operational logs, not FITs, databases or backup files. Replace `USER` with your own account and use absolute paths:

```text
/home/USER/.local/share/garmin-zwift-sync/runner.log /home/USER/.local/share/garmin-zwift-sync/verify.log {
    weekly
    maxsize 5M
    rotate 4
    compress
    missingok
    notifempty
    create 0600
}
```

Keep the config private and test it first with `logrotate -d -s "$GZS_STATE_DIR/logrotate.state" "$HOME/.config/garmin-zwift-sync/logrotate.conf"`. Use the same nonblocking lock as processing to avoid rotating while the logs are open:

```cron
30 3 * * * /usr/bin/flock -n /home/USER/.local/share/garmin-zwift-sync/run.lock /usr/sbin/logrotate -s /home/USER/.local/share/garmin-zwift-sync/logrotate.state /home/USER/.config/garmin-zwift-sync/logrotate.conf
```

Adjust the logrotate executable location if necessary. The dashboard warns when the state filesystem has less than 1 GiB or 5% free space. This is a local filesystem reading, not an automatic deletion policy or notification. Review disk usage separately (`df -h "$GZS_STATE_DIR"` and `du -sh "$GZS_STATE_DIR"`); preserve original FIT recordings and job history.

Keep Telegram disabled unless explicitly configured. The lock prevents overlapping scheduled invocations, not manually running other scanner commands concurrently. Do not use shared or network filesystems for SQLite and the lock.

Disable the crontab entry to stop scheduled processing; originals and prepared outputs stay on disk. The optional Flask dashboard is independent, loopback-only by default and requires additional dependencies. Docker packaging is a separate future option, not required for this setup.
