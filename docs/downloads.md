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

The documented activity endpoints include GET /activitylist-service/activities/search/activities and GET /download-service/files/activity/{activityId}. The service is pull-only and cannot replace activities. Live authentication and downloads have not been tested yet.

Manual fallback: open the activity in Garmin Connect web and select Export Original from the settings menu. Extract the FIT from the ZIP if necessary.

## Zwift

The supported web export is https://www.zwift.com/feed → Just Me → activity → gear → Download FIT File. On macOS Zwift also stores original files in ~/Documents/Zwift/Activities/.

Reference: https://support.zwift.com/en_us/locating-your-activity-log-and-workout-files-BykKO63fr

An initial automated workflow can watch a local folder shared from the Mac to the Raspberry Pi. This avoids collecting Zwift login credentials or relying on undocumented authentication. An official automated cloud download interface has not been verified.

## Next steps

- Test the Garmin personal API against a fresh original activity.
- Determine the exact download response format and compare the FIT to the device original.
- Test local Zwift file transfer and completion detection.
- Keep remote modifications out of scope until separate validation.
