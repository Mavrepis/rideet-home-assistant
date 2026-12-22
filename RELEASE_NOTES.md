# Rideet for Home Assistant 0.3.0b6

Select **Trips & records** in the Rideet sidebar to browse the full trip diary.
Choose a record or chart bar to open the corresponding ride. Expand individual
sessions or view the ride's reported GPS fixes on the map. Seven latest-trip
sensors update from the existing cloud poll. Access still depends on the
Rideet account and Home Assistant tracker permissions.

Requires Home Assistant Core 2026.10.0 or newer. Install
`https://github.com/Mavrepis/rideet-home-assistant` as an **Integration** under
HACS **Custom repositories**, select **main** or **0.3.0b6**, and restart Home Assistant.
Then add **Rideet** under **Settings → Devices & services**.

Upgrading from a manual beta: HACS manages the same `custom_components/rideet`
folder. Keep the existing integration entry to preserve its saved login and
entity IDs. Restart Home Assistant and refresh its frontend after upgrading.

Login, location, map/history, friendly names and the battery display have been
confirmed on one live installation. Automated tests use simulated cloud
responses. The integration reads existing cloud records without waking the
tracker or requesting a new GPS fix. It uses an undocumented API that may change.

See `CHANGELOG.md` for the changes in each preceding beta.
