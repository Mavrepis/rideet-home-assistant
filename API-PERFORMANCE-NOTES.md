# Rideet Performance API investigation — 19 October 2026

The existing login and GPS path has been verified by the account owner. This
follow-up investigates additional read-only data; no account credentials were
available in the development environment and no live Performance request was
made. Do not mistake static recovery or mocked tests for account-specific proof.

## Evidence

Static analysis of Android 6.1.8 ARM64, libapp.so SHA-256
`11e56b0188860dcee4670974880add91c5efdc3c9148f8e72f254ebc163feab8`.
Blutter identifies Dart 3.9.2. Route fragments and relevant SQLite schemas were
also checked in the downloaded 6.3.8 package, versionCode 259. No app code was
executed. Third-party APK downloads are research inputs, not distributed assets.

Primary behavioral reference:
https://support.rideet.com/en/roneuserguide.html
(Performance & Trips, Trips and sessions, Synchronize session data).

Recovered app call sites in `package:rideetapp/src/rideet_api.dart`:

| Read | Response fields used | Recovery |
| --- | --- | --- |
| GET `/v1/user/motorcycles/data` | `garage[].id_user`, `id_user_garage`, `id_rideet_box`; `boxes_status[].last_contact_time_ms` | `getUserMotorcyclesData`, 0xb85f50 area; status parser 0xb8d2dc area |
| GET `/v1/trips/{id_user}` | `data.sessions`, `data.trips`, `data.tripsSessionsLinks` | `getUserTripsData` at 0xa81bd8; `updateTripsData` at 0xa7ab54 passes the REST user ID from garage, not Firebase UID or vehicle ID |
| GET `/v1/box/{id_user_garage}/moto-battery-last?id_moto_batt_last=0` | `data.moto_batt_info[]` | `getLastMotorcycleBatteryInfo` at 0xa6f768; its parser starts at 0xa705b0; cursor 0 reads existing records |

These are reads authenticated with the existing account's Rideet token. IDs come
only from that account's own garage. No account/vehicle enumeration is attempted.
Optional HTTP 403 remains a restricted feature response rather than forcing
reauthentication; HTTP 401 still permits the normal token-renewal retry.

## Battery response correction (0.3.0b2)

Tracing the app’s `getLastMotorcycleBatteryInfo` row mapper at **0xa70f84**
confirms the raw JSON keys `id_moto_batt_info`, **`id_user_moto`**,
`unix_time_ms` and `voltage_mv`. The constructor assigns `id_user_moto` to
its vehicle field; the local database writer renames that field to
`id_user_garage`. Version 0.3.0b1 mistakenly checked the local database key
on raw API rows and discarded valid samples. Version 0.3.0b2 accepts both
forms and rejects conflicts. The battery endpoint itself was unchanged.

An API-shaped test with 12,300 mV and a millisecond measurement timestamp
reproduces the old unknown state. The fixed client/coordinator/sensor path
exposes 12.3 V with the original measurement date, while an empty trip diary
still yields unknown performance values. These are simulated response tests;
battery voltage and its dashboard display have since been confirmed on one live installation.

## Trip and session matching (0.3.0b5)

The trip parser now also accepts `id_user_moto` on individual rows. Its use
on the battery endpoint is confirmed, while its use on the trip endpoint
remains a hypothesis. A synthetic response using only that alias reproduces
zero trips and unknown maxima on b4. The b5 HTTP fixture covers both the
empty diary and the alternative identifier with all four measurements.
No additional API requests are made. Compare the raw row counts in the admin
diagnostics with the deduplicated counts for each bike before attributing
missing readings to the account plan.

## Trip explorer (0.3.0b6)

Version 0.3.0b5 confirmed trip counts and overall records on a live installation.
Use the explicitly linked session and trip IDs from `tripsSessionsLinks` or a
direct session `id_trip`. Ignore contradictory membership and never infer links
from timestamps. The all-time reducer still includes eligible unlinked sessions.
The latest trip is selected by start time. Ride and session projections exclude
file URLs, coordinates and raw API rows. The tracker-authorized `rideet/trips`
command returns at most 50 trip summaries and 25 selected session details per
request. The vehicle list contains aggregate counts and record links only.

## Interpretation

The Performance page computes maxima from the local `ra_sessions` table populated
by the trip response. `getOverallTopPerformance` (reducer.dart, 0xa9716c) selects
MAX(top_speed), MAX(max_acceleration), MAX(ABS(max_deceleration)), and positive/
negative lean extremes, restricted to the selected garage ID and
`exclude_from_max_values = 0`. The integration uses that eligibility flag and a
single absolute lean magnitude, avoiding the app's configurable orientation.

The app's Performance detail types label speed as km/h, acceleration as g and
lean as degrees. Its session map reads these aggregate fields directly into the
same database used by the Performance gauges; no conversion from metres per
second is applied here. Distance is `distance_m / 1000`; duration is the cloud
`duration_s`; motorcycle voltage is `voltage_mv / 1000`. Times use the named
millisecond fields and retain UTC/HA timezone handling.

Missing values are not zero. Non-finite numbers and booleans are rejected. A
valid zero remains zero. Session/trip IDs are deduplicated, and foreign garage
rows are discarded. A battery reading requires a valid measurement date and
matching garage ID. Summaries refresh every 15 minutes; trip details are paginated in 0.3.0b6.

## Implemented in 0.3.0b1

- Performance summary, recent trip list, voltage/date and tracker contact in the
  existing Rideet panel.
- HA sensors for speed, lean, acceleration, braking, trip count and battery V.
- Optional endpoint failures handled separately from working GPS tracking.
- Account/session secrets never sent to the frontend or included in errors.
- Existing tracker permissions protect new dashboard data as well as history.

## Remaining work and limits

Detailed telemetry is a separate data path: tracker Wi-Fi → Rideet phone app →
cloud upload. The app exposes downloads/decimated session data and CSV/GPX export,
but this release does not implement those file reads or telemetry charts. The
security GPS trail must not be used to invent sensor telemetry.

Other app code contains Drag Mode results/status, device/Key battery tables,
TPMS data and maintenance features. Their presence does not establish account
entitlement or hardware support. They require separate route/schema validation.
This integration does not activate Drag Mode, start streaming, wake the tracker,
change calibration, enable subscriptions, or bypass feature restrictions.

If all new data is absent, first compare the Rideet app's cloud trip diary and
completed sync state. Check the linked session count if individual records are missing. Do not share passwords, tokens, HA storage files, or raw
trip responses; they can contain private locations and session-file URLs.
