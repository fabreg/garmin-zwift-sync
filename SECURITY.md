# Security and privacy

This experimental project handles sensitive fitness and location information. Use only your own authorized account data. Keep original FITs, the private state directory, logs, API keys, bot credentials and screenshots of real activities outside the repository. Restrict their permissions to the intended user.

The local dashboard has no built-in authentication. Bind it to loopback; use an authenticated SSH tunnel or an explicitly configured access-controlled private proxy for remote access. Never expose it publicly or through Tailscale Funnel. FIT downloads and Telegram are opt-in. Telegram notification data leaves the host only when configured.

Report ordinary bugs with generated synthetic fixtures and a minimal sanitized reproduction. Never post credentials, activity IDs, coordinates, personal FITs, account/device identifiers or private hostnames in public issues. Report sensitive vulnerabilities privately using GitHub's private vulnerability reporting if enabled; otherwise open a minimal issue asking the maintainer for a private reporting channel, without including exploit or personal data details.

There is no production support or guarantee of account recovery. The alpha performs local preparation and optional read-only verification only. Review each real output before manual import, and keep immutable originals. Never rely on re-importing a FIT to restore badges, records, comments, IDs or training status.
