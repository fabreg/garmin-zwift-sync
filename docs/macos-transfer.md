# Local Zwift FIT transfer from macOS

Experimental, one-way transfer over SSH/rsync. No Zwift account access, no additional daemon, no deletion or remote activity upload. Python 3.10+ and rsync must be available on the Mac; the receiving Debian/Raspberry Pi needs SSH and rsync. Use a regular non-root account and a trusted private network (or authenticated private VPN).

## 1. Prepare the receiver

On the Debian/Raspberry Pi, create a private inbox (outside the repository):

```sh
mkdir -p "$HOME/zwift-inbox"
chmod 700 "$HOME/zwift-inbox"
```

Verify SSH works from the Mac, using your receiver username and hostname. Set up a dedicated SSH key if needed and verify the host fingerprint independently before accepting it. Never disable host key verification. The one-shot sender requires an existing trusted host key and working noninteractive key authentication. Do not copy private keys into the repository. Do not open SSH to the public internet solely for this purpose.

## 2. Dry run on the Mac

Clone or update this repository on the Mac. Check the actual Zwift folder and Python version:

```sh
ls -ld "$HOME/Documents/Zwift/Activities"
python3 --version
cd "$HOME/garmin-zwift-sync"
python3 transfer_zwift.py
```

If macOS asks for Documents access, grant it only to the trusted terminal/runtime that needs it. The default lookback is two days by file modification time, not ride date; use --days if needed. Only regular, stable FIT files with a valid length/CRC, supported parser format and virtual cycling session are staged. Files modified within 30 seconds are deferred. Zwift's inProgressActivity.fit is always excluded, even when old or apparently valid. Valid virtual cycling sessions without any timestamped activity records are counted as `empty` and not transferred. Corrupt FITs count as `invalid`; the remaining files are still processed. No arbitrary minimum ride duration is imposed. The output shows counts only; a dry run makes no network requests and retains no staged files.

## 3. Test the actual transfer

Replace USER and HOST with your own receiver account and host (DNS name or IPv4). The trailing slash denotes the private inbox.

```sh
python3 transfer_zwift.py --destination USER@HOST:zwift-inbox/ --send
```

Use a relative path under the receiver's home or a simple absolute path. Existing files are not overwritten. The destination name is the SHA-256 of the original bytes, so repeated sends of the same file are skipped by rsync. By default rsync writes a temporary file then renames it; the receiving scanner also waits for stability and checks integrity. A completed transfer means rsync exited successfully, not that every file was newly copied or that any activity was merged. Inspect the receiver privately and run the sender again to confirm there is only one copy per content hash. A nonzero exit indicates invalid source files or a transfer error; successful files may already exist, and retrying is safe. No source file is modified.

This is a recent-file transfer, not a general archive or guaranteed catch-up service. If the Mac was offline for longer than the lookback, explicitly increase --days. Receiver files are retained; manage archival separately. Keep the inbox private and do not allow untrusted users to modify it. Existing receiver files are skipped, not independently reverified by rsync; the downstream scanner validates FIT contents. A full real Mac-to-receiver transfer and repeat-transfer deduplication have been observed on one installation; repeat this test on your own setup.

## 4. Optional launchd scheduling (after manual success)

For a logged-in Mac user, save the following as ~/Library/LaunchAgents/io.github.fabreg.garmin-zwift-sync.transfer.plist. Replace the three placeholders with the actual absolute Python path (3.10+), repository path, and destination. Use the same command that passed the manual test. Do not put keys or secrets into the plist.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>io.github.fabreg.garmin-zwift-sync.transfer</string>
  <key>ProgramArguments</key>
  <array>
    <string>/ABSOLUTE/PATH/TO/python3</string>
    <string>/ABSOLUTE/PATH/TO/garmin-zwift-sync/transfer_zwift.py</string>
    <string>--destination</string>
    <string>USER@HOST:zwift-inbox/</string>
    <string>--send</string>
  </array>
  <key>StartInterval</key>
  <integer>300</integer>
  <key>ProcessType</key>
  <string>Background</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key>
    <string>/usr/bin:/bin:/usr/sbin:/sbin</string>
  </dict>
</dict>
</plist>
```

Validate and load as the logged-in user (not sudo):

```sh
plist="$HOME/Library/LaunchAgents/io.github.fabreg.garmin-zwift-sync.transfer.plist"
plutil -lint "$plist"
launchctl bootstrap "gui/$(id -u)" "$plist"
launchctl kickstart "gui/$(id -u)/io.github.fabreg.garmin-zwift-sync.transfer"
launchctl print "gui/$(id -u)/io.github.fabreg.garmin-zwift-sync.transfer"
```

Check the actual receiver contents and job exit status. Documents-folder privacy permissions and SSH key availability may differ under launchd; validate both before relying on scheduling. The Mac must be awake and the user logged in; no promise of execution while asleep. If the system rsync is unsuitable, configure an appropriate trusted executable via PATH. Disable with:

```sh
launchctl bootout "gui/$(id -u)/io.github.fabreg.garmin-zwift-sync.transfer"
```

The receiver can run its separate one-shot scanner after the copy. See [native setup](native-setup.md). This guide does not enable any scheduled jobs automatically.

## Troubleshooting transfer failures

On rsync failure, the report includes its numeric exit code. For local troubleshooting only, append `--diagnostics` to the sender command (or its launchd ProgramArguments) to print the original rsync stderr. It may contain private paths or hostnames: keep logs private, remove the option after diagnosis, and redact identifying information before sharing. This option does not change file selection, authentication, host verification or transfer behavior.
