# Rideet for Home Assistant

Unofficial Rideet One integration. Sign in from Home Assistant’s configuration
screen to see your vehicles on a map, explore reported GPS history, and view
cloud trip summaries, performance maxima and battery voltage. Runs inside Home
Assistant; no MQTT broker, separate bridge or always-on computer is needed.

**Version 0.4.0b2 — beta.** GPS, battery, recorded trips and all four overall
records have been verified on one live installation. Available data depends on
your device, account features and the rides synced to Rideet.

Public repository: [Mavrepis/rideet-home-assistant](https://github.com/Mavrepis/rideet-home-assistant).

## Maintenance

Open **Rideet → Maintenance** and select a bike. The panel groups manually
entered services by schedule. **Upcoming** and **Past target** use the Rideet
distance estimate for mileage tasks and Home Assistant’s local month for
calendar tasks. Choose a target to inspect an individual occurrence. A past
target means the record is still open, even if the work was done elsewhere.
If distance is unavailable, mileage targets stay open and calendar tasks
still show their due status. **Completed** shows recorded work.

The tab reads the cloud when opened, on Refresh and every five minutes while
visible. It requires permission to view the bike tracker. Only HA administrators
with vehicle control permission can submit edits. Every change has a review
step. Keep the Rideet app closed for edits to the same bike while saving.

- **Add task** lets you choose mileage in km or a calendar month. Leave
  recurrence blank for one service. For a recurring calendar task, choose
  the first due month and enter the interval in months (24 for two years).
  Rideet stores the age of the bike in months, so calendar tasks require a
  registration date in Rideet. The panel uses whole calendar months. App
  alerts can vary because Rideet also uses 30-day periods to estimate age.
  There is no exact day or time for these reminders.
- Recurring schedules include occurrences up to the first target at or
  beyond 500,000 km or 20 years from creation. Requests over 2,000 occurrences
  or beyond Firestore's document limit cannot be saved. Engine-hour creation
  is outside this beta.
- **Complete** records the actual service mileage in km and local date/time for
  just the selected occurrence. It leaves the odometer alone.
- **Correct reading** sends an absolute reading to Rideet. Miles are converted
  to whole kilometres before confirmation. This changes Rideet's estimate,
  never the physical instrument. The panel checks the latest baseline before
  submission. Rideet has no known conditional write for this operation, so
  avoid simultaneous corrections from other clients.

Task creation commits a new interval and appends its events atomically.
Completion sends the shared events array with only the selected entry's
completion fields changed. Both operations require the current document version.
Conflicts stop the save. After an interrupted request, refresh and check the
Rideet app before trying again. There is no automatic cloud undo.
The private write interfaces have been tested with simulated requests. Confirm
your first real change in Rideet. No task, mileage or history changes run at startup.

## What you get

- An automatic **Rideet sidebar page** with current location, a reported GPS trail,
  vehicle selection, date filters, and an interactive position timeline.
- A **Trips & records** view with paged trips, session details, charts and
  personal records. Seven latest-trip sensors complement the original six numeric sensors.
- Rideet app icon and wordmarks bundled for Home Assistant light/dark themes.
- A local archive of reported GPS fixes: 30 days by default, configurable from
  1–90 days, with a maximum of 50,000 fixes per vehicle.
- One `device_tracker` per Rideet-equipped vehicle, usable in the Map dashboard
  card and Home Assistant zones.
- One **Last location** timestamp sensor per vehicle, showing when Rideet
  recorded the GPS fix.
- Automatic token renewal, an email-code step for Rideet account verification,
  and a reauthentication prompt if the saved session is revoked.
- Discovery of vehicles added to the account after setup.
- Last fixes and incremental GPS cursors preserved across restarts.
- Configurable cloud polling: 60–3600 seconds; default 300 seconds (5 minutes).

This integration reads locations already reported to Rideet's cloud. A successful
poll does not mean the GPS fix is new. It does not wake the tracker, enable live
tracking, or send a GPS-refresh command. It does not control the motorcycle.

## Requirements

- Home Assistant Core **2026.10.0 or newer**. Tested on 2026.10.2.
- A Rideet account whose email/password login works in the Rideet app.
- A Rideet-equipped vehicle associated with that account and a working Rideet
  service/subscription as required by Rideet.
- Internet access from Home Assistant to Rideet and Google's Firebase services.

For **Sign in with Apple/Google** accounts, use Rideet's own password-reset flow
with the **same account email**, then confirm the password login in the app shows
the existing vehicles. Apple accounts may use an Apple private-relay email.
Do not create a different account. Native Apple/Google browser login is not
implemented here. Firebase-level MFA is also not implemented; Rideet's own email
verification has a separate setup step.

## Install through HACS

1. In HACS, open the three-dot menu and select **Custom repositories**.
2. Add `https://github.com/Mavrepis/rideet-home-assistant` with type **Integration**.
3. Find **Rideet**, download the latest **main** revision and restart Home Assistant.
   If using beta releases, choose **0.4.0b2** or newer when available.
4. Open **Settings → Devices & services → Add integration → Rideet** and sign in.
5. If asked, enter the verification code sent by Rideet to your email.

This is a custom HACS repository. Inclusion in the default catalog is a separate
review process.

## Manual installation

Download and extract the source ZIP from the repository or release page.

1. Extract the ZIP.
2. Copy the entire `custom_components/rideet` directory into your Home Assistant
   configuration directory, producing:

   ```text
   /config/custom_components/rideet/__init__.py
   /config/custom_components/rideet/manifest.json
   /config/custom_components/rideet/config_flow.py
   ```

   Keep all files in that directory, including `translations`. Create
   `custom_components` if it does not exist. On Home Assistant OS, Samba or an
   editor with configuration-file access can be used to copy the folder. For
   Container installations, use the host directory mounted as `/config`.
3. Restart Home Assistant.
4. Open **Settings → Devices & services → Add integration → Rideet**.
5. Enter the same email and password that worked in the Rideet app.
6. If asked, enter the verification code sent by Rideet to your email.

The account is checked during setup. An empty garage is allowed; a tracker will
appear when a Rideet-equipped vehicle is subsequently detected. Vehicles without
a Rideet device are skipped.

## Upgrade from an earlier beta

Replace the entire `/config/custom_components/rideet/` folder with the updated
folder in this download, including `frontend/` and `brand/`, then restart Home
Assistant and refresh its browser/app. Keep the existing integration entry;
your saved login and tracker entity IDs are preserved. If the old screen stays
cached, reload the Home Assistant frontend.

Open **Rideet** in the sidebar. Each device also has a link to this view. When upgrading from a cache without history, the integration performs one
cached-location read from cursor 0 to recover available older fixes. Existing
history caches continue from their saved cursor.

## Friendly vehicle names

The Rideet page follows the names you set in Home Assistant. To rename a vehicle,
open its tracker (listed under Sensors on the Rideet device page), choose its
settings, and edit the **Name**. For example, set it to **Yamaha Tracer 7**. You
can also rename the Home Assistant device itself. A custom tracker name takes
priority over a custom device name.

The name is used in the vehicle picker, Vehicle location heading, and map popup.
Select **Refresh** on the Rideet page to see a rename immediately, or wait up to
30 seconds for the view's automatic refresh. Renaming does not change the cloud
vehicle ID, entity ID, or stored location history.

## Performance, trips and battery

### Trips & records (0.3.0b6)

Open **Rideet → Trips & records**. Choose a ride, a chart bar or a dated record
to inspect a trip. Use **Older**, **Newer** or the page picker to browse the full
cloud diary, 12 rides at a time. The chart compares that page from oldest to
newest by start date. Each bar covers one full trip. Multi-day labels show both dates. Choose a measurement to change the chart. Each dated record opens the
newest linked trip that reached that value. Unlinked records stay visible.

Expand a session to see its measurements and open its individual GPS window.
On long trips, choose a session range or select **Latest** to jump to the last
page. Trip sensors describe the complete Rideet trip, even if it spans months.
Record card dates refer to the start of the linked trip. Lean uses sensor signs by default.
Choose which sign represents left for this installation if you know the
orientation. This is a temporary display setting and resets on a bike change.
Average speed divides reported distance by reported duration, which may include
stops. Each maximum uses eligible sessions only. Missing data stays unknown.

**View on map** filters the local GPS archive to the recorded start and end.
Use **Back to trip** to return or **Clear filter** to restore normal map controls.
Trip and session map buttons appear only when the local tracker archive has
fixes inside that exact interval. A single fix is labeled **View GPS point**.
A long trip can contain parked fixes between sessions, even when individual
sessions have no saved positions. Earlier trips may predate the GPS archive.
This view cannot reconstruct the exact route between reported fixes.

The newest dated trip supplies distance, duration, average speed, top speed,
maximum lean, acceleration and braking sensors, each with a `trip_start`
attribute. Newer rides with missing data never inherit an older ride's records.
Trip details use the existing cloud poll. The panel reads one page at a time
from Home Assistant memory and checks tracker permissions on every request.

### Trip matching and diagnostics (0.3.0b5)

Trip and session rows can identify a bike with either `id_user_moto` or
`id_user_garage`. When both are populated they must agree. Each of the four
performance sensors uses the valid values available for its own measurement.
A session counts towards records only when `exclude_from_max_values` is explicitly
zero or false. A real zero is displayed. Missing measurements stay unknown.

If the app lists rides but the panel is empty, check **Recorded trips** in HA.
Its attributes show the matched session count, the eligible and excluded counts,
and which known performance fields were present in eligible sessions. A field
may be present but empty or invalid.

For more detail, an administrator can use **Settings → Devices & services →
Rideet → ⋮ → Download diagnostics** on the integration entry. The Rideet report
uses the latest poll and makes no additional requests. Each anonymous vehicle
report includes the following when the trip request succeeded.

| Result | Interpretation |
| --- | --- |
| `received_trips` and `received_sessions` are zero | The account response contained empty lists. |
| Rows received but none matched | Check the bike selection and ID mapping. Received counts include other bikes and duplicates. Matched counts require a record ID and are deduplicated. |
| Matched sessions but none eligible | Check `excluded_sessions` and `unclassified_sessions` (missing or unrecognized eligibility flag). |
| Eligible sessions but no `performance_fields` | None of the five recognized measurement keys were present. Account features, sync or a schema change may explain this. |

A restricted request has status `restricted` and no counts. The Rideet report
omits names, identifiers, trip details, URLs, credentials and measurements.
Keep the complete HA diagnostics download private as it includes system metadata.

### Battery beside the location (0.3.0b3)

A fixed voltage card is always visible above the map, beside the vehicle location
and latest GPS timestamp. On narrow screens it sits immediately below that row.
It shows the last measured voltage, a text status, and the original sample time.
The battery stays visible when browsing trips.

Default bands for a **12 V lead-acid battery**:

| Display | Voltage |
| --- | --- |
| Red — Low voltage | Below 12.0 V |
| Yellow — Getting low | 12.0 V up to, but not including, 12.6 V |
| Green — OK voltage | 12.6 V or higher |
| Grey | Missing, undated, unavailable, over 24 hours old, or inconsistent future timestamp |

Thus a recent 12.3 V reading is yellow. These are configurable display bands;
voltage depends on battery type and whether it is charging. See the manufacturer's
[voltage guidance](https://www.yuasabatteries.com/about/events-news/news/new-battery-when-to-replace/).

Change **Battery: red below (V)** and **Battery: green from (V)** under
**Settings → Devices & services → Rideet → Configure**. The green threshold must
be greater than the red threshold. Settings apply to this Rideet account and
appear at the next dashboard refresh, without restarting or fetching new data.
This display uses the existing cloud reading and does not add tracker requests.


**Battery fix in 0.3.0b2:** accepts Rideet’s API vehicle key `id_user_moto`,
which the app stores as `id_user_garage` locally. This corrects valid voltage
readings being silently ignored. The first fetch runs on integration startup;
you do not need to wait for the next 15-minute interval after restarting.

Version **0.3.0b1** adds a Performance & Trips section below the map and six
Home Assistant sensors per vehicle:

- Top speed (km/h), maximum lean magnitude (degrees), maximum acceleration and
  braking (g), calculated from the cloud session summaries.
- Recorded trip count.
- Latest reported motorcycle battery voltage (V), with its measurement time.

The dashboard lists cloud trips with their start time, distance
and duration. It also shows the tracker’s last cloud contact when supplied by
the garage endpoint. Custom vehicle names continue to work as before.

Trip and battery reads run at most once every **15 minutes**, independently of
location polling. Refresh on the dashboard reloads Home Assistant’s cached
values; it does not force a cloud or hardware request. Missing readings show
as unknown, and API failures or restricted features do not disable GPS tracking.
Values retained after an optional API failure are explicitly described as last
available summaries. Excluded sessions do not contribute to performance maxima.
Lean is shown as a magnitude, so orientation preferences cannot swap left/right
labels. No performance is estimated from the security GPS trail.

**Availability:** the new routes and fields were recovered from the Android app,
with the database schema and route fragments cross-checked in a newer package.
Battery voltage, trip count and overall records have been confirmed on one live
installation. Tests also use simulated cloud responses. Features may depend on the device,
enabled Rideet features and cloud records. A hidden page alone does not establish
that its data is available for the account.

**Detailed telemetry:** Rideet’s guide describes downloading detailed session
telemetry to the phone over the tracker’s Wi-Fi, then uploading it to the cloud.
This beta reads trip summaries only. It does not download raw telemetry files,
plot speed/lean curves, start Drag Mode, or change tracker settings. Use the
Rideet app to sync detailed rides. See [API-PERFORMANCE-NOTES.md](API-PERFORMANCE-NOTES.md)
for the verified read routes, units and remaining work.

## The Rideet map and timeline

The **Rideet** sidebar page is created automatically when an account loads.
Select a vehicle to see its latest reported location. Use Last 24 hours, Last
7 days, Last 30 days, or the day picker to view available GPS history. Calendar
days and displayed times use Home Assistant's configured timezone, including
changes for daylight saving time.

Drag the timeline or select a recorded position to inspect its timestamp on the
map. **Fit route** frames the selected history, while **Current location**
centers the latest fix. The latest 100 positions are listed; the timeline can
explore all displayed points. Large ranges are sampled to at most 5,000 display
points, with an explicit notice; the bounded local archive is kept separately.

The filtered trail hides isolated fixes, clusters within 50 m of their first
point and hops under 250 m at less than 3 km/h. This can hide very short
or slow rides. Select **Show raw GPS** to mark each displayed fix in purple. The counts reflect the sampled
points when a range has more than 5,000 fixes. The timeline, latest
location and stored history always retain the original fixes. Fit route uses
the visible trail or the last fix in the period if no movement is clear.
Gaps over 30 minutes and implausible
jumps are not joined. The trail is not turn-by-turn navigation or proof of the
path taken between points. An old GPS fix remains labelled with its real time.

Only fixes returned by Rideet are available. This endpoint is not guaranteed to
return the app's full historical ride diary. History may therefore start with
the available cloud fixes or with installation; the integration does not invent
or replay missing points into Home Assistant Recorder. Undated fixes can still
appear as the latest tracker location, but are excluded from dated history.

History retention can be changed under the integration's **Configure** button.
Pruning happens during the next successful poll. The archive is retained across
Home Assistant restarts and deleted when the integration account is removed.

The panel respects Home Assistant's read permissions for each tracker, including
its history. The static frontend assets contain no GPS data or account tokens.

## Optional standard dashboard Map card

Find the new trackers under **Settings → Devices & services → Rideet**. Add a
**Map** card to a dashboard and select the relevant tracker. Home Assistant
chooses the actual entity IDs; they can be renamed in entity settings.

Example card (replace the entity ID with yours):

```yaml
type: map
entities:
  - entity: device_tracker.your_bike
hours_to_show: 24
```

**Last location** is the actual GPS-fix timestamp. The tracker's
`cloud_checked_at` attribute is when Home Assistant last successfully checked
the cloud. An old fix can be normal while the motorcycle is parked/asleep.
Unknown accuracy is represented by Home Assistant's default `gps_accuracy: 0`;
it is not a claim of zero-meter positioning error.

Use **Configure** on the integration to change the polling interval. This only
changes how often the cloud is read; it does not increase the frequency of GPS
fixes generated by the tracker.

Do not install both manual and HACS copies in different folders. HACS manages
the same `custom_components/rideet` directory.

## Releases and maintenance

The repository includes Python/JavaScript tests and Home Assistant hassfest and
HACS validation workflows. Check the hosted results before publishing a release.
Keep the version in `manifest.json`, `const.py`, and the release tag in sync
(apart from the tag's leading `v`). Publish beta **0.4.0b2** as a GitHub
**prerelease** tagged `v0.4.0b2`. HACS downloads `custom_components/rideet/`
directly; no release ZIP asset is required for this configuration.

The bundled `brand/` assets identify the service in supported Home Assistant
versions. This integration does not claim endorsement or support from Rideet
or Home Assistant.

## Data handling

The password is sent over HTTPS to Rideet's Firebase authentication service during
setup or reauthentication. The integration does **not** save the ordinary account
password or Rideet's secondary API password. It saves the account email, account
UID, public Firebase client key, and renewable refresh token using Home
Assistant's normal configuration storage. Access tokens remain in memory.

GPS fixes, the bounded location-history archive, and incremental position cursors
are cached locally in Home Assistant's private storage; normal entity location history may also be recorded
by Home Assistant. Protect Home Assistant and its backups: refresh tokens grant
account access and location data is sensitive. The integration has no telemetry
and sends no data to a separate integration developer's server. Its code talks
to Rideet and Firebase for account access, telemetry, maintenance and confirmed edits.
The map in your browser loads base-map tiles from OpenStreetMap, which receives
your IP address and the requested map tile areas. It does not receive your
Rideet credentials, vehicle names, or the locally stored history archive.

Do not upload session files, `.storage`, Home Assistant backups, tokens, actual
coordinates, or passwords to GitHub/issues. Test fixtures in this repository
use synthetic accounts and locations.

Removing the integration deletes its dedicated GPS cache and location-history archive. It does not revoke
Firebase sessions on Rideet's servers, and it does not purge Home Assistant's
existing Recorder history or external backups. Use Rideet's account controls
and Home Assistant's data-retention controls for those tasks.

## Troubleshooting

- **Rideet missing from Add integration:** check the exact folder path, ensure
  Home Assistant meets the minimum version, restart, and refresh the browser.
- **Login rejected:** confirm the exact account email and password work in Rideet.
  For Apple sign-in, use the email belonging to that account, including a relay
  address if applicable. Do not use an Apple ID password.
- **Verification code rejected/expired:** check the emailed code; restart setup
  to request a fresh code.
- **No trackers:** verify that the account's vehicles have Rideet devices attached
  and appear in the Rideet app. The integration polls for garage changes.
- **Unknown location:** no valid GPS fix has been returned yet. Open Rideet and
  confirm its displayed location. Wait for another cloud poll.
- **Unavailable:** a cloud or per-vehicle request failed, or the vehicle was removed
  from the garage. Temporary failures are retried; revoked sessions request login.
- **Old fix:** compare Last location with `cloud_checked_at`; polling does not wake
  the tracker. This integration does not invoke a hardware location request.
- **Rate limit:** wait for the provider's retry interval. Avoid reducing polling
  merely to obtain a new GPS fix.

This uses an undocumented private API. Rideet may change it without notice.

## Development

Use Python 3.14 (Home Assistant 2026.10 requires at least 3.14.2):

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
ruff check .
ruff format --check .
pytest -q --cov=custom_components.rideet --cov-report=term-missing
npm test
```

The tests use the real Home Assistant config-flow manager and platform loader,
with mocked cloud responses. They cover login, email verification, revoked
sessions, token rotation, multiple vehicles, dynamic discovery, zones, location
parsing, stale fixes, restart caching, options, unload, and removal. Tests also cover local branding/static assets, sidebar lifecycle, archived GPS
fixes, retention, upgrade backfill, sampling, permission checks, route gaps, and
timezone/DST boundaries. No real
Rideet account credentials are needed by tests or CI.

Protocol notes: Firebase email/password login → optional Rideet email-code
verification → the signed-in user's Firestore `private/api` credentials → Rideet
`/auth/signin` → `/user/motorcycles/data` → each vehicle's incremental
`/security/{vehicle_id}/position-info/{cursor}`. Do not substitute the app password
for the Firestore-issued secondary password.

## References

- [Home Assistant config flows](https://developers.home-assistant.io/docs/config_entries_config_flow_handler/)
- [Home Assistant data coordinator](https://developers.home-assistant.io/docs/integration_fetching_data/)
- [Home Assistant GPS trackers](https://developers.home-assistant.io/docs/core/entity/device-tracker/)
- [Home Assistant Map card](https://www.home-assistant.io/dashboards/map/)
- [Firebase REST authentication](https://firebase.google.com/docs/reference/rest/auth)
- [HACS integration requirements](https://www.hacs.xyz/docs/publish/integration/)
- [HACS general requirements](https://www.hacs.xyz/docs/publish/start/)
- [HACS custom repositories](https://www.hacs.xyz/docs/faq/custom_repositories/)

Integration code is MIT licensed. Leaflet is BSD-2-Clause licensed (bundled license).
Rideet artwork remains the property of Rideet/Solectric Italia and is included
only to identify the supported service; it is not covered by this project's MIT
license. Rideet and Home Assistant are trademarks of their respective owners.
