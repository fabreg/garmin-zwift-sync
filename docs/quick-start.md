# Quick start — v0.1.0-alpha

Garmin Zwift Sync is a local tool for combining **two genuine recordings of the same indoor ride**. The alpha does not upload or delete activities. You can try it entirely offline before configuring any account access.

## 1. Install locally

On Linux (including Raspberry Pi) or macOS with Python 3.10+ and Git:

```sh
git clone https://github.com/fabreg/garmin-zwift-sync.git
cd garmin-zwift-sync
python3 -m venv .venv
.venv/bin/python -m pip install garmin-fit-sdk
.venv/bin/python -m unittest -v
```

Once the release tag exists, use `git checkout v0.1.0-alpha` immediately after cloning to select that version; `main` may change independently. The core requires only Python's standard library. The Garmin FIT SDK is a separate optional package installed above to enable independent validation. On Debian/Raspberry Pi, install the OS Python venv package if needed; Python 3.10 or later is required. The optional Flask dashboard has its own dependencies.

## 2. Try a local pair (no account access)

Record the same indoor session in Zwift and on a Garmin device, then obtain the **original** FIT files (see [downloads](downloads.md)). Use the Garmin indoor recording, not an already enriched or virtual copy. Preserve the originals outside the checkout. For a first test, use a single-lap ride with overlapping power/cadence and timestamp records; unsupported or ambiguous files are rejected.

Choose a new private state directory for the first trial (if this example directory already exists, use a different path consistently). The two example FIT paths must be replaced with actual local originals:

```sh
umask 077
state="$HOME/.local/share/garmin-zwift-sync"
mkdir -p "$state"
chmod 700 "$state"
.venv/bin/python process_pending.py \
  --local-pair /private/path/garmin.fit /private/path/zwift.fit \
  --state-dir "$state" --validate-sdk
```

A successful first run reports `prepared: 1`, with `errors: 0`, `newly_refused: 0` and `sdk_failed: 0`. A repeat may report `already_prepared: 1` instead. For each job, the original FITs are stored in `garmin/` and `zwift/` and the separate merged FIT in `output/`, each named by its SHA-256. Inspect the result in the dashboard or private state directory. A prepared file alone is not evidence that SDK validation passed, nor is it an imported activity.

If validation fails, an original is absent or the result is ambiguous, stop and retain the original recordings. Do not import a failed or uncertain output. Exit code 2 reports a failure or new refusal; see [experimental features](experimental.md) for detailed limitations.

## 3. Optional dashboard

From the same checkout:

```sh
.venv/bin/python -m pip install -r requirements-dashboard.txt
export GZS_STATE_DIR="$HOME/.local/share/garmin-zwift-sync" # use the same state path as above
export GZS_DASHBOARD_DOWNLOADS=1
.venv/bin/gunicorn --workers 1 --bind 127.0.0.1:8080 'dashboard:create_app()'
```

Open <http://127.0.0.1:8080> on that machine. Download is opt-in and only serves SDK-passed jobs after rechecking the file hash. Keep the dashboard on loopback; for access from another machine use a private authenticated SSH tunnel or follow the private proxy guidance in [experimental features](experimental.md). The dashboard has no standalone login. Stop it with Ctrl+C; it is not required for processing.

## 4. Review and optionally import manually

Before importing, compare the virtual map, distance and ascent with Zwift, and the native training fields with Garmin. Keep verified backups of both original recordings and the merged result. Review existing copies of the same ride in Garmin Connect and Strava; do not intentionally count a ride twice. Replacing an activity can affect its ID, comments, badges, records and training status, and re-importing the original does not guarantee restoration. If uncertain, keep the original activity and do not replace it. Manual import is a separate decision and is never performed by this project.

## 5. Optional hourly acquisition and verification

If you have supported Garmin Personal API access and a separately installed and authenticated compatible `gc-personal` CLI, you can acquire originals and verify manual imports read-only. Configure a local Zwift inbox, keep credentials outside the checkout and complete a real one-shot test before installing cron. The [native setup guide](native-setup.md) gives the combined `--validate-sdk --verify-imports` command and log rotation. The [macOS transfer guide](macos-transfer.md) describes the optional awake-Mac sender. [Telegram notifications](experimental.md#optional-telegram-notifications) are disabled by default.

Historical exact SHA-256 verification is not a live Garmin activity inventory. A miss does not prove that a ride is absent. Outdoor rides, account uploads/deletions and Strava integration are intentionally outside this alpha.

## Updates and removal

Stop scheduled runs and the optional dashboard before updating. Back up the entire private state directory (including SQLite and original FITs) and retain your previous release checkout. Review the changelog and test manually before resuming the schedule; do not change engine versions or clear immutable originals to force a retry. To stop using the software, remove the project's own cron/launchd entries and stop its optional service; retain the state and backups until you decide they are no longer needed. No uninstall script removes your activity data.
