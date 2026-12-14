# Experimental features

These features are under active development; local preparation is not remote synchronization. See the [architecture](architecture.md).

## Experimental local merge

```bash
python fitmerge.py /path/to/garmin.fit /path/to/zwift.fit --output /private/path/merged.fit
```

This implementation supports one Garmin cycling session with uncompressed timestamps and either one lap or a restricted multi-lap layout, paired with a Zwift virtual cycling activity. It checks manufacturer, activity classification, overlap, sensor alignment and virtual distance endpoints. It preserves original message order, native fields outside the explicit virtual-route update allowlist, and raw developer payloads. The output is a new file, never an overwrite.

The full Zwift summary supplies virtual distance, ascent and descent. Only the recorded overlapping route samples are copied; missing route samples are marked invalid, never invented. The Garmin timer duration and physiological metrics remain unchanged. The JSON report records overlap, distance endpoints, time differences and limitations. Other original native fields (including developer fields) may still describe trainer rather than virtual distance. The exact branch implementation was run locally against the original private proof-of-concept recordings, and reproduced the previously imported activity's core metrics, route sample count and native developer payloads. The resulting FIT passed structural/CRC checks; this is not yet a new Garmin Connect import or independent official SDK validation. This is intentionally experimental: independent FIT decoder validation and a fresh import test remain required before unattended use. Compressed timestamps and unusual routes are rejected. Multi-lap support requires continuous one-second recording, complete aligned route samples, exact cumulative distance endpoints and contiguous lap boundaries at recorded timestamps. Per-lap distance is the difference of the recorded cumulative distance at its boundaries; native lap physiological fields are unchanged. Per-lap ascent/descent are derived from recorded altitude changes only if their rounded totals reconcile with the Zwift session summary, otherwise these fields are marked invalid. Unknown lap fields are preserved, not assigned undocumented coordinate meanings. Real multi-lap rides have not yet been validated.

No account writes, automatic deletion or upload are included.

### Independent validation (optional)

Install the official Garmin FIT Python SDK in a development environment, not on the always-on server unless needed:

```bash
python -m pip install garmin-fit-sdk
python sdkcheck.py /path/to/garmin.fit /path/to/zwift.fit /path/to/merged.fit
```

The independent decoder checks FIT integrity, selected native session and record fields, virtual totals, activity classification and GPS provenance. The command prints only pass/fail results, not coordinates or account/device identifiers. It complements (not replaces) raw developer-byte preservation checks. CI installs the SDK for a synthetic merge test. One real single-lap pair passed 28 SDK checks with no failures. A fresh Garmin Connect import and real multi-lap validation remain pending. A real Zwift original exposed a compatibility issue: the FIT protocol permits a zero optional 14-byte header CRC, but the Python SDK integrity method rejects it. The validator checks the original file length and final CRC before normalizing only a memory copy of such an input; all activity data bytes remain unchanged. Other invalid CRCs are rejected. Validation errors identify the source role.

### One-shot scheduled preparation (experimental)

```bash
umask 077
python process_pending.py --zwift-dir "$HOME/zwift-inbox" \
  --state-dir "$HOME/.local/share/garmin-zwift-sync" \
  --gc-personal "$HOME/garmin-test/.venv/bin/gc-personal"
```

This command scans, prepares unambiguous local pairs and exits. SQLite records results per pair of source hashes and engine version, so completed and refused merges are not repeated. The original FITs and output are content-addressed and verified. A prepared output is not an uploaded or independently SDK-validated activity. It still requires review. The scanner still rechecks local files and candidates. The FIT CRC now uses an equivalent lookup table and the Zwift inbox reuses the already validated parsed records rather than decoding the same file twice. Regression tests compare the CRC against the original bitwise algorithm and a known vector; no validation or matching thresholds are relaxed. Further caching and real hardware benchmarks remain necessary.

For Linux scheduling, run the command under `flock` to avoid overlapping scans, with a conservative polling interval (initially hourly); the Garmin Personal API request quota is not published in the public FAQ. Do not enable a cron job before validating the real Garmin metadata and local Zwift inbox. No web server or persistent worker is required.

### Optional Flask dashboard

