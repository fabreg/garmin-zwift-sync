# Architecture and design principles

## Lightweight, self-hosted, privacy-first, open source

Garmin Zwift Sync is designed for a small, already busy home server, including Raspberry Pi. The core must work without a web server, external database, message broker, JavaScript build system, or mandatory container runtime. No telemetry or hosted backend is required.

## Components

| Component | Proposed implementation |
| --- | --- |
| FIT processing | Python CLI, standard library where practical |
| Scheduling | cron (hourly initially), with flock on Linux to prevent overlapping runs |
| State | SQLite, local immutable originals and content-addressed outputs |
| Optional dashboard | Flask, Jinja templates, plain responsive CSS, system dark mode |
| Optional production web server | Gunicorn, initially one worker |
| Optional notifications | Telegram HTTPS, no separate resident process |
| Monitoring | Atomic operational snapshots, local dashboard disk check, optional log rotation |
| Distribution | Native Python environment first; optional Docker on ARM64 and AMD64 |

Core commands must exit after each run. Avoid downloading known FITs, rereading unchanged activity files and repeatedly attempting identical merges. Use bounded scans and cache state. A failed or ambiguous operation must not change an original file.

## Dashboard boundary

The dashboard is a separate optional process and dependency set. It must not be required for scheduling or FIT processing. Initially expose read-only operational summaries from SQLite, with no background polling jobs, no raw secrets in the UI and no third-party CDN resources. Use loopback binding by default; remote access requires explicit configuration and appropriate access controls, for example an authenticated private Tailscale deployment. Do not expose personal activity data publicly.

## Safety and integration

Garmin's personal API is read-only. Remote upload or replacement is not implemented and must be separately validated before opt-in. The Zwift cloud integration is pending authorization; local FIT acquisition remains independent. Preserve virtual cycling classification and provenance, and do not bypass platform challenge eligibility. Keep credentials and personal FIT files outside source control, with restrictive filesystem permissions.

## Resource acceptance targets

* No mandatory resident application process when dashboard is disabled.
* No external database, broker or worker daemon.
* Target peak RSS below 100 MiB for ordinary single-ride processing; measure before claiming success.
* Measure idle dashboard RSS, total CPU time, elapsed time and peak RSS on representative ARM64 hardware, with realistic FIT sizes and both cold and warm caches.
* Report measured results, hardware, Python version and input sizes rather than promising a fixed memory figure.

These are design decisions and provisional targets, not implemented features or measured benchmarks. First validate the merge engine independently and with a second real ride; then integrate incremental processing, state, scheduling and the optional dashboard.

The combined scheduled command can share one lazy, in-memory recent Garmin list between processing and import verification. Do not retain activity-list responses across separate invocations. Verification still downloads candidate FITs and compares exact bytes by hash; it is independent of upload eligibility.
