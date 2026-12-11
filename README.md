# Garmin Zwift Sync

Combine two recordings of the same indoor cycling session into a single FIT activity, retaining native Garmin training metrics and adding the virtual route recorded by Zwift.

**Status: experimental proof of concept. The read-only scanner and experimental local merge CLI are available on this branch. Automated account synchronization is not implemented.**

## Why?

When riding indoors with a Garmin cycling computer and Zwift, each application records different aspects of the same ride:

- Garmin: native training effect, exercise load, heart rate, stamina, performance condition and Connect IQ fields.
- Zwift: virtual route, elevation, distance and speed.

The goal is to combine actual recorded data from both sources without inventing measurements, duplicating rides or misrepresenting virtual cycling as outdoor cycling.

## Proposed workflow

1. Save the same ride in Zwift and on a Garmin device.
2. Obtain both original FIT files and keep immutable local backups.
3. Match activities by timestamps and overlapping sensor data; refuse ambiguous matches.
4. Preserve Garmin-native physiological and developer fields while integrating Zwift virtual route data.
5. Validate FIT integrity, time alignment and summary consistency.
6. Produce a separate output FIT for manual review and optional import.

Future versions may support authenticated downloads and controlled replacement in Garmin Connect. Remote writes and deletions are not implemented and must remain opt-in.

## Proof of concept

A manually merged activity from an Edge 840 and Zwift was successfully imported into Garmin Connect. The activity displayed the virtual map, distance and elevation together with native training effect, exercise load, heart rate, stamina, performance condition and Connect IQ data. Challenge counters were consistent with the replacement, and the displayed acute training load did not change immediately after import.

This is evidence from **one ride**, not proof of reliable challenge eligibility, aggregate training load behavior or compatibility with all devices. A second controlled ride and post-sync checks are still needed.

Initial test environment: Edge 840, Venu 4, KICKR CORE 2, Zwift on macOS and Garmin Connect. Dual ANT+/Bluetooth heart-rate broadcasting remains to be tested in this setup.

## Try the local inspection CLI

Requires Python 3.10+ and no third-party dependencies.

```bash
python fitcheck.py /path/to/garmin.fit /path/to/zwift.fit
python -m unittest -v
```

The command checks file integrity and reports activity summaries and a candidate time alignment based on overlapping power and cadence samples. It does not write or merge files or contact either service. Exit code 0 means the candidate passed the provisional matching thresholds; code 2 means validation failed or the match is uncertain. Only a restricted FIT subset is supported (single-session cycling, uncompressed timestamps). The threshold values are provisional, not validated across devices.

### Experimental read-only automation

With the official Garmin CLI installed and authenticated locally, run:

```bash
python sync_scan.py --zwift-dir "$HOME/zwift-inbox" \
  --state-dir "$HOME/.local/share/garmin-zwift-sync" \
  --gc-personal "$HOME/garmin-test/.venv/bin/gc-personal"
```

The scanner reads completed local Zwift FITs, requests a bounded list of recent Garmin activities, downloads only activities whose metadata identifies them as indoor cycling, and verifies the FIT classification before matching. It caches downloaded files by SHA-256, preserves originals, and reports only unambiguous one-to-one candidates. It does not merge or upload anything. The current Garmin list schema and type filter must be validated on a real native indoor activity; the tests use synthetic responses. Re-running scans is safe for originals; serialize runs to avoid cache races. Keep the state directory and scan output private.

For supported export options and the official Garmin Personal API, see [FIT downloads](docs/downloads.md).

## Experimental local merge

```bash
python fitmerge.py /path/to/garmin.fit /path/to/zwift.fit --output /private/path/merged.fit
```

This first implementation supports one Garmin cycling session with a single lap and uncompressed timestamps, paired with a Zwift virtual cycling activity. It checks manufacturer, activity classification, overlap, sensor alignment and virtual distance endpoints. It preserves original message order, native fields outside the explicit virtual-route update allowlist, and raw developer payloads. The output is a new file, never an overwrite.

The full Zwift summary supplies virtual distance, ascent and descent. Only the recorded overlapping route samples are copied; missing route samples are marked invalid, never invented. The Garmin timer duration and physiological metrics remain unchanged. The JSON report records overlap, distance endpoints, time differences and limitations. Other original native fields (including developer fields) may still describe trainer rather than virtual distance. The exact branch implementation was run locally against the original private proof-of-concept recordings, and reproduced the previously imported activity's core metrics, route sample count and native developer payloads. The resulting FIT passed structural/CRC checks; this is not yet a new Garmin Connect import or independent official SDK validation. This is intentionally experimental: independent FIT decoder validation and a fresh import test remain required before unattended use. Multi-lap Garmin rides, compressed timestamps and unusual routes are rejected for now.

