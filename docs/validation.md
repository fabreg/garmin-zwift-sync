# Validation plan

## Scope

The current proof of concept covers one indoor ride recorded separately by an Edge 840 and Zwift. It is not a production-ready sync service. Do not upload personal activity files or screenshots to this repository.

## First ride

- [x] Import merged FIT manually in Garmin Connect.
- [x] Confirm virtual route map, distance and ascent are visible.
- [x] Confirm native aerobic/anaerobic training effect, exercise load, heart rate, stamina, performance condition and Connect IQ fields are visible.
- [x] Confirm observed challenge counters are consistent with one replacement (not a guarantee of eligibility).
- [x] Confirm displayed acute training load remains unchanged immediately after import.
- [ ] Confirm one activity remains after device synchronization and verify aggregate load again.

## Second controlled indoor ride

1. Record baseline acute training load, device priority and activity count before starting.
2. Broadcast HR from the wearable; check live heart rate in both Zwift and Edge. Use Zwift as the trainer controller and Garmin as a recorder.
3. Save both activities, sync the Edge, and record its native training metrics and aggregate load.
4. Obtain both original FIT files (prefer web export over USB) and preserve them unchanged.
5. Produce a separate merged FIT; validate alignment, field preservation, checksum, virtual classification and summary/record consistency before any import.
6. If the user chooses to replace an activity, back it up first and use a manual import with a documented rollback path. Never count the same ride twice.
7. Compare metrics and activity count immediately and after syncing both Garmin devices. Review exercise-load detail if available; unchanged aggregate load alone cannot establish that the replacement contributes correctly.
8. Verify challenge eligibility according to the platform's rules; do not treat acceptance of modified files as official support.

## Local CLI acceptance criteria

- Refuse corrupted files, incompatible activity types and ambiguous matches.
- Preserve original files and Garmin-native developer fields.
- Never fabricate missing sensor data or virtual coordinates.
- Preserve virtual cycling classification.
- Align records using timestamps and overlapping sensor streams; account for pauses and differing durations.
- Report source provenance and any differences in time, distance, altitude, laps and speed summaries.
- Verify output FIT integrity and independently decode output for field-level comparison.
- Use generated synthetic fixtures for public regression tests.
- No credentials, account changes or remote writes in the initial release.

## Remote synchronization gate

Only investigate authorized export/download interfaces first. Automatic account changes require an explicit opt-in, dry-run, duplicate checks, local backups, manual recovery instructions and separate validation. Do not attempt to bypass access controls or platform eligibility requirements. Outdoor activities must never be treated as candidate virtual rides.
