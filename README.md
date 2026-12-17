# Garmin Zwift Sync

Combine two recordings of the same indoor cycling session into a single FIT activity, retaining native Garmin training metrics and adding the virtual route recorded by Zwift.

**Status: v0.1.0-alpha — first public prerelease candidate.** Local preparation and read-only verification are implemented. Garmin Connect import/replacement is manual; no account uploads or deletions are implemented.

**[Quick start](docs/quick-start.md)** · [Changelog](CHANGELOG.md) · [Native Linux/Raspberry Pi setup](docs/native-setup.md) · [Security and privacy](SECURITY.md)

Start with two local original FIT files. No API credentials, dashboard or background service are needed to try the core.

## Design principles

**Lightweight · Self-hosted · Privacy-first · Open source**

- Designed for small home servers, including Raspberry Pi, without mandatory resident application processes.
- Local processing and storage; no mandatory hosted backend or telemetry.
- Native Python installation, with an optional Flask dashboard. Docker packaging is planned, not included in this alpha.
- Plain HTML/CSS, SQLite and scheduled CLI runs instead of heavy frontend frameworks or worker stacks.

See [architecture and resource targets](docs/architecture.md). These are project goals, not measured performance claims.

## Dashboard preview

Early preview of the optional Flask dashboard in dark mode, with no personal activity data. The current dashboard also shows import verification and operational status.

![Garmin Zwift Sync dashboard in dark mode](docs/assets/dashboard-dark.webp)

## Why?

When riding indoors with a Garmin cycling computer and Zwift, each application records different aspects of the same ride:

- Garmin: native training effect, exercise load, heart rate, stamina, performance condition and Connect IQ fields.
- Zwift: virtual route, elevation, distance and speed.

The goal is to combine actual recorded data from both sources without inventing measurements, duplicating rides or misrepresenting virtual cycling as outdoor cycling.

## Workflow

1. Save the same ride in Zwift and on a Garmin device.
2. Obtain both original FIT files and keep immutable local backups.
3. Match activities by timestamps and overlapping sensor data; refuse ambiguous matches.
4. Preserve Garmin-native physiological and developer fields while integrating Zwift virtual route data.
5. Validate FIT integrity, time alignment and summary consistency.
6. Produce a separate output FIT for manual review and optional import.

The optional loopback dashboard can offer integrity-checked FIT downloads with explicit opt-in; controlled replacement in Garmin Connect remains future work. Remote writes and deletions are not implemented and must remain opt-in. A separate read-only verifier can compare a Garmin-downloaded FIT with a local prepared output by exact SHA-256. The second real ride's imported FIT was downloaded via the official API and its hash matched exactly.

## Proof of concept

A manually merged activity from an Edge 840 and Zwift was successfully imported into Garmin Connect. The activity displayed the virtual map, distance and elevation together with native training effect, exercise load, heart rate, stamina, performance condition and Connect IQ data. Challenge counters were consistent with the replacement, and the displayed acute training load did not change immediately after import.

A second controlled ride on 2026-12-14 completed automatic Mac-to-Pi transfer, live Garmin retrieval, local matching and SDK validation (manually triggered scheduled runner), followed by successful manual replacement in Garmin Connect. The operator confirmed route, distance, ascent, native exercise load, training effect, stamina, nutrition/hydration and Connect IQ fields in the imported activity. The daily exercise-load chart showed one contribution after duplicate removal, with no visible acute-load change. Existing challenge progress remained visible, but eligibility and post-device-sync aggregate stability are not established. A subsequent real indoor ride was also prepared automatically with SDK validation and its manually imported FIT was independently verified by exact SHA-256. The combined processing/verification command was tested on the Raspberry Pi with no reported errors. These trials are not proof of compatibility across devices or post-device-sync aggregate stability. No personal FITs or screenshots are published.

Initial test environment: Edge 840, Venu 4, KICKR CORE 2, Zwift on macOS and Garmin Connect. Both recordings contained matching average and maximum heart rate on the second ride; the exact broadcast transport was not independently verified.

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