No account writes, automatic deletion or upload are included.

### Independent validation (optional)

Install the official Garmin FIT Python SDK in a development environment, not on the always-on server unless needed:

```bash
python -m pip install garmin-fit-sdk
python sdkcheck.py /path/to/garmin.fit /path/to/zwift.fit /path/to/merged.fit
```

The independent decoder checks FIT integrity, selected native session and record fields, virtual totals, activity classification and GPS provenance. The command prints only pass/fail results, not coordinates or account/device identifiers. It complements (not replaces) raw developer-byte preservation checks. CI installs the SDK for a synthetic merge test. Real-file SDK validation and a fresh Garmin Connect import remain pending.

### One-shot scheduled preparation (experimental)

```bash
umask 077
python process_pending.py --zwift-dir "$HOME/zwift-inbox" \
  --state-dir "$HOME/.local/share/garmin-zwift-sync" \
  --gc-personal "$HOME/garmin-test/.venv/bin/gc-personal"
```

This command scans, prepares unambiguous local pairs and exits. SQLite records results per pair of source hashes and engine version, so completed and refused merges are not repeated. The original FITs and output are content-addressed and verified. A prepared output is not an uploaded or independently SDK-validated activity. It still requires review. The scanner itself currently rechecks local files and candidates, so its scan overhead remains to be optimized.

For Linux scheduling, run the command under `flock` to avoid overlapping scans, initially every five minutes. Do not enable a cron job before validating the real Garmin metadata and local Zwift inbox. No web server or persistent worker is required.

### Optional Flask dashboard

The dashboard reads only local SQLite job history. It does not start scans, contact accounts, upload FIT files or expose credentials, hashes or paths. It uses server-rendered HTML and local CSS, supports system dark mode and has no automatic polling.

On Linux/macOS, install the optional dependencies in a virtual environment and start a single worker bound to loopback:

```bash
python -m pip install -r requirements-dashboard.txt
export GZS_STATE_DIR="$HOME/.local/share/garmin-zwift-sync"
gunicorn --workers 1 --bind 127.0.0.1:8080 'dashboard:create_app()'
```

Open http://127.0.0.1:8080 locally. Port 8080 is an example; choose a free port. For remote use, keep loopback binding and use an authenticated SSH tunnel or an appropriately access-controlled private reverse proxy. The dashboard does not implement its own login; never expose it directly to the internet or an untrusted LAN. It is optional and may be stopped without affecting the CLI.

The displayed counts refer to processing jobs, not distinct rides or remote sync status. Missing or unavailable database states are shown explicitly. Resource consumption on ARM64 has not yet been measured.

## Roadmap

- [x] Manual proof of concept and initial Garmin Connect import
- [ ] Verify post-sync activity count and aggregate training load
- [ ] Repeat controlled indoor ride and test dual heart-rate broadcast
- [x] Initial read-only FIT inspection and candidate matching CLI
- [x] Experimental local merge with explicit field allowlist and raw byte checks
- [x] Reproduce the first proof of concept with the actual local merge CLI
- [x] Add optional independent Garmin SDK checker and synthetic CI test
- [ ] Verify SDK CI and validate real output with the SDK; support multiple Garmin laps
- [x] Initial synthetic inspection/matching tests
- [x] Initial synthetic merge and developer-field tests
- [ ] Expand regression coverage to other FIT profiles and devices
- [x] Garmin Personal API download smoke test and initial read-only scanner
- [ ] Validate Garmin scanner against live native activity metadata
- [ ] Automate local Zwift file transfer
- [x] Initial SQLite job state and one-shot local merge preparation
- [ ] Optimize repeated scans; validate scheduling, recovery and resource usage
- [ ] Package for Linux, macOS and Raspberry Pi with Docker
- [x] Initial optional read-only Flask dashboard
- [ ] Verify dashboard CI, measure ARM64 resource usage, add notifications

## Privacy and platform rules

Never commit personal FIT files, activity screenshots, account tokens, GPS tracks or device identifiers. Use synthetic fixtures for public tests. Keep original recordings and process personal activity data locally.

This project is not affiliated with Garmin, Zwift, Strava or Wahoo. Modified activity files may not be eligible for badges, challenges or other platform features. Follow each platform's rules; do not use the project to bypass challenge eligibility, falsify activities or claim duplicate credits. The tool will preserve virtual cycling classification and will not promise badge eligibility. Unofficial interfaces may change or be unavailable.

## Contributing

Issues and reproducible bug reports are welcome. Please use synthetic or fully sanitized examples, not original personal activities. See [the validation plan](docs/validation.md) for the initial acceptance criteria.

## License

MIT. See [LICENSE](LICENSE).