The dashboard reads local SQLite job history and a small atomic last-run JSON snapshot. It does not start scans, contact accounts, upload FIT files or expose credentials, hashes or paths. It uses server-rendered HTML and local CSS, supports system dark mode and has no automatic polling.

On Linux/macOS, install the optional dependencies in a virtual environment and start a single worker bound to loopback:

```bash
python -m pip install -r requirements-dashboard.txt
export GZS_STATE_DIR="$HOME/.local/share/garmin-zwift-sync"
gunicorn --workers 1 --bind 127.0.0.1:8080 'dashboard:create_app()'
```

Open http://127.0.0.1:8080 locally. Port 8080 is an example; choose a free port. For remote use, keep loopback binding and use an authenticated SSH tunnel or an appropriately access-controlled private reverse proxy. The dashboard does not implement its own login; never expose it directly to the internet or an untrusted LAN. By default only loopback Host headers are accepted (localhost, 127.0.0.1, [::1]); use an SSH tunnel. For an optional Tailscale Serve reverse proxy, keep Gunicorn bound to loopback, restrict tailnet access to intended users/devices, use Serve (never Funnel), and set `GZS_DASHBOARD_PROXY_HOST` to the exact served DNS hostname including nondefault port. The proxy host requires a Tailscale user identity header; tagged devices without identity are refused. Local processes remain trusted. Check existing Serve/Funnel configuration before adding a separate port, and never replace another service. To enable FIT downloads explicitly, set `GZS_DASHBOARD_DOWNLOADS=1` in the dashboard service environment and restart it. The download route serves only prepared jobs with recorded SDK pass, rechecks the exact output bytes against the stored SHA-256, rejects symlinks and oversized files, and returns a no-store attachment. It does not rerun SDK validation or verify remote import state. FITs contain sensitive activity data; only enable on a trusted local machine or authenticated SSH tunnel. The download option does not upload, delete or alter any activity. It is optional and may be stopped without affecting the CLI.

The displayed counts refer to processing jobs, not distinct rides or remote sync status. Activity start and last acquisition check use UTC by default; set `GZS_DASHBOARD_TIMEZONE=Europe/Rome` (or another IANA timezone available on the host) to show local time, including daylight saving. The responsive ride cards show duration in hours, minutes and seconds. Old jobs may have no date or SDK result. The last acquisition check records the Garmin list result and local Zwift inbox counts, not live service connectivity. Unstable files and CRC-valid empty virtual sessions are counted separately; older snapshots may not contain the empty count. Invalid includes unsupported files, not necessarily corruption. No remote upload is performed. The optional verifier below records the last exact remote FIT match; this does not prove current presence or absence of other copies.

To prepare or enrich an existing matched local job without any API request or notification, use:

```bash
python process_pending.py --local-pair /path/to/garmin.fit /path/to/zwift.fit \
  --state-dir "$HOME/.local/share/garmin-zwift-sync" --validate-sdk
```

The optional flag requires the official SDK in the current environment. It records the actual independent validation outcome, including unavailable or failed, and exits nonzero for either. Without it, SDK validation remains unrecorded; no extra dependency is required. Existing prepared files are verified by hash and not regenerated. Local-pair mode does not update the last acquisition check. Missing or unavailable database states are shown explicitly. ARM64 measurements are listed below.

### Optional Telegram notifications

By default, no Telegram requests are made. To opt in, create a dedicated bot and start a private chat with it. Store the bot token in a regular local file outside the repository, with mode 0600. Set the following in the environment of the one-shot runner:

```bash
export GZS_TELEGRAM_ENABLED=1
export GZS_TELEGRAM_TOKEN_FILE="$HOME/.config/garmin-zwift-sync/telegram.key"
export GZS_TELEGRAM_CHAT_ID="YOUR_NUMERIC_PRIVATE_CHAT_ID"
```

