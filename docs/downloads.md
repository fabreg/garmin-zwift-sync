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

The documented activity endpoints include GET /activitylist-service/activities/search/activities and GET /download-service/files/activity/{activityId}. The service is pull-only and cannot replace activities. Initial live authentication and download were successfully tested on Debian using the Garmin personal API CLI. Listing activities and downloading a previously imported merged activity succeeded. The response was a ZIP archive with one FIT entry. The extracted FIT and the local pre-upload merged FIT had identical file sizes and SHA-256 digests, confirming byte-for-byte preservation for this single imported activity. Recovery of a fresh native Edge FIT remains unverified.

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

An initial automated workflow can watch a local folder shared from the Mac to the Raspberry Pi. This avoids collecting Zwift login credentials or relying on undocumented authentication. An official automated cloud download interface has not been verified.

## Next steps

- Test the Garmin personal API against a fresh original activity.
- [x] Confirm ZIP response containing a FIT entry for one imported activity.
- [x] Compare downloaded FIT bytes with the uploaded merged FIT using SHA-256.
- Compare a fresh native Edge export with the device original.
- Test local Zwift file transfer and completion detection.
- Keep remote modifications out of scope until separate validation.
