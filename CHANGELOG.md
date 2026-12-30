# Changelog

## 0.4.0b2

Create one-time or recurring calendar maintenance and see which services
are due this month. Check the vehicle registration month before saving and
keep the current mileage and existing schedules intact.

## 0.4.0b1

Add the Maintenance tab, manual mileage schedules, individual service completion
and odometer correction. Guard cloud edits with tracker permissions, admin
confirmation and fresh reads. Protect shared service data with Firestore preconditions.

## 0.3.0b6

Browse all cloud trips with paginated sessions, comparison charts, personal
record links, signed lean and GPS time filters. Adds seven latest-trip sensors
and a linked session count. Uses the existing trip endpoint and poll schedule.

## 0.3.0b5

Accept either vehicle ID field for trips and sessions. Reject conflicting
identifiers. The panel now distinguishes missing sessions, ineligible sessions
and missing performance measurements. Recorded trips exposes per-bike session
counts and recognized field names. Admin diagnostics compare incoming rows
with matched records without storing raw responses or making extra requests.

## 0.3.0b4

Group vehicle status, battery and GPS cards above the map controls. Filter
likely stationary drift from the trail and route bounds. Show raw GPS draws
each displayed fix in purple. Both views show counts and preserve the timeline.

## 0.3.0b3

Adds a persistent, colour-coded battery voltage card beside the location summary
above the map, with the measured time and a text status. Defaults: red below
12.0 V, yellow from 12.0 to below 12.6 V, green from 12.6 V upward. Both voltage
thresholds are adjustable through the integration's Configure form and apply
without a reload. Missing, unavailable, undated or old samples show neutral grey.
The lower battery card uses the same colours. Retains the 0.3.0b2 parser fix and
the existing polling rate. Tests cover boundaries, custom thresholds, sample age,
missing data, settings validation and the dashboard settings update.

## 0.3.0b2

Fixes battery voltage remaining unknown when the API returns a valid reading.
The API identifies the vehicle as `id_user_moto`; the app stores that value
under `id_user_garage` locally. The parser now handles the API key and retains
the local-key alias, while rejecting conflicting or foreign vehicle IDs.
Regression coverage reproduces unknown voltage in the previous release and
checks the complete HTTP-to-Home Assistant path with an empty trip diary.
Performance remains unknown when no saved session values are available.

## 0.3.0b1

Adds a Performance & Trips dashboard section with session maxima (speed, lean,
acceleration/braking), recent trip distance/duration, motorcycle battery voltage
and last tracker contact. Six new HA sensors expose the numeric readings. Reads
are limited to existing cloud records every 15 minutes; empty/forbidden data and
optional failures do not interrupt GPS. Respects session exclusions and uses
measurement timestamps for battery readings. Existing names, login and history
are retained. New routes still require live account validation; detailed synced
telemetry files and Drag Mode controls are not included.

## 0.2.0b2

The Rideet map now uses the Home Assistant tracker's custom name, or the device's
custom name, in the vehicle picker, Vehicle location heading, and map popup.
Existing friendly names are picked up automatically; garage labels such as
"Bike 1234" are only fallbacks. Name changes appear on the next panel refresh
without changing entity IDs or the location-history archive.

## 0.2.0b1

Adds an automatic Rideet sidebar map with vehicle selection, time-range/day
filters, a GPS trail, and a scrubber/clickable position timeline. Retains all dated
GPS fixes returned by the known location endpoint, deduplicated and bounded by
retention (30 days by default, configurable 1–90 days; 50,000 points per vehicle).
Old caches perform one read from cursor 0 to import available earlier fixes.
Includes locally bundled Leaflet and Rideet icon/wordmarks, per-entity permission
checks for history, device-page links, and a responsive phone layout. Existing
logins and entity IDs are preserved.

## 0.1.0b1

Initial test release: native Home Assistant login and optional Rideet email-code
flow; renewable Firebase/Rideet sessions; one GPS tracker and GPS-fix timestamp
sensor per Rideet-equipped vehicle; incremental location cache; dynamic garage
discovery; configurable polling; reauthentication; HACS repository structure,
publisher metadata helper, and automated tests/validation workflows.

The underlying login and GPS protocol has been confirmed with a live account.
Native Home Assistant testing is automated with simulated cloud responses; a
real-installation beta test is still required.