Newly prepared and newly refused counts and the recorded SDK outcome of new jobs are sent, with an explicit statement that nothing has been uploaded. Set `GZS_TELEGRAM_DETAILS=1` to optionally include distance, ascent and duration for up to five new jobs per run. These activity summaries are then shared with Telegram; the default excludes metrics. Failed or missing validation is clearly marked as requiring review. Operational alerts for processing and import verification are deduplicated separately in private local health JSON files. A changed error category set triggers a notification; a repeat does not. A clean run that actually exercises the relevant checks can send a recovery notification. Failed alert delivery is retried on subsequent runs with the same issue; ordinary new-job and new-import notifications remain best effort without a durable queue. No alert is possible if the host or cron itself is down. Successful new exact FIT import verification also sends a counts-only Telegram notification when enabled. Use the same nonblocking runner lock. Already processed jobs do not trigger repeat alerts. The notifier uses the standard library, HTTPS, a ten-second socket timeout and the official Telegram Bot API. No bot daemon, polling, file uploads, coordinates, activity IDs or physiological values. The configured chat and the notification contents are shared with Telegram when enabled. Use a private chat; public channels and groups are not supported. Delivery is best effort, without automatic retries: a failed notification or crash after job commit may result in a missed message. Do not send the token to anyone.

### Native Linux / Raspberry Pi trial

See [native setup](native-setup.md) for a one-shot runner with a nonblocking lock, manual smoke test and resource measurement. Do not activate cron until the live acquisition and real FIT checks pass.

### Local merge benchmark (Linux)

With both original FITs accessible locally:

```bash
python3 benchmark.py /path/to/garmin.fit /path/to/zwift.fit
```

This reports wall time, process CPU time, peak RSS in MiB, architecture, Python version and input/output sizes. It runs a full merge in memory without saving an output, contacting external APIs or printing private activity metrics. Run on the Debian desktop first, then on Raspberry Pi before enabling scheduling. A benchmark of the isolated merge does not measure acquisition or dashboard costs; use the native setup guide for full-run measurement. ### First measured result (2026-12-11)

User-reported benchmark on Debian x86_64, Python 3.13.5, using two original FITs from the same roughly 95-minute indoor ride. Tested the local merge implementation before automatic source-order detection was added.

| Measurement | Result |
| --- | ---: |
| Garmin input | 305540 bytes |
| Zwift input | 619849 bytes |
| Merged output | 396990 bytes |
| Wall time | 1.783 s |
| Process CPU time | 1.783 s |
| Peak RSS | 56.73 MiB |

This single desktop run meets the provisional 100 MiB merge-only target. It is not an ARM64 benchmark or an end-to-end acquisition/dashboard measurement. Repeat with the current version and representative rides before making broader claims.

The benchmark now accepts either argument order, identifying each source using the FIT manufacturer and cycling classification. This change is covered by new synthetic tests; the above timing predates it.

## Roadmap

- [x] Manual proof of concept and initial Garmin Connect import
- [ ] Verify post-sync activity count and aggregate training load
- [x] Repeat controlled indoor ride with heart rate in both recordings
- [x] Initial read-only FIT inspection and candidate matching CLI
- [x] Experimental local merge with explicit field allowlist and raw byte checks
- [x] Reproduce the first proof of concept with the actual local merge CLI
- [x] Add optional independent Garmin SDK checker and synthetic CI test
- [x] SDK CI on synthetic input
- [x] Restricted multi-lap implementation and synthetic regression tests (new CI pending)
- [x] Single real pair validated with official SDK
- [ ] Validate real multi-lap rides
- [x] Initial synthetic inspection/matching tests
- [x] Initial synthetic merge and developer-field tests
- [ ] Expand regression coverage to other FIT profiles and devices
- [x] Garmin Personal API download smoke test and initial read-only scanner
- [x] Initial real native indoor download and nonmatching ride rejection
- [x] Full live acquisition and local preparation of a matching pair on Raspberry Pi
- [x] Implement one-way local Zwift transfer and scheduling guide
- [x] Real Mac-to-Raspberry Pi transfer, repeat-transfer deduplication and launchd after LAN permission setup
- [x] Initial SQLite job state and one-shot local merge preparation
- [x] Real local pair preparation and duplicate-job prevention confirmed
- [x] Dashboard displayed real prepared job after restart
- [x] Cheap timestamp-range filter before sensor matching; explicit ZIP download path
- [ ] Optimize repeated parsing; validate scheduling, recovery and resource usage
- [ ] Package for Linux, macOS and Raspberry Pi with Docker
- [x] Initial optional read-only Flask dashboard
- [x] Dashboard CI on synthetic state
- [x] Optional Telegram notification module and one-shot Linux runner (awaiting new CI)
- [x] Measure ARM64 resource usage
- [x] Operator configured Telegram and reported completing the live notification setup


