# Changelog

## v0.1.0-alpha — first public prerelease candidate

### Included

- Local inspection, matching and merge of separately recorded Garmin indoor cycling and Zwift virtual FITs; ambiguous or unsupported pairs are refused.
- Preserve original FITs and produce a separate, content-addressed output. Preserve native Garmin fields outside the virtual-route allowlist, including raw developer payloads.
- Independent Garmin FIT SDK validation (optional dependency, recommended before any real manual import).
- Private SQLite job history, integrity-checked files, incremental matching and SDK-validation caches.
- Optional read-only Garmin Personal API acquisition and exact SHA-256 verification of a manually imported FIT; a combined hourly command shares one bounded activity-list request.
- Optional one-way local macOS transfer over SSH/rsync, Flask dashboard, private Telegram notifications and documented log rotation.
- Local-only workflow without accounts, plus optional scheduled Linux/Raspberry Pi deployment.

### Known limitations

- Experimental restricted FIT subset; real testing is limited to one device setup. Compressed timestamps, unusual routes or incompatible laps may be refused. No guarantee of training metrics, challenge eligibility or platform acceptance on other setups.
- Import and replacement in Garmin Connect remain manual and at the operator's discretion. No Garmin or Strava upload/delete calls, no Zwift cloud automation, and no outdoor workflow.
- Exact import verification records historical byte equality only; it cannot establish live presence, absence, duplicate-free status or training-load recovery after device sync.
- Telegram delivery is best effort. A Mac-based sender needs the machine to be awake until transfer completes. Garmin Personal API access and an independently configured compatible CLI are optional prerequisites for acquisition and verification.
- Native Python distribution only; Docker images, packaged executables and fully automated installers are not part of this release.

See the [quick start](docs/quick-start.md), [native setup](docs/native-setup.md), [validation plan](docs/validation.md) and [security guidance](SECURITY.md).
