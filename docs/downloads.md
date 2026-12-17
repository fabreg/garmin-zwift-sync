# Obtaining original FIT files without USB

## Garmin Connect

Garmin documents a Personal API for individual access to your own data, including original activity files. This is a read-only (pull) interface.

1. In Garmin Connect web, open account settings and Personal API Key.
2. Generate a key with a suitable expiry; keep it in a local secret store. Do not send it in an issue, commit or chat.
3. Exchange the key for an access token using the official Personal API token endpoint. Access tokens expire after 24 hours or when the personal key expires.
4. Use the documented activity list and download endpoints to retrieve the original activity file. Verify response format and FIT integrity before processing.

Official references:
- https://developer.garmin.com/gc-developer-program/personal/personal-api/
- https://developer.garmin.com/gc-developer-program/personal/personal-faq
- https://developer.garmin.com/gc-developer-program/personal/swagger-docs/

The documented activity endpoints include GET /activitylist-service/activities/search/activities and GET /download-service/files/activity/{activityId}. The service is pull-only and cannot replace activities. Initial live authentication and download were successfully tested on Debian using the Garmin personal API CLI. Listing activities and downloading a previously imported merged activity succeeded. The response was a ZIP archive with one FIT entry. The extracted FIT and the local pre-upload merged FIT had identical file sizes and SHA-256 digests, confirming byte-for-byte preservation for this single imported activity. A subsequent live trial retrieved and matched a fresh native indoor recording on Raspberry Pi. This does not establish support for all Garmin devices.

Example (after local authentication):

```bash
gc-personal activities --limit 5
gc-personal activity-download ACTIVITY_ID -o test.zip
unzip -l test.zip
```

Keep downloaded archives and FITs outside the public repository.

Manual fallback: open the activity in Garmin Connect web and select Export Original from the settings menu. Extract the FIT from the ZIP if necessary.

## Zwift

The supported web export is https://www.zwift.com/feed → Just Me → activity → gear → Download FIT File. On macOS Zwift also stores original files in ~/Documents/Zwift/Activities/.

Reference: https://support.zwift.com/en_us/locating-your-activity-log-and-workout-files-BykKO63fr

### Automated local transfer (preferred)

The documented cloud export is a manual fallback. Zwift's [European terms](https://support.zwift.com/en_us/terms-of-service-for-users-in-europe-ryVA3WpbB) restrict automated access, and its [terms FAQ](https://support.zwift.com/en_us/zwift-terms-of-service-faq-S11VRRTV) asks users to obtain written consent for bot use. Do not implement unattended website login, scraping or unofficial download endpoints without authorization.

Instead, copy the locally generated FIT files from the Mac to a private inbox on the Raspberry Pi using a one-way file synchronization service or scheduled SSH/rsync transfer. The Mac only needs to be awake until the transfer has completed; after that, the Raspberry Pi can process the ride independently.

- Source: `~/Documents/Zwift/Activities/` on macOS.
- Destination: private `zwift-inbox/` on the Raspberry Pi (outside the repository).
- Transfer only FIT files, without propagating deletions or overwriting immutable backups.
- Ensure incomplete files are not processed: use atomic destination writes where possible, then allow the scanner to verify the FIT length and checksum.
- Run the local scanner against the destination inbox and use the SHA-256 cache to deduplicate repeat transfers.
- Validate a real ride from Mac to Raspberry Pi before enabling unattended processing.

An authorized cloud integration may be investigated separately if Zwift grants permission. Manual web export remains supported. An experimental one-shot sender and optional launchd configuration are available in the [macOS transfer guide](macos-transfer.md). Real transfer and end-to-end preparation have since been observed on one macOS/Raspberry Pi setup.

## Next steps

- [x] Retrieve a fresh native indoor activity through the Garmin Personal API.
- [x] Confirm ZIP response containing a FIT entry for one imported activity.
- [x] Compare downloaded FIT bytes with the uploaded merged FIT using SHA-256.
- Compare a fresh native Edge export with the device original.
- [x] Test local Zwift file transfer and completion detection on one real setup.
- Keep remote modifications out of scope until separate validation.