### Incremental validation cache

The scanner keeps a private `scan-cache.sqlite3` containing verified Garmin time ranges and candidate decisions keyed by source SHA-256 and scanner/parser implementation fingerprint. It still refreshes the Garmin activity list, verifies cached original bytes and examines new Zwift candidates; ambiguity checks still consider all candidates. Removing the derived cache while no scan is running forces recalculation without deleting original FITs or jobs. Successful SDK checks are reused only when all three FIT hashes still match and the installed SDK version and validator source fingerprint are unchanged. Failed checks are retried; `--revalidate-sdk` and explicit local-pair review force a fresh SDK check. No remote writes are introduced. Operator-reported Raspberry Pi ARM64 trial (Debian 11, isolated Python 3.12, live Garmin Personal API and local Zwift inbox, SDK validation enabled):

| Run | Wall time | Peak RSS |
| --- | ---: | ---: |
| Initial preparation, empty cache | 75.02 s | 103752 KiB |
| Original warm scan | 39.53 s | 58228 KiB |
| CRC optimization, warm scan | 21.64 s | 58328 KiB |
| Incremental cache initialization | 20.55 s | 59420 KiB |
| Incremental cache, warm scan | 3.66 s | 35664 KiB |

Both incremental-cache runs reported one already-prepared pair, zero new merges, errors, refusals or SDK failures. The final run used 74% CPU over its short duration. Warm scan time fell by approximately 90.7% relative to the original warm scan. These are individual runs, not guarantees or a controlled cold-merge comparison. Hourly cron was observed running without errors. On 2026-12-14 the operator confirmed a new ride transferred automatically, was prepared via a manually triggered scan with zero SDK failures, and imported manually into Garmin Connect with the native metrics and virtual route visible. Daily exercise-load duplication disappeared after removal of the separately synced Zwift copy. Acute load was visually unchanged; exact post-sync stability and challenge credit remain unverified.


### Read-only import verification

A real manually imported FIT was downloaded again through the official Personal API and its SHA-256 was identical to the prepared output. Run `python verify_import.py --state-dir "$HOME/.local/share/garmin-zwift-sync" --gc-personal "$HOME/garmin-test/.venv/bin/gc-personal"` under the same nonblocking lock as processing. With `--activity-id ID`, verify a specific remote activity, even if previously verified. Without it, inspect the bounded recent list for virtual rides near an unverified SDK-passed job's distance and GMT start when available; download at most three candidates per invocation. Metadata is only a request filter, never proof. Only exact hash equality is recorded, with verification time and private activity ID. Already verified jobs do not trigger further automatic downloads. A miss does not establish that the activity is absent; the bounded list, changed remote bytes or missing metadata may prevent discovery. Repeat unmatched candidates may consume API quota; schedule conservatively, if at all. The dashboard displays historical proof, not live presence or duplicate-free status. No remote writes, deletes, credentials or FITs are published.


### Outdoor FIT preparation (optional)

Run `python outdoor.py --state-dir "$HOME/.local/share/garmin-zwift-sync" --gc-personal "$HOME/garmin-test/.venv/bin/gc-personal"` under the same runner lock. It retrieves a bounded recent activity list and downloads at most three uncached candidates per invocation. Both outdoor cycling metadata and a supported outdoor FIT profile with recorded GPS are required; unsupported or compressed FITs may be refused. Original bytes are stored unchanged by SHA-256, with a separate private SQLite index. The dashboard offers integrity-checked downloads using the existing opt-in download setting and a manual Strava upload link. It does not check Strava or determine whether a ride needs uploading. Previously manually uploaded rides may appear: do not upload duplicates. No Strava credentials, API calls or automatic uploads. Trial manually before scheduling; the separate list call adds API traffic.