The scanner reads completed local Zwift FITs, requests a bounded list of recent Garmin activities, downloads only activities whose metadata identifies them as indoor cycling, and verifies the FIT classification before matching. It caches downloaded files by SHA-256, preserves originals, and reports only unambiguous one-to-one candidates. It does not merge or upload anything. A real native indoor download and a nonmatching ride rejection have been observed; automatic acquisition of matching real pairs has now been observed on Raspberry Pi. Re-running scans is safe for originals; serialize runs to avoid cache races. Keep the state directory and scan output private.

For supported export options and the official Garmin Personal API, see [FIT downloads](docs/downloads.md). To transfer local Zwift FITs from a Mac without cloud access, see the [macOS transfer guide](docs/macos-transfer.md).

## Roadmap

- [x] Manual proof of concept and initial Garmin Connect import
- [ ] Verify post-sync activity count and aggregate training load
- [x] Repeat controlled indoor ride with heart rate in both recordings
- [x] Initial read-only FIT inspection and candidate matching CLI
- [x] Implement experimental local merge and optional independent SDK validation
- [x] Initial synthetic inspection/matching tests
- [ ] Expand regression tests to cover merge and developer-field preservation
- [x] Garmin Personal API download smoke test and initial read-only scanner
- [x] Initial real native indoor retrieval and nonmatching ride rejection
- [x] Full automatic acquisition and preparation of a matching real pair
- [x] Implement one-way macOS FIT transfer (experimental)
- [x] Verify real Mac-to-receiver transfer and scheduling
- [ ] Add dry-run, local backup, duplicate detection and recovery workflow
- [x] Native installation and lightweight scheduled processing on Linux/Raspberry Pi
- [ ] Optional Docker distribution (ARM64/AMD64)
- [x] Optional Flask dashboard, SQLite state and notification implementation
- [x] Local real-pair preparation, duplicate-job prevention and dashboard display
- [x] Measure resource consumption on representative ARM64 hardware
- [x] Optional integrity-checked dashboard FIT download (local only)
- [x] Verify live dashboard display and local FIT downloads
- [ ] Verify post-sync replacement stability
- [x] Exact remote FIT hash match observed on second real ride
- [x] Observe scheduled exact import verification on the live Raspberry Pi
- [x] Smoke-test the combined runner manually on the live Raspberry Pi
- [ ] Confirm the migrated single-cron configuration during an unattended run
- [x] Optional combined read-only processing and verification with a single activity list per cycle
- [x] Dashboard verification history, notification outcomes and disk-space warning
- [x] Document private log rotation and migration from separate cron entries
- [x] Offline replacement decision model with synthetic tests
- [ ] Establish supported write access and validate assisted replacement

## Privacy and platform rules

Never commit personal FIT files, activity screenshots, account tokens, GPS tracks or device identifiers. Use synthetic fixtures for public tests. Keep original recordings and process personal activity data locally.

This project is not affiliated with Garmin, Zwift, Strava or Wahoo. Modified activity files may not be eligible for badges, challenges or other platform features. Follow each platform's rules; do not use the project to bypass challenge eligibility, falsify activities or claim duplicate credits. The tool will preserve virtual cycling classification and will not promise badge eligibility. Unofficial interfaces may change or be unavailable.

## Contributing

Issues and reproducible bug reports are welcome. Please use synthetic or fully sanitized examples, not original personal activities. See [the validation plan](docs/validation.md) for the initial acceptance criteria.

## License

MIT. See [LICENSE](LICENSE).

## Experimental development

See the [experimental features guide](docs/experimental.md) for the local merge, independent SDK checker, SQLite processing and optional Flask dashboard. For a combined hourly processing and exact import-verification check, see [native setup](docs/native-setup.md#optional-combined-preparation-and-verification). The dashboard distinguishes local preparation from historical exact verification; it cannot establish live activity presence. Remote account writes remain unsupported. See the [offline replacement plan](docs/replacement-plan.md) for the synthetic decision model and prerequisites.
